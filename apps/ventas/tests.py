import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.inventario.models import (
    CategoriaProducto,
    GrupoModificador,
    InventarioInicialAutorizado,
    InventarioInicialDetalle,
    Modificador,
    Producto,
    Receta,
    RecetaDetalle,
    VarianteModificador,
    VarianteProducto,
)
from apps.inventario.services import existencias_actuales_por_variante
from apps.sucursales.models import Sucursal
from apps.promociones.models import Promocion, PromocionDetalle


class ExistenciasCatalogoPOSTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_superuser(username="cajero")
        cls.centro = Sucursal.objects.create(nombre="Centro")
        cls.norte = Sucursal.objects.create(nombre="Norte")

        topping = Producto.objects.create(nombre="Toppings", tipo="ambos", controlar_inventario=True)
        cls.oreo = VarianteProducto.objects.create(producto=topping, nombre="Oreo", precio_venta=12)
        cls.nuez = VarianteProducto.objects.create(producto=topping, nombre="Nuez", precio_venta=12)
        cono = Producto.objects.create(nombre="Cono", controlar_inventario=False)
        cls.cono = VarianteProducto.objects.create(producto=cono, nombre="Sencillo", precio_venta=15)
        grupo = GrupoModificador.objects.create(nombre="Extras")
        con_oreo = Modificador.objects.create(grupo=grupo, nombre="Con Oreo", insumo=cls.oreo)
        sin_extra = Modificador.objects.create(grupo=grupo, nombre="Sin extra")
        VarianteModificador.objects.create(variante=cls.cono, modificador=con_oreo, cantidad=Decimal("0.5"))
        VarianteModificador.objects.create(variante=cls.cono, modificador=sin_extra)

        jarabe = Producto.objects.create(nombre="Jarabes", tipo="ambos", controlar_inventario=True)
        cls.fresa = VarianteProducto.objects.create(producto=jarabe, nombre="Fresa", unidad_medida="ml", precio_venta=10)
        cls.chocolate = VarianteProducto.objects.create(producto=jarabe, nombre="Chocolate", unidad_medida="g", precio_venta=10)
        for sucursal, saldos in (
            (cls.centro, [(cls.oreo, 8), (cls.nuez, 0), (cls.fresa, Decimal("3.5")), (cls.chocolate, 10)]),
            (cls.norte, [(cls.oreo, 3)]),
        ):
            corte = InventarioInicialAutorizado.objects.create(
                sucursal=sucursal, usuario=cls.usuario,
                estado=InventarioInicialAutorizado.Estado.AUTORIZADO,
                fecha_corte=timezone.now() - timedelta(hours=1),
            )
            for variante, cantidad in saldos:
                InventarioInicialDetalle.objects.create(inventario=corte, variante=variante, cantidad=cantidad)

    def setUp(self):
        self.client.force_login(self.usuario)
        self.url = reverse("ventas:pos_nueva_venta")

    def activar(self, sucursal):
        sesion = self.client.session
        sesion["sucursal_activa_id"] = sucursal.pk
        sesion.save()

    def test_una_consulta_muestra_tarjetas_variantes_e_insumos(self):
        self.activar(self.centro)
        with patch("apps.ventas.views.existencias_actuales_por_variante", wraps=existencias_actuales_por_variante) as calcular:
            respuesta = self.client.get(self.url)
        calcular.assert_called_once_with(self.centro)
        self.assertContains(respuesta, "8 pzas")
        catalogo = respuesta.context["catalogo_pos"]
        toppings = catalogo[str(self.oreo.producto_id)]
        self.assertEqual(toppings["existencia"], "8 pzas")
        self.assertEqual({variante["nombre"]: variante["existencia"] for variante in toppings["variantes"]}, {
            "Nuez": "0 pzas", "Oreo": "8 pzas",
        })
        cono = catalogo[str(self.cono.producto_id)]
        self.assertIsNone(cono["existencia"])
        opciones = cono["variantes"][0]["grupos"][0]["opciones"]
        self.assertEqual({opcion["nombre"]: opcion["existencia_insumo"] for opcion in opciones}, {
            "Con Oreo": "8 pzas", "Sin extra": None,
        })
        jarabes = catalogo[str(self.fresa.producto_id)]
        self.assertEqual(jarabes["existencia"], "Ver existencias")
        self.assertEqual({variante["nombre"]: variante["existencia"] for variante in jarabes["variantes"]}, {
            "Chocolate": "10 g", "Fresa": "3.5 ml",
        })

    def test_al_cambiar_sucursal_se_distinguen_cero_y_falta_de_corte(self):
        self.activar(self.norte)
        respuesta = self.client.get(self.url)
        toppings = respuesta.context["catalogo_pos"][str(self.oreo.producto_id)]
        self.assertEqual(toppings["existencia"], "Ver existencias")
        self.assertEqual({variante["nombre"]: variante["existencia"] for variante in toppings["variantes"]}, {
            "Nuez": "Sin inventario inicial", "Oreo": "3 pzas",
        })

        self.activar(self.centro)
        datos = {"accion": "calcular", "items_json": json.dumps([
            {"variante_id": self.nuez.pk, "cantidad": 1, "modificadores_ids": []},
        ])}
        respuesta = self.client.post(self.url, datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["total"], "12.00")

    def test_insumos_de_receta_activa_por_sucursal_y_dato_faltante(self):
        categoria = CategoriaProducto.objects.create(nombre="Envases y desechables")
        self.oreo.producto.categoria = categoria
        self.oreo.producto.save(update_fields=["categoria"])
        helado = VarianteProducto.objects.create(
            producto=Producto.objects.create(nombre="Helado", tipo="insumo", controlar_inventario=True),
            nombre="Base", unidad_medida="l",
        )
        receta = Receta.objects.create(variante_vendida=self.cono)
        RecetaDetalle.objects.create(receta=receta, insumo=self.oreo, cantidad=1)
        RecetaDetalle.objects.create(receta=receta, insumo=self.nuez, cantidad=1)
        RecetaDetalle.objects.create(receta=receta, insumo=helado, cantidad=Decimal("0.1"))

        litro = Producto.objects.create(nombre="Litro", controlar_inventario=True)
        litro_a = VarianteProducto.objects.create(producto=litro, nombre="Sencillo", precio_venta=90)
        litro_b = VarianteProducto.objects.create(producto=litro, nombre="Con topping", precio_venta=100)
        envase_litro = VarianteProducto.objects.create(
            producto=Producto.objects.create(nombre="Envases", tipo="insumo", categoria=categoria, controlar_inventario=True),
            nombre="Envase litro", unidad_medida="pza",
        )
        for v_litro in (litro_a, litro_b):
            rec_litro = Receta.objects.create(variante_vendida=v_litro)
            RecetaDetalle.objects.create(receta=rec_litro, insumo=envase_litro, cantidad=1)

        self.activar(self.centro)
        respuesta = self.client.get(self.url)
        insumos = respuesta.context["catalogo_pos"][str(self.cono.producto_id)]["variantes"][0]["insumos_receta"]
        self.assertEqual([item["existencia"] for item in insumos], ["0 pzas", "8 pzas"])
        self.assertIn({"nombre": "Toppings · Oreo", "existencia": "8 pzas"}, insumos)
        self.assertContains(respuesta, ">Oreo: 8 pzas</span>")
        self.assertNotContains(respuesta, "Toppings · Oreo: 8 pzas")
        self.assertNotContains(respuesta, "Envase litro:")
        self.assertEqual(respuesta.context["catalogo_pos"][str(litro.pk)]["envases_tarjeta"], [])
        self.assertEqual(
            len(respuesta.context["catalogo_pos"][str(litro.pk)]["variantes"][0]["insumos_receta"]),
            1,
        )
        self.assertNotContains(respuesta, "Helado · Base:")

        self.activar(self.norte)
        insumos = self.client.get(self.url).context["catalogo_pos"][str(self.cono.producto_id)]["variantes"][0]["insumos_receta"]
        self.assertEqual([item["existencia"] for item in insumos], ["No disponible (Unidad)", "3 pzas"])

        receta.activa = False
        receta.save(update_fields=["activa"])
        self.assertEqual(self.client.get(self.url).context["catalogo_pos"][str(self.cono.producto_id)]["variantes"][0]["insumos_receta"], [])

    def test_snapshot_pos_incluye_reglas_y_contexto(self):
        self.activar(self.centro)
        promocion = Promocion.objects.create(
            nombre="Dos conos", tipo=Promocion.Tipo.PRECIO_GRUPO,
            precio_grupo=Decimal("25.00"),
        )
        detalle = PromocionDetalle.objects.create(
            promocion=promocion, producto=self.cono.producto,
            cualquier_variante=True, cantidad=2,
        )
        detalle.sucursales.add(self.centro)
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, f'action="{self.url}" id="venta-form"')
        self.assertContains(respuesta, 'id="catalogo-pos"')
        self.assertContains(respuesta, 'id="promociones-pos"')
        self.assertEqual(respuesta.context["pos_usuario_id"], self.usuario.pk)
        self.assertEqual(respuesta.context["pos_empresa_id"], self.centro.empresa_id or "")
        self.assertEqual(respuesta.context["promociones_pos"][0]["detalles"][0]["variantes"], [self.cono.pk])
        self.assertEqual(respuesta.context["promociones_pos"][0]["precio_grupo"], "25.00")

    def test_service_worker_solo_expone_script_estatico(self):
        respuesta = self.client.get(reverse("ventas:pos_offline_sw"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Service-Worker-Allowed"], "/ventas/pos/")
        self.assertContains(respuesta, 'request.mode === "navigate"')

    def test_manifest_pos_inicia_en_contexto_autorizado(self):
        self.activar(self.centro)
        respuesta = self.client.get(reverse("ventas:pos_manifest"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["start_url"],
            self.url + f"?offline={self.usuario.pk}:{self.centro.empresa_id or ''}:{self.centro.pk}")
        self.assertEqual(respuesta.json()["scope"], "/ventas/pos/")
        self.assertContains(self.client.get(self.url),
            f'href="{reverse("ventas:pos_manifest")}"')

    def test_promocion_compra_lleva_no_se_exporta_a_otra_sucursal(self):
        promocion = Promocion.objects.create(
            nombre="Solo centro", tipo=Promocion.Tipo.COMPRA_LLEVA,
            cantidad_compra=2, cantidad_lleva=3,
        )
        detalle = PromocionDetalle.objects.create(
            promocion=promocion, producto=self.cono.producto,
            cualquier_variante=True,
        )
        detalle.sucursales.add(self.centro)
        self.activar(self.norte)
        promociones = self.client.get(self.url).context["promociones_pos"]
        self.assertEqual(promociones, [])

    def test_casos_de_totales_coinciden_con_calculo_local(self):
        self.activar(self.centro)
        config = VarianteModificador.objects.get(
            variante=self.cono, modificador__nombre="Sin extra",
        )
        config.precio_extra = Decimal("2.50")
        config.save(update_fields=["precio_extra"])
        datos = {"accion": "calcular", "items_json": json.dumps([{
            "variante_id": self.cono.pk, "cantidad": 3,
            "modificadores_ids": [config.modificador_id],
        }])}
        base = self.client.post(self.url, datos).json()
        self.assertEqual((base["subtotal"], base["total"]), ("52.50", "52.50"))
        promocion = Promocion.objects.create(
            nombre="3x2", tipo=Promocion.Tipo.COMPRA_LLEVA,
            cantidad_compra=2, cantidad_lleva=3,
        )
        PromocionDetalle.objects.create(
            promocion=promocion, producto=self.cono.producto,
            cualquier_variante=True,
        )
        self.assertEqual(self.client.post(self.url, datos).json()["total"], "37.50")
        promocion.delete()
        promocion = Promocion.objects.create(
            nombre="2 por 25", tipo=Promocion.Tipo.PRECIO_GRUPO,
            precio_grupo=Decimal("25.00"),
        )
        PromocionDetalle.objects.create(
            promocion=promocion, producto=self.cono.producto,
            cualquier_variante=True, cantidad=2,
        )
        self.assertEqual(self.client.post(self.url, datos).json()["total"], "47.50")

    def test_aviso_agrupa_variantes_bajo_minimo_y_respeta_sucursal(self):
        VarianteProducto.objects.filter(pk=self.oreo.pk).update(stock_minimo_preparacion=5)
        VarianteProducto.objects.filter(pk=self.nuez.pk).update(stock_minimo_preparacion=2)
        self.activar(self.centro)
        respuesta = self.client.get(self.url)
        self.assertEqual([item["nombre"] for item in respuesta.context["por_preparar"]], ["Toppings · Nuez"])
        self.assertContains(respuesta, "Favor de preparar Toppings · Nuez · quedan 0 pzas · el mínimo es 2 pzas")
        self.assertContains(respuesta, 'id="modal-preparar"', count=1)
        self.assertContains(respuesta, f'href="{reverse("inventario:preparacion_list")}"')
        self.assertContains(respuesta, "Continuar vendiendo")

        self.activar(self.norte)
        respuesta = self.client.get(self.url)
        self.assertEqual([item["nombre"] for item in respuesta.context["por_preparar"]], ["Toppings · Oreo"])
        self.assertNotContains(respuesta, "Favor de preparar Toppings · Nuez")

    def test_aviso_desaparece_al_alcanzar_minimo_y_sin_configuracion(self):
        self.activar(self.norte)
        self.assertNotContains(self.client.get(self.url), 'id="modal-preparar"')
        VarianteProducto.objects.filter(pk=self.oreo.pk).update(stock_minimo_preparacion=5)
        self.assertContains(self.client.get(self.url), "Favor de preparar Toppings · Oreo · quedan 3 pzas · el mínimo es 5 pzas")
        InventarioInicialDetalle.objects.filter(
            inventario__sucursal=self.norte, variante=self.oreo,
        ).update(cantidad=5)
        self.assertNotContains(self.client.get(self.url), 'id="modal-preparar"')

    def test_aviso_aparece_una_vez_por_cada_mitad_del_dia(self):
        self.activar(self.norte)
        VarianteProducto.objects.filter(pk=self.oreo.pk).update(stock_minimo_preparacion=5)
        fecha = timezone.localdate()
        manana = timezone.make_aware(timezone.datetime.combine(fecha, timezone.datetime.min.time().replace(hour=9)))
        tarde = manana.replace(hour=15)
        with patch("apps.ventas.views.timezone.localtime", return_value=manana):
            self.assertContains(self.client.get(self.url), 'id="modal-preparar"')
            self.assertNotContains(self.client.get(self.url), 'id="modal-preparar"')
        with patch("apps.ventas.views.timezone.localtime", return_value=tarde):
            self.assertContains(self.client.get(self.url), 'id="modal-preparar"')
            self.assertNotContains(self.client.get(self.url), 'id="modal-preparar"')

    def test_el_catalogo_recargado_refleja_el_consumo_despues_del_cobro(self):
        self.activar(self.centro)
        producto_id = str(self.oreo.producto_id)
        self.assertEqual(self.client.get(self.url).context["catalogo_pos"][producto_id]["existencia"], "8 pzas")
        datos = {"items_json": json.dumps([
            {"variante_id": self.oreo.pk, "cantidad": 1, "modificadores_ids": []},
        ])}
        cobro = reverse("ventas:pos_cobro")
        self.assertRedirects(self.client.post(self.url, datos), cobro, fetch_redirect_response=False)
        self.assertEqual(self.client.post(cobro, {"forma_pago": "tarjeta"}).status_code, 302)
        self.assertEqual(self.client.get(self.url).context["catalogo_pos"][producto_id]["existencia"], "7 pzas")

    def test_pos_calculo_servidor_es_constante_en_queries_sin_n_mas_1(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.activar(self.centro)
        grupo = GrupoModificador.objects.create(nombre="Salsas", minimo_selecciones=0, maximo_selecciones=2)
        m1 = Modificador.objects.create(grupo=grupo, nombre="Cajeta")
        m2 = Modificador.objects.create(grupo=grupo, nombre="Lechera")
        variantes = []
        for idx in range(12):
            p = Producto.objects.create(nombre=f"Vaso {idx}", controlar_inventario=False)
            v = VarianteProducto.objects.create(producto=p, nombre="Chico", precio_venta=Decimal("25.00"))
            VarianteModificador.objects.create(variante=v, modificador=m1, precio_extra=Decimal("3.00"))
            VarianteModificador.objects.create(variante=v, modificador=m2, precio_extra=Decimal("4.00"))
            variantes.append(v)

        items_1 = [{"variante_id": variantes[0].pk, "cantidad": "2", "modificadores_ids": [m1.pk]}]
        items_12 = [
            {"variante_id": v.pk, "cantidad": "1", "modificadores_ids": [m1.pk, m2.pk]}
            for v in variantes
        ]

        with CaptureQueriesContext(connection) as ctx_1:
            r1 = self.client.post(self.url, {"accion": "calcular", "items_json": json.dumps(items_1)})
        with CaptureQueriesContext(connection) as ctx_12:
            r12 = self.client.post(self.url, {"accion": "calcular", "items_json": json.dumps(items_12)})

        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r12.status_code, 200)
        self.assertEqual(r1.json()["total"], "56.00")
        self.assertEqual(r12.json()["total"], "384.00")
        # Sin N+1: 12 líneas con 2 modificadores cada una ejecutan el mismo número de queries que 1 línea.
        self.assertEqual(len(ctx_1), len(ctx_12))

    def test_pos_carga_catalogo_inmediato_y_reutiliza_calculo_local(self):
        self.activar(self.centro)
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "let catalogoDisponible = catalogoInicialValido;")
        self.assertContains(respuesta, "function actualizarCalculoCarrito()")
        self.assertContains(respuesta, "const nodosCarrito = new Map();")
        self.assertNotContains(respuesta, "let catalogoDisponible = false;")
