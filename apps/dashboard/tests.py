from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.compras.models import ConfiguracionCompraInsumo, Proveedor
from apps.inventario.models import MovimientoInventario, Producto, VarianteProducto
from apps.sucursales.models import Empresa, Sucursal
from apps.usuarios.models import PerfilUsuario
from apps.ventas.models import Venta


class RecomendacionesDashboardTests(TestCase):
    def setUp(self):
        self.dueno = User.objects.create_user(username="dueno")
        PerfilUsuario.objects.create(usuario=self.dueno, administracion=True)
        self.empresa = Empresa.objects.create(nombre="Helados", propietario=self.dueno)
        self.centro = Sucursal.objects.create(nombre="Centro", empresa=self.empresa)
        self.norte = Sucursal.objects.create(nombre="Norte", empresa=self.empresa)
        self.variante = VarianteProducto.objects.create(
            producto=Producto.objects.create(nombre="Base de helado", tipo="insumo", controlar_inventario=True),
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
            producto=Producto.objects.create(nombre="Otra base", tipo="insumo", controlar_inventario=True),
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
        PerfilUsuario.objects.create(usuario=encargado, administracion=True)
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
        PerfilUsuario.objects.create(usuario=usuario, administracion=False)
        self.centro.usuarios.add(usuario)
        self.client.force_login(usuario)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.get(reverse("compras:recomendaciones")).status_code, 403)

    def test_usuario_sin_perfil_administrativo_no_ve_recomendaciones(self):
        usuario = User.objects.create_user(username="sin_perfil")
        self.centro.usuarios.add(usuario)
        self.client.force_login(usuario)
        self.assertEqual(self.client.get(reverse("compras:recomendaciones")).status_code, 403)
        dashboard = self.client.get(self.url)
        self.assertEqual(dashboard.status_code, 200)
        self.assertNotContains(dashboard, 'id="que-pedir-hoy"')
        self.assertNotIn("Compras", [item["titulo"] for item in dashboard.context["sidebar_menu"]])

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


class VentasHoyTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="admin_hoy")
        PerfilUsuario.objects.create(usuario=self.admin, administracion=True)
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
        PerfilUsuario.objects.create(usuario=usuario, administracion=False)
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
        self.assertContains(respuesta, 'id="chat" type="button" disabled')
        html = respuesta.content.decode()
        self.assertLess(html.index('id="refresh"'), html.index('id="sucursal"'))
        self.assertLess(html.index('id="sucursal"'), html.index('class="grid"'))
        self.assertContains(respuesta, '>Aurora</button>')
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
        PerfilUsuario.objects.create(usuario=usuario, ventas=True)
        self.client.force_login(usuario)
        respuesta = self.client.get(reverse("inicio"), HTTP_USER_AGENT="Mozilla/5.0 (Linux; Android 14; Mobile)")
        self.assertRedirects(respuesta, reverse("ventas:pos_nueva_venta"), fetch_redirect_response=False)
