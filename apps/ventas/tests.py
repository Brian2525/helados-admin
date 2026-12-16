import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.inventario.models import (
    GrupoModificador,
    InventarioInicialAutorizado,
    InventarioInicialDetalle,
    Modificador,
    Producto,
    VarianteModificador,
    VarianteProducto,
)
from apps.inventario.services import existencias_actuales_por_variante
from apps.sucursales.models import Sucursal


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
