import json
from datetime import timedelta
from uuid import uuid4

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.inventario.models import (
    Producto, VarianteProducto, GrupoModificador, Modificador, VarianteModificador,
)
from apps.sucursales.models import Sucursal
from apps.promociones.models import Promocion, PromocionDetalle
from apps.ventas.models import Venta, VentaDetalle, VentaDetalleModificador, VentaPromocion


class POSOfflineSyncTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_superuser(username="cajero_offline")
        cls.sucursal = Sucursal.objects.create(nombre="Centro")
        cls.otra = Sucursal.objects.create(nombre="Norte")
        producto = Producto.objects.create(nombre="Cono", controlar_inventario=False)
        cls.variante = VarianteProducto.objects.create(
            producto=producto, nombre="Simple", precio_venta="15.00",
        )

    def setUp(self):
        self.client.force_login(self.usuario)
        sesion = self.client.session
        sesion["sucursal_activa_id"] = self.sucursal.pk
        sesion.save()
        self.url = reverse("ventas:pos_sincronizar")

    def datos(self, metodo="efectivo"):
        return {
            "uuid": str(uuid4()), "usuario_id": self.usuario.pk,
            "sucursal_id": self.sucursal.pk,
            "fecha_hora": (timezone.now() - timedelta(hours=1)).isoformat(),
            "items": [{"variante_id": self.variante.pk, "cantidad": "2", "modificadores_ids": []}],
            "subtotal": "30.00", "descuento": "0.00", "total": "30.00",
            "metodo_pago": metodo,
            "monto_recibido": "50.00" if metodo == "efectivo" else "0.00",
        }

    def enviar(self, datos):
        return self.client.post(self.url, data=json.dumps(datos), content_type="application/json")

    def test_tres_reintentos_crean_una_venta_y_unos_detalles(self):
        datos = self.datos()
        resultados = [self.enviar(datos) for _ in range(3)]
        self.assertTrue(all(r.status_code == 200 for r in resultados))
        self.assertEqual(len({r.json()["venta_id"] for r in resultados}), 1)
        venta = Venta.objects.get(offline_uuid=datos["uuid"])
        self.assertEqual(Venta.objects.count(), 1)
        self.assertEqual(VentaDetalle.objects.filter(venta=venta).count(), 1)
        self.assertEqual(venta.monto_recibido, 50)
        self.assertEqual(venta.cambio, 20)
        self.assertEqual(venta.fecha_hora.isoformat(), datos["fecha_hora"])
        cambiado = {**datos, "monto_recibido": "60.00"}
        self.assertEqual(self.enviar(cambiado).status_code, 409)
        self.assertEqual(Venta.objects.count(), 1)

    def test_tarjeta_externa_se_registra_sin_efectivo(self):
        respuesta = self.enviar(self.datos("tarjeta"))
        self.assertEqual(respuesta.status_code, 200)
        venta = Venta.objects.get()
        self.assertEqual(venta.tarjeta, 30)
        self.assertEqual(venta.efectivo, 0)

    def test_precio_y_contexto_se_validan_en_servidor(self):
        datos = self.datos()
        datos["total"] = "29.00"
        self.assertEqual(self.enviar(datos).status_code, 400)
        datos = self.datos()
        datos["sucursal_id"] = self.otra.pk
        self.assertEqual(self.enviar(datos).status_code, 400)
        datos = self.datos()
        datos["usuario_id"] = self.usuario.pk + 1
        self.assertEqual(self.enviar(datos).status_code, 400)
        self.assertFalse(Venta.objects.exists())

    def test_promocion_se_aplica_una_sola_vez_en_reintentos(self):
        promocion = Promocion.objects.create(
            nombre="3x2", tipo=Promocion.Tipo.COMPRA_LLEVA,
            cantidad_compra=2, cantidad_lleva=3,
        )
        PromocionDetalle.objects.create(
            promocion=promocion, producto=self.variante.producto,
            cualquier_variante=True,
        )
        datos = self.datos()
        datos["items"][0]["cantidad"] = "3"
        datos["subtotal"] = "45.00"
        datos["descuento"] = "15.00"
        datos["monto_recibido"] = "30.00"
        for _ in range(3):
            self.assertEqual(self.enviar(datos).status_code, 200)
        self.assertEqual(Venta.objects.count(), 1)
        self.assertEqual(VentaDetalle.objects.get().cantidad, 3)
        self.assertEqual(VentaPromocion.objects.count(), 1)

    def test_modificador_no_se_duplica_en_reintentos(self):
        grupo = GrupoModificador.objects.create(nombre="Extras")
        modificador = Modificador.objects.create(grupo=grupo, nombre="Chispas")
        VarianteModificador.objects.create(
            variante=self.variante, modificador=modificador, precio_extra="2.50",
        )
        datos = self.datos()
        datos["items"][0]["modificadores_ids"] = [modificador.pk]
        datos["subtotal"] = datos["total"] = "35.00"
        for _ in range(3):
            self.assertEqual(self.enviar(datos).status_code, 200)
        self.assertEqual(VentaDetalleModificador.objects.count(), 1)

    def test_pantallas_de_cierre_incluyen_bloqueo_local(self):
        for nombre in ("ventas:cierre_caja", "ventas:cierre_diario_flow"):
            with self.subTest(nombre=nombre):
                respuesta = self.client.get(reverse(nombre))
                self.assertEqual(respuesta.status_code, 200)
                self.assertContains(respuesta, "Comprobando ventas pendientes de sincronizar")
