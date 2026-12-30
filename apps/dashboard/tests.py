from datetime import datetime, timedelta
from decimal import Decimal
import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.compras.models import ConfiguracionCompraInsumo, Proveedor
from apps.gastos.models import CategoriaGasto, Gasto
from apps.inventario.models import (
    GrupoModificador,
    Modificador,
    MovimientoInventario,
    Producto,
    VarianteProducto,
)
from apps.servicios.models import ServicioRecurrente
from apps.sucursales.models import Empresa, Sucursal
from apps.usuarios.models import PerfilUsuario
from apps.ventas.models import (
    CorteCaja,
    ResumenSemanal,
    Venta,
    VentaDetalle,
    VentaDetalleModificador,
    VentaDiaria,
)
from apps.ventas.services import calcular_totales_pos, reporte_ventas_periodo


class RecomendacionesDashboardTests(TestCase):
    def setUp(self):
        self.dueno = User.objects.create_user(username="dueno")
        PerfilUsuario.objects.filter(usuario=self.dueno).update(administracion=True)
        self.empresa = Empresa.objects.create(nombre="Helados", propietario=self.dueno)
        self.centro = Sucursal.objects.create(nombre="Centro", empresa=self.empresa)
        self.norte = Sucursal.objects.create(nombre="Norte", empresa=self.empresa)
        self.variante = VarianteProducto.objects.create(
            producto=Producto.objects.create(nombre="Base de helado", empresa=self.empresa, tipo="insumo", controlar_inventario=True),
            nombre="Vainilla", unidad_medida="l",
        )
        self.proveedor = Proveedor.objects.create(propietario=self.dueno, nombre="Proveedor", telefono="5551234")
        ConfiguracionCompraInsumo.objects.create(
            empresa=self.empresa, variante=self.variante, proveedor=self.proveedor,
            plazo_entrega_dias=2, presentacion_compra=18,
        )
        self.url = reverse("dashboard:home")

    def test_muestra_compra_central_y_enlaces_sin_modificar_inventario(self):
        self.client.force_login(self.dueno)
        datos = {
            "variante": self.variante, "empresa": self.empresa,
            "sucursales": [
                {"sucursal": self.centro, "dias_cobertura": Decimal("2"), "promedio_diario": Decimal("5"), "pedir_hoy": True, "motivo_revision": None},
                {"sucursal": self.norte, "dias_cobertura": Decimal("3"), "promedio_diario": Decimal("4"), "pedir_hoy": True, "motivo_revision": None},
            ],
            "proveedor": self.proveedor, "pedir_hoy": True,
            "cantidad_sugerida": Decimal("36"), "cantidad_presentaciones": 2,
            "nombre_presentacion": "caja", "presentacion_compra": Decimal("18"),
            "motivo_revision": None,
        }
        with patch("apps.compras.queries_recomendacion.sugerencia_compra_centralizada", return_value=datos) as calcular:
            respuesta = self.client.get(self.url, {"sucursal": self.centro.pk})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual({s.pk for s in calcular.call_args.args[0]}, {self.centro.pk, self.norte.pk})
        self.assertContains(respuesta, "Qué pedir hoy")
        self.assertContains(respuesta, "1</strong> insumos por pedir")
        self.assertContains(respuesta, reverse("compras:recomendaciones"))
        self.assertNotContains(respuesta, "Pedir 2 cajas")
        self.assertFalse(MovimientoInventario.objects.exists())

    def test_matriz_muestra_sucursales_una_vez_para_varios_insumos(self):
        otra = VarianteProducto.objects.create(
            producto=Producto.objects.create(nombre="Otra base", empresa=self.empresa, tipo="insumo", controlar_inventario=True),
            nombre="Chocolate", unidad_medida="l",
        )
        ConfiguracionCompraInsumo.objects.create(
            empresa=self.empresa, variante=otra, proveedor=self.proveedor,
            plazo_entrega_dias=2, presentacion_compra=18,
        )
        self.client.force_login(self.dueno)

        def calcular(sucursales, variante):
            return {
                "variante": variante,
                "sucursales": [
                    {"sucursal": sucursal, "dias_cobertura": Decimal("43"),
                     "pedir_hoy": False, "motivo_revision": None}
                    for sucursal in sucursales
                ],
                "proveedor": self.proveedor, "pedir_hoy": False,
                "motivo_revision": None,
            }

        with patch("apps.compras.queries_recomendacion.sugerencia_compra_centralizada", side_effect=calcular):
            respuesta = self.client.get(reverse("compras:recomendaciones"))
        seccion = respuesta.content.decode().split('id="que-pedir-hoy"', 1)[1].split("</section>", 1)[0]
        self.assertEqual(seccion.count("<table"), 1)
        self.assertEqual(seccion.count("Centro<span"), 1)
        self.assertEqual(seccion.count("Norte<span"), 1)
        self.assertIn("Base de helado", seccion)
        self.assertIn("Otra base", seccion)
        self.assertIn("43.0 días", seccion)
        self.assertIn('data-semaforo="verde"', seccion)

    def test_pagina_compras_muestra_pedido_y_permite_solo_consulta(self):
        self.client.force_login(self.dueno)
        datos = {
            "variante": self.variante,
            "sucursales": [
                {"sucursal": self.centro, "dias_cobertura": Decimal("2"),
                 "promedio_diario": Decimal("5"), "pedir_hoy": True, "motivo_revision": None},
                {"sucursal": self.norte, "dias_cobertura": Decimal("3"),
                 "promedio_diario": Decimal("4"), "pedir_hoy": True, "motivo_revision": None},
            ],
            "proveedor": self.proveedor, "pedir_hoy": True,
            "cantidad_sugerida": Decimal("36"), "cantidad_presentaciones": 2,
            "nombre_presentacion": "caja", "presentacion_compra": Decimal("18"),
            "motivo_revision": None,
        }
        with patch("apps.compras.queries_recomendacion.sugerencia_compra_centralizada", return_value=datos):
            respuesta = self.client.get(reverse("compras:recomendaciones"))
        self.assertContains(respuesta, "Pedir 2 cajas")
        self.assertContains(respuesta, 'data-semaforo="rojo"')
        self.assertContains(respuesta, "36 L en total")
        self.assertContains(respuesta, "Promedio: 5 L/día")
        self.assertContains(respuesta, "Proveedor")
        self.assertContains(respuesta, reverse("inventario:recepcion_list"))
        self.assertFalse(MovimientoInventario.objects.exists())
        self.assertIn("Compras", [item["titulo"] for item in respuesta.context["sidebar_menu"]])

    def test_sin_acceso_completo_no_publica_cantidad_parcial(self):
        encargado = User.objects.create_user(username="encargado")
        PerfilUsuario.objects.filter(usuario=encargado).update(administracion=True)
        self.centro.usuarios.add(encargado)
        self.client.force_login(encargado)
        with patch("apps.compras.queries_recomendacion.sugerencia_compra_centralizada") as calcular:
            respuesta = self.client.get(reverse("compras:recomendaciones"))
        self.assertEqual(respuesta.status_code, 200)
        calcular.assert_not_called()
        self.assertContains(respuesta, "Se requiere acceso a todas las sucursales")
        self.assertContains(respuesta, 'data-semaforo="ambar"')
        self.assertNotContains(respuesta, "Pedir hoy:")

    def test_respeta_permiso_del_dashboard(self):
        usuario = User.objects.create_user(username="sin_permiso")
        PerfilUsuario.objects.filter(usuario=usuario).update(administracion=False)
        self.centro.usuarios.add(usuario)
        self.client.force_login(usuario)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.get(reverse("compras:recomendaciones")).status_code, 403)

    def test_usuario_sin_perfil_administrativo_no_ve_recomendaciones(self):
        usuario = User.objects.create_user(username="sin_perfil")
        PerfilUsuario.objects.filter(usuario=usuario).delete()
        self.centro.usuarios.add(usuario)
        self.client.force_login(usuario)
        self.assertEqual(self.client.get(reverse("compras:recomendaciones")).status_code, 403)
        dashboard = self.client.get(self.url)
        self.assertEqual(dashboard.status_code, 403)

    def test_empresa_activa_sin_configuracion_explica_por_que_esta_vacio(self):
        otra = Empresa.objects.create(nombre="Otra empresa", propietario=self.dueno)
        self.client.force_login(self.dueno)
        sesion = self.client.session
        sesion["empresa_activa_id"] = otra.pk
        sesion.save()
        respuesta = self.client.get(reverse("compras:recomendaciones"))
        self.assertContains(respuesta, "No hay insumos configurados para recomendación en esta empresa")
        self.assertContains(respuesta, reverse("sucursales:empresas"))
        self.assertNotContains(respuesta, "DEMO Base de helado")

    def test_agrupa_por_proveedor_y_aisla_empresa_activa(self):
        segundo = Proveedor.objects.create(propietario=self.dueno, nombre="Segundo", telefono="+52 5512345678")
        chocolate = VarianteProducto.objects.create(producto=self.variante.producto, nombre="Chocolate", unidad_medida="l")
        ConfiguracionCompraInsumo.objects.create(empresa=self.empresa, variante=chocolate, proveedor=segundo, plazo_entrega_dias=2, presentacion_compra=18)
        otra_empresa = Empresa.objects.create(nombre="Otra", propietario=self.dueno)
        otra_sucursal = Sucursal.objects.create(nombre="Otra sucursal", empresa=otra_empresa)
        variante_otra = VarianteProducto.objects.create(
            producto=Producto.objects.create(nombre="Base B", empresa=otra_empresa, tipo="insumo", controlar_inventario=True),
            nombre="Fresa", unidad_medida="l",
        )
        ConfiguracionCompraInsumo.objects.create(empresa=otra_empresa, variante=variante_otra, proveedor=segundo, plazo_entrega_dias=2, presentacion_compra=18)
        self.client.force_login(self.dueno)
        sesion = self.client.session
        sesion["empresa_activa_id"] = self.empresa.pk
        sesion.save()

        def calcular(sucursales, variante):
            return {"variante": variante, "proveedor": self.proveedor if variante == self.variante else segundo,
                    "pedir_hoy": True, "cantidad_presentaciones": 2, "nombre_presentacion": "caja",
                    "motivo_revision": None, "sucursales": []}

        with patch("apps.compras.queries_recomendacion.sugerencia_compra_centralizada", side_effect=calcular):
            respuesta = self.client.get(reverse("compras:recomendaciones"))
        self.assertEqual(len(respuesta.context["tablas_compra"]), 1)
        self.assertEqual(len(respuesta.context["tablas_compra"][0]["proveedores"]), 2)
        self.assertContains(respuesta, 'data-telefono="525512345678"')
        self.assertNotContains(respuesta, otra_sucursal.nombre)
        self.assertNotContains(respuesta, 'href="https://wa.me/')

    def test_proveedor_inactivo_y_telefono_invalido(self):
        self.proveedor.activo = False
        self.proveedor.save()
        self.client.force_login(self.dueno)
        respuesta = self.client.get(reverse("compras:recomendaciones"))
        self.assertEqual(respuesta.context["tablas_compra"][0]["proveedores"], [])
        self.assertEqual(len(respuesta.context["tablas_compra"][0]["sin_proveedor"]), 1)
        self.assertContains(respuesta, "Insumos sin proveedor activo")


class VentasHoyTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="admin_hoy")
        PerfilUsuario.objects.filter(usuario=self.admin).update(administracion=True)
        self.empresa = Empresa.objects.create(nombre="Empresa hoy", propietario=self.admin)
        self.centro = Sucursal.objects.create(nombre="Centro", empresa=self.empresa)
        self.norte = Sucursal.objects.create(nombre="Norte", empresa=self.empresa)
        self.otra_empresa = Empresa.objects.create(
            nombre="Otra empresa", propietario=User.objects.create_user(username="dueno_ajeno_hoy")
        )
        self.ajena = Sucursal.objects.create(nombre="Ajena", empresa=self.otra_empresa)
        self.url = reverse("dashboard:hoy")

    def venta(self, sucursal, total, *, descuento="0.00", metodo="efectivo", estado="confirmada", fecha=None):
        importe = Decimal(total)
        return Venta.objects.create(
            sucursal=sucursal, usuario=self.admin, fecha_hora=fecha or timezone.now(),
            metodo_pago=metodo, estado=estado, subtotal=importe + Decimal(descuento),
            descuento=Decimal(descuento), total=importe,
            efectivo=importe if metodo == "efectivo" else Decimal("0.00"),
            tarjeta=importe if metodo == "tarjeta" else Decimal("0.00"),
        )

    def test_permiso_y_sucursal_ajena(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        usuario = User.objects.create_user(username="sin_admin_hoy")
        PerfilUsuario.objects.filter(usuario=usuario).update(administracion=False)
        self.client.force_login(usuario)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url, {"sucursal": self.ajena.pk}).status_code, 400)
        self.assertEqual(self.client.get(self.url, {"sucursal": "abc"}).status_code, 400)

    def test_totales_filtros_y_ceros(self):
        self.client.force_login(self.admin)
        self.venta(self.centro, "80.00", descuento="20.00")
        self.venta(self.centro, "20.00", metodo="tarjeta")
        self.venta(self.norte, "30.00", metodo="otro")
        self.venta(self.centro, "100.00", estado="anulada")
        self.venta(self.ajena, "500.00")
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.context["resumen"]["total"], Decimal("130.00"))
        self.assertEqual(respuesta.context["resumen"]["tickets"], 3)
        self.assertEqual(respuesta.context["resumen"]["descuentos"], Decimal("20.00"))
        self.assertEqual(respuesta.context["resumen"]["otros"], Decimal("30.00"))
        self.assertEqual([x["sucursal"] for x in respuesta.context["sucursales_hoy"]], [self.centro, self.norte])
        filtrada = self.client.get(self.url, {"sucursal": self.norte.pk, "fragmento": 1})
        self.assertEqual(filtrada.context["resumen"]["total"], Decimal("30.00"))
        self.assertEqual(filtrada.context["resumen"]["tickets"], 1)
        self.assertContains(filtrada, "Centro")
        self.assertContains(filtrada, f'<option value="{self.norte.pk}" selected>')
        self.venta(self.centro, "10.00", estado="anulada")
        vacia = self.client.get(self.url, {"sucursal": self.norte.pk})
        self.assertEqual(vacia.status_code, 200)

    def test_sin_ventas_y_empresa_activa(self):
        self.client.force_login(self.admin)
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.context["resumen"]["promedio"], Decimal("0.00"))
        self.assertEqual(len(respuesta.context["sucursales_hoy"]), 2)
        self.assertContains(respuesta, 'id="sucursal"')
        self.assertContains(respuesta, 'id="chat" type="button" aria-label="Abrir AURORA"')
        html = respuesta.content.decode()
        self.assertLess(html.index('id="refresh"'), html.index('id="sucursal"'))
        self.assertLess(html.index('id="sucursal"'), html.index('class="grid"'))
        self.assertContains(respuesta, 'id="modal-aurora"')
        self.assertContains(respuesta, '<span>AURORA</span>')
        sesion = self.client.session
        sesion["empresa_activa_id"] = self.otra_empresa.pk
        sesion.save()
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.context["sucursales_hoy"], [])

    def test_inicio_movil_administrativo_y_dashboard_directo(self):
        self.client.force_login(self.admin)
        agente = {"HTTP_USER_AGENT": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}
        self.assertRedirects(self.client.get(reverse("inicio"), **agente), self.url, fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse("dashboard:home"), **agente), self.url, fetch_redirect_response=False)
        self.assertEqual(self.client.get(self.url, **agente).status_code, 200)
        self.assertRedirects(self.client.get(reverse("inicio")), reverse("dashboard:home"), fetch_redirect_response=False)

    def test_menu_web_no_incluye_ventas_hoy_ni_capacitacion(self):
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse("dashboard:home"))
        enlaces = [item.get("url") for item in respuesta.context["sidebar_menu"]]
        self.assertNotIn(self.url, enlaces)
        self.assertNotIn(reverse("capacitacion"), enlaces)
        self.assertNotContains(respuesta, 'href="/capacitacion/"')

    def test_inicio_movil_no_redirige_a_usuario_sin_administracion(self):
        usuario = User.objects.create_user(username="vendedor_movil")
        PerfilUsuario.objects.filter(usuario=usuario).update(ventas=True)
        self.client.force_login(usuario)
        respuesta = self.client.get(reverse("inicio"), HTTP_USER_AGENT="Mozilla/5.0 (Linux; Android 14; Mobile)")
        self.assertRedirects(respuesta, reverse("ventas:pos_nueva_venta"), fetch_redirect_response=False)

    def test_ipad_muestra_dashboard_normal_en_lugar_de_ventas_hoy(self):
        agente_ipad = {
            "HTTP_USER_AGENT": "Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
        }
        self.client.force_login(self.admin)
        self.assertRedirects(self.client.get(reverse("inicio"), **agente_ipad), reverse("dashboard:home"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("dashboard:home"), **agente_ipad).status_code, 200)
        self.assertRedirects(self.client.get(self.url, **agente_ipad), reverse("dashboard:home"), fetch_redirect_response=False)

        sin_admin = User.objects.create_user(username="sin_admin_ipad")
        PerfilUsuario.objects.filter(usuario=sin_admin).update(administracion=False)
        self.client.force_login(sin_admin)
        self.assertEqual(self.client.get(self.url, **agente_ipad).status_code, 403)

        self.client.force_login(self.admin)
        agente_iphone = {
            "HTTP_USER_AGENT": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
        }
        iphone_hoy = self.client.get(self.url, **agente_iphone)
        self.assertEqual(iphone_hoy.status_code, 200)
        self.assertNotContains(iphone_hoy, "navigator.platform==='MacIntel'")
        self.assertContains(iphone_hoy, "!/iPhone|iPod|Android|Mobile/i.test(navigator.userAgent)")

    def test_menu_inferior_navegacion_y_opcion_activa(self):
        self.client.force_login(self.admin)
        esperados = [
            ("", "resumen", "Resumen"),
            ("resumen", "resumen", "Resumen"),
            ("sucursales", "sucursales", "Sucursales"),
            ("transacciones", "transacciones", "Transacciones"),
            ("invalida", "resumen", "Resumen"),
        ]
        for parametro, seccion_esperada, etiqueta_activa in esperados:
            params = {"seccion": parametro} if parametro else {}
            respuesta = self.client.get(self.url, params)
            self.assertEqual(respuesta.status_code, 200)
            self.assertEqual(respuesta.context["seccion"], seccion_esperada)
            html = respuesta.content.decode()
            nav = html.split('class="bottom-nav"', 1)[1].split("</nav>", 1)[0]
            self.assertIn(">Resumen</a>", nav)
            self.assertIn(">Sucursales</a>", nav)
            self.assertIn(">Transacciones</a>", nav)
            self.assertEqual(nav.count('aria-current="page"'), 1)
            self.assertIn(f'class="active" aria-current="page">{etiqueta_activa}</a>', nav)

    def test_sucursales_productos_vendidos_dropdown_filtro_y_sin_montos(self):
        self.client.force_login(self.admin)
        ahora = timezone.now()
        ayer = ahora - timedelta(days=1)

        cono = Producto.objects.create(nombre="Cono", tipo="producto")
        cono_vainilla = VarianteProducto.objects.create(producto=cono, nombre="Vainilla")
        cono_choco = VarianteProducto.objects.create(producto=cono, nombre="Chocolate")
        sundae = Producto.objects.create(nombre="Vaso sundae", tipo="producto")
        sundae_fresa = VarianteProducto.objects.create(producto=sundae, nombre="Fresa")
        topping = Producto.objects.create(nombre="Topping", tipo="producto")
        oreo = VarianteProducto.objects.create(producto=topping, nombre="Oreo")
        grupo = GrupoModificador.objects.create(nombre="Toppings")
        mod_oreo = Modificador.objects.create(grupo=grupo, nombre="Oreo", insumo=oreo)

        v_centro = self.venta(self.centro, "180.00", metodo="efectivo", fecha=ahora)
        d_cono_v = VentaDetalle.objects.create(
            venta=v_centro, variante=cono_vainilla,
            producto_nombre="Cono", variante_nombre="Vainilla",
            cantidad=Decimal("14"), precio_unitario=Decimal("10.00"),
        )
        VentaDetalle.objects.create(
            venta=v_centro, variante=cono_choco,
            producto_nombre="Cono", variante_nombre="Chocolate",
            cantidad=Decimal("4"), precio_unitario=Decimal("10.00"),
        )
        VentaDetalle.objects.create(
            venta=v_centro, variante=oreo,
            producto_nombre="Topping", variante_nombre="Oreo",
            cantidad=Decimal("2"), precio_unitario=Decimal("5.00"),
        )
        VentaDetalleModificador.objects.create(
            venta_detalle=d_cono_v, modificador=mod_oreo, nombre="Oreo",
            insumo=oreo, cantidad_consumida=Decimal("3"), precio_extra=Decimal("5.00"),
        )

        v_norte = self.venta(self.norte, "160.00", metodo="tarjeta", fecha=ahora)
        VentaDetalle.objects.create(
            venta=v_norte, variante=cono_vainilla,
            producto_nombre="Cono", variante_nombre="Vainilla",
            cantidad=Decimal("6"), precio_unitario=Decimal("10.00"),
        )
        VentaDetalle.objects.create(
            venta=v_norte, variante=sundae_fresa,
            producto_nombre="Vaso sundae", variante_nombre="Fresa",
            cantidad=Decimal("10"), precio_unitario=Decimal("10.00"),
        )

        v_anulada = self.venta(self.centro, "999.00", estado="anulada", fecha=ahora)
        VentaDetalle.objects.create(
            venta=v_anulada, variante=cono_vainilla,
            producto_nombre="Cono", variante_nombre="Vainilla",
            cantidad=Decimal("50"), precio_unitario=Decimal("10.00"),
        )
        v_ayer = self.venta(self.centro, "200.00", fecha=ayer)
        VentaDetalle.objects.create(
            venta=v_ayer, variante=cono_vainilla,
            producto_nombre="Cono", variante_nombre="Vainilla",
            cantidad=Decimal("20"), precio_unitario=Decimal("10.00"),
        )
        v_ajena = self.venta(self.ajena, "500.00", fecha=ahora)
        VentaDetalle.objects.create(
            venta=v_ajena, variante=sundae_fresa,
            producto_nombre="Vaso sundae", variante_nombre="Fresa",
            cantidad=Decimal("99"), precio_unitario=Decimal("10.00"),
        )
        self.assertFalse(CorteCaja.objects.exists())

        # Coincidencia de importes en Resumen con calcular_totales_pos
        hoy = timezone.localdate()
        res_centro = self.client.get(self.url, {"sucursal": self.centro.pk})
        pos_centro = calcular_totales_pos(self.centro, hoy)
        self.assertEqual(res_centro.context["resumen"]["total"], pos_centro["total"])
        self.assertEqual(res_centro.context["resumen"]["efectivo"], pos_centro["efectivo"])
        self.assertEqual(res_centro.context["resumen"]["tarjeta"], pos_centro["tarjeta"])
        self.assertEqual(res_centro.context["resumen"]["otros"], pos_centro["otro"])

        # Todas las sucursales en Sucursales: Cono 24, Vaso sundae 10, Topping 5 (2 ind + 3 mod)
        respuesta = self.client.get(self.url, {"seccion": "sucursales"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, '<body class="private">')
        self.assertNotContains(respuesta, 'id="privacy"')
        self.assertNotContains(respuesta, "$")
        self.assertContains(respuesta, 'id="sucursal"')
        self.assertContains(respuesta, '<details class="card product-card">')
        self.assertEqual(respuesta.context["total_unidades"], Decimal("36"))
        por_nombre = {p["nombre"]: p for p in respuesta.context["productos_hoy"]}
        self.assertEqual(por_nombre["Cono"]["cantidad"], Decimal("24"))
        self.assertEqual(por_nombre["Vaso sundae"]["cantidad"], Decimal("10"))
        self.assertEqual(por_nombre["Topping"]["cantidad"], Decimal("5"))
        self.assertTrue(por_nombre["Topping"]["es_topping"])
        self.assertEqual(por_nombre["Topping"]["variantes"][0]["cantidad_independiente"], Decimal("2"))
        self.assertEqual(por_nombre["Topping"]["variantes"][0]["cantidad_modificador"], Decimal("3"))
        self.assertContains(respuesta, "Cono")
        self.assertContains(respuesta, "Vainilla")
        self.assertContains(respuesta, "Chocolate")
        self.assertContains(respuesta, "Vaso sundae")
        self.assertContains(respuesta, "Topping")
        self.assertContains(respuesta, "Independiente: 2 · Modificador: 3")

        # Filtro por una sucursal coincide con reporte_ventas_periodo (resumen_dia)
        filtrada = self.client.get(self.url, {"seccion": "sucursales", "sucursal": self.centro.pk})
        self.assertEqual(filtrada.status_code, 200)
        reporte_centro = reporte_ventas_periodo(self.centro, hoy, hoy)
        self.assertEqual(filtrada.context["total_unidades"], reporte_centro["total_unidades"])
        self.assertEqual(
            {p["nombre"]: p["cantidad"] for p in filtrada.context["productos_hoy"]},
            {p["nombre"]: p["cantidad"] for p in reporte_centro["productos"]},
        )
        self.assertNotContains(filtrada, "Vaso sundae")
        self.assertContains(filtrada, f'<option value="{self.centro.pk}" selected>')

        frag = self.client.get(self.url, {"seccion": "sucursales", "sucursal": self.centro.pk, "fragmento": 1})
        self.assertEqual(frag.status_code, 200)
        self.assertContains(frag, 'class="product-list"')
        self.assertNotContains(frag, 'class="bottom-nav"')

    def test_transacciones_orden_filtro_solo_consulta_y_estados(self):
        self.client.force_login(self.admin)
        ahora = timezone.localtime()
        inicio = ahora.replace(hour=9, minute=0, second=0, microsecond=0)
        if inicio > ahora:
            inicio = ahora - timedelta(minutes=20)
        t1 = inicio
        t2 = inicio + timedelta(minutes=5)
        t3 = inicio + timedelta(minutes=10)
        ayer = ahora - timedelta(days=1)

        v1 = self.venta(self.centro, "45.00", metodo="efectivo", fecha=t1)
        v2 = self.venta(self.norte, "75.50", metodo="tarjeta", estado="anulada", fecha=t2)
        v3 = self.venta(self.centro, "20.00", descuento="5.00", metodo="otro", fecha=t3)
        cono = Producto.objects.create(nombre="Cono", tipo="producto")
        vainilla = VarianteProducto.objects.create(producto=cono, nombre="Vainilla")
        topping = Producto.objects.create(nombre="Topping", tipo="producto")
        chispas = VarianteProducto.objects.create(producto=topping, nombre="Chispas")
        grupo = GrupoModificador.objects.create(nombre="Extras")
        mod = Modificador.objects.create(grupo=grupo, nombre="Chispas", insumo=chispas)
        det = VentaDetalle.objects.create(
            venta=v3, variante=vainilla, producto_nombre="Cono", variante_nombre="Vainilla",
            cantidad=Decimal("2"), precio_unitario=Decimal("12.50"),
        )
        VentaDetalleModificador.objects.create(
            venta_detalle=det, modificador=mod, nombre="Chispas",
            insumo=chispas, cantidad_consumida=Decimal("1"), precio_extra=Decimal("5.00"),
        )
        v_ayer = self.venta(self.centro, "300.00", metodo="efectivo", fecha=ayer)
        v_ajena = self.venta(self.ajena, "500.00", metodo="efectivo", fecha=t3)

        respuesta = self.client.get(self.url, {"seccion": "transacciones"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual([v.pk for v in respuesta.context["transacciones"]], [v3.pk, v2.pk, v1.pk])
        self.assertContains(respuesta, 'id="sucursal"')
        self.assertContains(respuesta, f'<span class="tx-folio">#{v3.pk}</span>')
        self.assertContains(respuesta, f'<span class="tx-folio">#{v2.pk}</span>')
        self.assertContains(respuesta, f'<span class="tx-folio">#{v1.pk}</span>')
        self.assertContains(respuesta, "2× Cono (Vainilla)")
        self.assertContains(respuesta, "↳ Chispas (+$5.00)")
        self.assertContains(respuesta, "$25.00")
        self.assertContains(respuesta, "-$5.00")
        self.assertContains(respuesta, "$75.50")
        self.assertContains(respuesta, "Confirmada")
        self.assertContains(respuesta, "Anulada")
        self.assertContains(respuesta, "Efectivo")
        self.assertContains(respuesta, "Tarjeta")
        self.assertContains(respuesta, "Otro")
        self.assertContains(respuesta, timezone.localtime(t3).strftime("%H:%M"))
        self.assertNotContains(respuesta, f'<span class="tx-folio">#{v_ayer.pk}</span>')
        self.assertNotContains(respuesta, f'<span class="tx-folio">#{v_ajena.pk}</span>')
        self.assertNotContains(respuesta, "$300.00")
        self.assertNotContains(respuesta, "$500.00")
        self.assertNotContains(respuesta, "<form")
        self.assertNotContains(respuesta, "anular")
        self.assertNotContains(respuesta, '<body class="private">')
        self.assertNotContains(respuesta, 'id="privacy"')
        self.assertNotContains(respuesta, 'class="money tx-total"')
        self.assertContains(respuesta, '<strong class="tx-total">$75.50</strong>')

        filtrada = self.client.get(self.url, {"seccion": "transacciones", "sucursal": self.norte.pk})
        self.assertEqual(filtrada.status_code, 200)
        self.assertEqual([v.pk for v in filtrada.context["transacciones"]], [v2.pk])
        self.assertContains(filtrada, f'<option value="{self.norte.pk}" selected>')

        frag = self.client.get(self.url, {"seccion": "transacciones", "sucursal": self.centro.pk, "fragmento": 1})
        self.assertEqual(frag.status_code, 200)
        self.assertEqual([v.pk for v in frag.context["transacciones"]], [v3.pk, v1.pk])
        self.assertNotContains(frag, 'class="bottom-nav"')

    def test_permisos_por_sucursal_y_empresa_en_todas_las_secciones(self):
        encargado = User.objects.create_user(username="encargado_hoy")
        PerfilUsuario.objects.filter(usuario=encargado).update(administracion=True)
        self.centro.usuarios.add(encargado)

        self.venta(self.centro, "50.00")
        self.venta(self.norte, "80.00")
        self.venta(self.ajena, "120.00")

        self.client.force_login(encargado)
        for seccion in ("resumen", "sucursales", "transacciones"):
            self.assertEqual(self.client.get(self.url, {"seccion": seccion, "sucursal": self.norte.pk}).status_code, 400)
            self.assertEqual(self.client.get(self.url, {"seccion": seccion, "sucursal": self.ajena.pk}).status_code, 400)

        suc_resp = self.client.get(self.url, {"seccion": "sucursales"})
        self.assertEqual([x["sucursal"] for x in suc_resp.context["sucursales_hoy"]], [self.centro])
        self.assertNotContains(suc_resp, "Norte")

        tx_resp = self.client.get(self.url, {"seccion": "transacciones"})
        self.assertEqual(len(tx_resp.context["transacciones"]), 1)
        self.assertEqual(tx_resp.context["transacciones"][0].sucursal, self.centro)

        sin_admin = User.objects.create_user(username="solo_pos_hoy")
        PerfilUsuario.objects.filter(usuario=sin_admin).update(administracion=False, ventas=True)
        self.centro.usuarios.add(sin_admin)
        self.client.force_login(sin_admin)
        for seccion in ("sucursales", "transacciones"):
            self.assertEqual(self.client.get(self.url, {"seccion": seccion}).status_code, 403)

    def test_sin_ventas_en_sucursales_y_transacciones(self):
        self.client.force_login(self.admin)

        suc = self.client.get(self.url, {"seccion": "sucursales"})
        self.assertEqual(suc.status_code, 200)
        self.assertEqual(suc.context["productos_hoy"], [])
        self.assertEqual(suc.context["total_unidades"], Decimal("0.00"))
        self.assertContains(suc, "No hay productos vendidos hoy.")

        suc_filtro = self.client.get(self.url, {"seccion": "sucursales", "sucursal": self.centro.pk})
        self.assertContains(suc_filtro, "No hay productos vendidos hoy en esta sucursal.")

        tx = self.client.get(self.url, {"seccion": "transacciones"})
        self.assertEqual(tx.status_code, 200)
        self.assertEqual(tx.context["transacciones"], [])
        self.assertContains(tx, "No hay transacciones registradas hoy.")

        tx_suc = self.client.get(self.url, {"seccion": "transacciones", "sucursal": self.centro.pk})
        self.assertContains(tx_suc, "No hay transacciones registradas hoy en esta sucursal.")

        sesion = self.client.session
        sesion["empresa_activa_id"] = self.otra_empresa.pk
        sesion.save()
        suc_vacia = self.client.get(self.url, {"seccion": "sucursales"})
        self.assertContains(suc_vacia, "No hay sucursales disponibles para consultar.")

    def test_estaticos_chartjs_locales_y_licencia(self):
        chart_path = finders.find("core/vendor/chartjs/chart.umd.min.js")
        license_path = finders.find("core/vendor/chartjs/LICENSE.md")
        helper_path = finders.find("core/js/erp_charts.js")
        self.assertIsNotNone(chart_path)
        self.assertIsNotNone(license_path)
        self.assertIsNotNone(helper_path)
        with open(license_path, encoding="utf-8") as archivo:
            self.assertIn("MIT License", archivo.read())

        self.client.force_login(self.admin)
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, "/static/core/vendor/chartjs/chart.umd.min.js")
        self.assertContains(respuesta, "/static/core/js/erp_charts.js")
        self.assertNotContains(respuesta, "jsdelivr")
        self.assertNotContains(respuesta, "cdnjs")
        self.assertNotContains(respuesta, "unpkg")

        for seccion in ("sucursales", "transacciones"):
            resp_sec = self.client.get(self.url, {"seccion": seccion})
            self.assertNotContains(resp_sec, "chart.umd.min.js")
            self.assertNotContains(resp_sec, "erp_charts.js")

    def test_graficas_sucursal_y_horas_reales_zona_horaria_y_exclusion_anuladas(self):
        self.client.force_login(self.admin)
        tz = timezone.get_current_timezone()
        ahora_fijo = timezone.make_aware(datetime(2026, 12, 21, 14, 35, 0), tz)

        # Ventas confirmadas en distintas horas (incluyendo madrugada 00:15 local = 06:15 UTC)
        self.venta(self.centro, "45.50", fecha=timezone.make_aware(datetime(2026, 12, 21, 0, 15, 0), tz))
        self.venta(self.centro, "80.00", fecha=timezone.make_aware(datetime(2026, 12, 21, 9, 10, 0), tz))
        self.venta(self.centro, "20.25", metodo="tarjeta", fecha=timezone.make_aware(datetime(2026, 12, 21, 9, 50, 0), tz))
        self.venta(self.norte, "60.00", metodo="otro", fecha=timezone.make_aware(datetime(2026, 12, 21, 12, 5, 0), tz))
        # Ventas excluidas: anulada, ayer y empresa ajena
        self.venta(self.centro, "999.00", estado="anulada", fecha=timezone.make_aware(datetime(2026, 12, 21, 11, 0, 0), tz))
        self.venta(self.centro, "300.00", fecha=timezone.make_aware(datetime(2026, 12, 20, 10, 0, 0), tz))
        self.venta(self.ajena, "500.00", fecha=timezone.make_aware(datetime(2026, 12, 21, 10, 30, 0), tz))

        with patch("django.utils.timezone.now", return_value=ahora_fijo):
            respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200)
        g_suc = respuesta.context["grafica_sucursales"]
        g_hor = respuesta.context["grafica_horas"]

        self.assertEqual(g_suc["type"], "bar")
        self.assertEqual(g_suc["currency"], "MXN")
        self.assertTrue(g_suc["has_data"])
        self.assertEqual(g_suc["labels"], ["Centro", "Norte"])
        self.assertEqual(g_suc["values"], [145.75, 60.0])
        self.assertEqual(Decimal(str(sum(g_suc["values"]))), respuesta.context["resumen"]["total"])

        # Horas: 00:00 a 14:00 (15 puntos), sin horas futuras (15:00..23:00), horas sin ventas en 0.0
        self.assertEqual(g_hor["type"], "line")
        self.assertEqual(g_hor["currency"], "MXN")
        self.assertTrue(g_hor["has_data"])
        self.assertEqual(g_hor["hora_hasta"], "14:00")
        self.assertEqual(len(g_hor["labels"]), 15)
        self.assertEqual(g_hor["labels"][0], "00:00")
        self.assertEqual(g_hor["labels"][-1], "14:00")
        self.assertNotIn("15:00", g_hor["labels"])
        por_hora = dict(zip(g_hor["labels"], g_hor["values"]))
        self.assertEqual(por_hora["00:00"], 45.5)
        self.assertEqual(por_hora["09:00"], 100.25)
        self.assertEqual(por_hora["10:00"], 0.0)
        self.assertEqual(por_hora["11:00"], 0.0)
        self.assertEqual(por_hora["12:00"], 60.0)
        self.assertEqual(por_hora["13:00"], 0.0)
        self.assertEqual(por_hora["14:00"], 0.0)
        self.assertEqual(Decimal(str(sum(g_hor["values"]))), respuesta.context["resumen"]["total"])

        # Verifica json_script y ubicación debajo del resumen (.grid)
        html = respuesta.content.decode()
        self.assertIn('id="ventas-hoy-sucursales-data"', html)
        self.assertIn('id="ventas-hoy-horas-data"', html)
        self.assertLess(html.index('class="grid"'), html.index('class="charts-section"'))
        self.assertLess(html.index('class="charts-section"'), html.index('class="updated"'))
        self.assertNotIn("Ajena", html)

        # Filtro por sucursal Norte
        with patch("django.utils.timezone.now", return_value=ahora_fijo):
            filtrada = self.client.get(self.url, {"sucursal": self.norte.pk})

        self.assertEqual(filtrada.context["grafica_sucursales"]["labels"], ["Norte"])
        self.assertEqual(filtrada.context["grafica_sucursales"]["values"], [60.0])
        por_hora_norte = dict(zip(
            filtrada.context["grafica_horas"]["labels"],
            filtrada.context["grafica_horas"]["values"],
        ))
        self.assertEqual(por_hora_norte["00:00"], 0.0)
        self.assertEqual(por_hora_norte["09:00"], 0.0)
        self.assertEqual(por_hora_norte["12:00"], 60.0)

    def test_grafica_horas_cruce_medianoche_utc_en_zona_horaria_mexico(self):
        self.client.force_login(self.admin)
        tz = timezone.get_current_timezone()
        # 23:30 hora México es 05:30 UTC del día siguiente
        ahora_noche = timezone.make_aware(datetime(2026, 12, 21, 23, 45, 0), tz)
        self.venta(self.centro, "125.00", fecha=timezone.make_aware(datetime(2026, 12, 21, 23, 30, 0), tz))

        with patch("django.utils.timezone.now", return_value=ahora_noche):
            respuesta = self.client.get(self.url)

        g_hor = respuesta.context["grafica_horas"]
        self.assertEqual(len(g_hor["labels"]), 24)
        self.assertEqual(g_hor["labels"][-1], "23:00")
        self.assertEqual(g_hor["values"][23], 125.0)
        self.assertEqual(g_hor["values"][5], 0.0)

    def test_graficas_sin_ventas_y_aislamiento_por_sucursal_autorizada(self):
        encargado = User.objects.create_user(username="encargado_graficas")
        PerfilUsuario.objects.filter(usuario=encargado).update(administracion=True)
        self.centro.usuarios.add(encargado)

        self.venta(self.norte, "200.00")
        self.venta(self.ajena, "400.00")

        self.client.force_login(encargado)
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["grafica_sucursales"]["labels"], ["Centro"])
        self.assertEqual(respuesta.context["grafica_sucursales"]["values"], [0.0])
        self.assertFalse(respuesta.context["grafica_sucursales"]["has_data"])
        self.assertFalse(respuesta.context["grafica_horas"]["has_data"])
        self.assertNotContains(respuesta, "data-erp-chart")
        self.assertContains(respuesta, "Sin ventas confirmadas hoy.")
        self.assertNotContains(respuesta, "Norte")
        self.assertNotContains(respuesta, "Ajena")

        # Si sí hay ventas en Centro, Norte y Ajena siguen excluidas del JSON
        self.venta(self.centro, "55.00")
        con_venta = self.client.get(self.url)
        html = con_venta.content.decode()
        bloque = html.split('<script id="ventas-hoy-sucursales-data" type="application/json">', 1)[1].split("</script>", 1)[0]
        datos_json = json.loads(bloque)
        self.assertEqual(datos_json["labels"], ["Centro"])
        self.assertEqual(datos_json["values"], [55.0])

    def test_sucursal_administrativa_excluida_en_ventas_hoy(self):
        admin_suc = Sucursal.objects.create(
            nombre="Oficina Central",
            empresa=self.empresa,
            tipo=Sucursal.Tipo.ADMINISTRATIVA,
        )
        self.venta(self.centro, "120.00")
        self.venta(admin_suc, "900.00")

        self.client.force_login(self.admin)
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["resumen"]["total"], Decimal("120.00"))
        self.assertEqual(
            [x["sucursal"] for x in respuesta.context["sucursales_hoy"]],
            [self.centro, self.norte],
        )
        self.assertEqual(respuesta.context["grafica_sucursales"]["labels"], ["Centro", "Norte"])
        self.assertNotContains(respuesta, "Oficina Central")
        self.assertEqual(self.client.get(self.url, {"sucursal": admin_suc.pk}).status_code, 400)

        tx = self.client.get(self.url, {"seccion": "transacciones"})
        self.assertEqual([v.sucursal_id for v in tx.context["transacciones"]], [self.centro.pk])


class DashboardSucursalAdministrativaTests(TestCase):
    def setUp(self):
        self.dueno = User.objects.create_user(username="dueno_dash_adm")
        PerfilUsuario.objects.filter(usuario=self.dueno).update(administracion=True)
        self.empresa = Empresa.objects.create(nombre="Empresa Dash", propietario=self.dueno)
        self.operativa = Sucursal.objects.create(
            nombre="Sucursal Centro",
            empresa=self.empresa,
            tipo=Sucursal.Tipo.OPERATIVA,
        )
        self.administrativa = Sucursal.objects.create(
            nombre="Administración",
            empresa=self.empresa,
            tipo=Sucursal.Tipo.ADMINISTRATIVA,
        )
        self.categoria = CategoriaGasto.objects.create(nombre="Servicios", empresa=self.empresa)
        self.url = reverse("dashboard:home")

    def test_dashboard_conserva_ventas_y_gastos_operativos_y_alertas_servicios_de_todas(self):
        hoy = timezone.localdate()
        inicio_semana = hoy - timedelta(days=hoy.weekday())
        fin_semana = inicio_semana + timedelta(days=6)

        # Ventas hoy
        Venta.objects.create(
            sucursal=self.operativa, usuario=self.dueno, fecha_hora=timezone.now(),
            metodo_pago="efectivo", estado="confirmada",
            subtotal=Decimal("200.00"), descuento=Decimal("0.00"),
            total=Decimal("200.00"), efectivo=Decimal("200.00"), tarjeta=Decimal("0.00"),
        )
        Venta.objects.create(
            sucursal=self.administrativa, usuario=self.dueno, fecha_hora=timezone.now(),
            metodo_pago="efectivo", estado="confirmada",
            subtotal=Decimal("500.00"), descuento=Decimal("0.00"),
            total=Decimal("500.00"), efectivo=Decimal("500.00"), tarjeta=Decimal("0.00"),
        )
        # Ventas semana y mes
        ResumenSemanal.objects.create(
            sucursal=self.operativa, fecha_inicio=inicio_semana, fecha_fin=fin_semana,
            efectivo=Decimal("300.00"), tarjeta=Decimal("100.00"),
        )
        ResumenSemanal.objects.create(
            sucursal=self.administrativa, fecha_inicio=inicio_semana, fecha_fin=fin_semana,
            efectivo=Decimal("700.00"), tarjeta=Decimal("0.00"),
        )
        VentaDiaria.objects.create(
            sucursal=self.operativa, usuario=self.dueno, fecha=hoy,
            efectivo=Decimal("1000.00"), tarjeta=Decimal("250.00"),
        )
        VentaDiaria.objects.create(
            sucursal=self.administrativa, usuario=self.dueno, fecha=hoy,
            efectivo=Decimal("900.00"), tarjeta=Decimal("0.00"),
        )
        # Gastos mes
        Gasto.objects.create(
            sucursal=self.operativa, fecha=hoy, categoria=self.categoria,
            monto=Decimal("400.00"), usuario=self.dueno,
        )
        Gasto.objects.create(
            sucursal=self.administrativa, fecha=hoy, categoria=self.categoria,
            monto=Decimal("800.00"), usuario=self.dueno,
        )
        # Cortes automáticos
        CorteCaja.objects.create(
            sucursal=self.operativa, fecha=hoy, responsable=self.dueno,
            tipo=CorteCaja.Tipo.AUTOMATICO, verificado=False, efectivo=Decimal("200.00"),
        )
        CorteCaja.objects.create(
            sucursal=self.administrativa, fecha=hoy, responsable=self.dueno,
            tipo=CorteCaja.Tipo.AUTOMATICO, verificado=False, efectivo=Decimal("500.00"),
        )
        # Servicios recurrentes vencidos o por vencer (día de pago = hoy.day para que aparezca en por vencer)
        serv_op = ServicioRecurrente.objects.create(
            sucursal=self.operativa, categoria=self.categoria,
            nombre="Luz Centro", monto_estimado=Decimal("100.00"), dia_pago=hoy.day,
        )
        serv_adm = ServicioRecurrente.objects.create(
            sucursal=self.administrativa, categoria=self.categoria,
            nombre="Internet Oficina", monto_estimado=Decimal("150.00"), dia_pago=hoy.day,
        )

        self.client.force_login(self.dueno)
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 200)

        # Solo operativas en selector financiero, ventas, gastos, utilidad y cortes
        self.assertEqual(list(respuesta.context["sucursales"]), [self.operativa])
        self.assertEqual(respuesta.context["total_ventas_hoy"], Decimal("200.00"))
        self.assertEqual(respuesta.context["total_ventas_semana"], Decimal("400.00"))
        self.assertEqual(respuesta.context["total_ventas"], Decimal("1250.00"))
        self.assertEqual(respuesta.context["total_gastos"], Decimal("400.00"))
        self.assertEqual(respuesta.context["utilidad"], Decimal("850.00"))
        self.assertEqual(
            [c.sucursal_id for c in respuesta.context["cortes_automaticos_pendientes"]],
            [self.operativa.pk],
        )

        # Servicios: por default aparecen todas (operativa + administrativa)
        servicios_default = [item["servicio"].pk for item in respuesta.context["servicios_por_vencer"]]
        self.assertCountEqual(servicios_default, [serv_op.pk, serv_adm.pk])
        self.assertCountEqual(
            list(respuesta.context["sucursales_servicios"]),
            [self.operativa, self.administrativa],
        )

        # Filtrar alertas de servicios por la sucursal administrativa
        filtrada_adm = self.client.get(self.url, {"sucursal_servicio": self.administrativa.pk})
        self.assertEqual(filtrada_adm.status_code, 200)
        self.assertEqual(
            [item["servicio"].pk for item in filtrada_adm.context["servicios_por_vencer"]],
            [serv_adm.pk],
        )
        # Las finanzas siguen siendo únicamente de sucursales operativas
        self.assertEqual(filtrada_adm.context["total_gastos"], Decimal("400.00"))
        self.assertEqual(filtrada_adm.context["total_ventas"], Decimal("1250.00"))

        # Intentar pasar sucursal administrativa en el filtro financiero la ignora
        intento_fin = self.client.get(self.url, {"sucursal": self.administrativa.pk})
        self.assertIsNone(intento_fin.context["sucursal_seleccionada"])
        self.assertEqual(intento_fin.context["total_gastos"], Decimal("400.00"))

    def test_recomendacion_compra_ignora_sucursal_administrativa(self):
        variante = VarianteProducto.objects.create(
            producto=Producto.objects.create(nombre="Leche", tipo="insumo", controlar_inventario=True),
            nombre="Entera", unidad_medida="l",
        )
        proveedor = Proveedor.objects.create(propietario=self.dueno, nombre="Prov", telefono="5550000")
        ConfiguracionCompraInsumo.objects.create(
            empresa=self.empresa, variante=variante, proveedor=proveedor,
            plazo_entrega_dias=2, presentacion_compra=12,
        )
        self.client.force_login(self.dueno)
        datos = {
            "variante": variante, "empresa": self.empresa,
            "sucursales": [
                {"sucursal": self.operativa, "dias_cobertura": Decimal("2"),
                 "promedio_diario": Decimal("5"), "pedir_hoy": True, "motivo_revision": None},
            ],
            "proveedor": proveedor, "pedir_hoy": True,
            "cantidad_sugerida": Decimal("12"), "cantidad_presentaciones": 1,
            "nombre_presentacion": "caja", "presentacion_compra": Decimal("12"),
            "motivo_revision": None,
        }
        with patch("apps.compras.queries_recomendacion.sugerencia_compra_centralizada", return_value=datos) as calc:
            respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual([s.pk for s in calc.call_args.args[0]], [self.operativa.pk])
        self.assertEqual(respuesta.context["resumen_compra"]["pedir"], 1)
        self.assertEqual(respuesta.context["resumen_compra"]["pendientes"], 0)
