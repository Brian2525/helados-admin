import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch
from uuid import UUID, uuid4

from django.contrib.auth.models import User
from django.db import close_old_connections
from django.test import Client, TestCase, TransactionTestCase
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
from apps.promociones.models import Promocion, PromocionDetalle
from apps.sucursales.models import Empresa, Sucursal
from apps.ventas.models import (
    Venta,
    VentaDetalle,
    VentaDetalleModificador,
    VentaPromocion,
)


def _crear_escenario_pos():
    usuario = User.objects.create_user(username="cajero_pos", password="x")
    otro_usuario = User.objects.create_user(username="otro_cajero", password="x")
    empresa = Empresa.objects.create(nombre="Heladería Test", propietario=usuario)
    sucursal = Sucursal.objects.create(nombre="Centro", empresa=empresa, propietario=usuario)
    otra_sucursal = Sucursal.objects.create(nombre="Norte", empresa=empresa, propietario=usuario)
    sucursal.usuarios.add(usuario, otro_usuario)
    otra_sucursal.usuarios.add(usuario)

    producto = Producto.objects.create(
        nombre="Cono",
        empresa=empresa,
        tipo="ambos",
        controlar_inventario=True,
    )
    variante = VarianteProducto.objects.create(
        producto=producto,
        nombre="Sencillo",
        precio_venta=Decimal("20.00"),
    )

    topping_prod = Producto.objects.create(
        nombre="Toppings",
        empresa=empresa,
        tipo="ambos",
        controlar_inventario=True,
    )
    insumo_oreo = VarianteProducto.objects.create(
        producto=topping_prod,
        nombre="Oreo",
        precio_venta=Decimal("5.00"),
    )
    grupo = GrupoModificador.objects.create(nombre="Extras")
    modificador = Modificador.objects.create(
        grupo=grupo,
        nombre="Con Oreo",
        insumo=insumo_oreo,
    )
    VarianteModificador.objects.create(
        variante=variante,
        modificador=modificador,
        precio_extra=Decimal("5.00"),
        cantidad=Decimal("1.00"),
    )

    promocion = Promocion.objects.create(
        nombre="3x2 Conos",
        tipo=Promocion.Tipo.COMPRA_LLEVA,
        cantidad_compra=2,
        cantidad_lleva=3,
    )
    PromocionDetalle.objects.create(
        promocion=promocion,
        producto=producto,
        cualquier_variante=True,
    )

    corte = InventarioInicialAutorizado.objects.create(
        sucursal=sucursal,
        usuario=usuario,
        estado=InventarioInicialAutorizado.Estado.AUTORIZADO,
        fecha_corte=timezone.now() - timedelta(hours=1),
    )
    InventarioInicialDetalle.objects.create(
        inventario=corte,
        variante=variante,
        cantidad=Decimal("20.00"),
    )
    InventarioInicialDetalle.objects.create(
        inventario=corte,
        variante=insumo_oreo,
        cantidad=Decimal("20.00"),
    )

    return {
        "usuario": usuario,
        "otro_usuario": otro_usuario,
        "sucursal": sucursal,
        "otra_sucursal": otra_sucursal,
        "variante": variante,
        "insumo_oreo": insumo_oreo,
        "modificador": modificador,
        "promocion": promocion,
    }


class POSCobroConcurrenciaTests(TransactionTestCase):
    def test_dos_post_simultaneos_generan_una_sola_venta_y_un_solo_consumo(self):
        datos = _crear_escenario_pos()
        url_pos = reverse("ventas:pos_nueva_venta")
        url_cobro = reverse("ventas:pos_cobro")

        cliente_base = Client()
        cliente_base.force_login(datos["usuario"])
        sesion = cliente_base.session
        sesion["sucursal_activa_id"] = datos["sucursal"].pk
        sesion.save()

        items = [
            {
                "variante_id": datos["variante"].pk,
                "cantidad": "3",
                "modificadores_ids": [datos["modificador"].pk],
            }
        ]
        resp_pos = cliente_base.post(
            url_pos,
            {"sucursal_id": datos["sucursal"].pk, "items_json": json.dumps(items)},
        )
        self.assertRedirects(resp_pos, url_cobro, fetch_redirect_response=False)

        resp_get = cliente_base.get(url_cobro)
        self.assertEqual(resp_get.status_code, 200)
        operacion_uuid = resp_get.context["operacion_uuid"]
        self.assertTrue(operacion_uuid)

        session_cookie = cliente_base.cookies["sessionid"].value
        payload = {
            "operacion_uuid": operacion_uuid,
            "forma_pago": "efectivo",
            "monto_recibido": "100.00",
        }
        barrera = Barrier(2)

        def enviar_cobro():
            close_old_connections()
            cliente = Client()
            cliente.cookies["sessionid"] = session_cookie
            barrera.wait()
            try:
                return cliente.post(url_cobro, payload)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            respuestas = list(pool.map(lambda _: enviar_cobro(), range(2)))

        self.assertEqual(Venta.objects.count(), 1)
        venta = Venta.objects.get()
        self.assertEqual(venta.offline_uuid, UUID(operacion_uuid))
        self.assertEqual(VentaDetalle.objects.filter(venta=venta).count(), 1)
        self.assertEqual(VentaDetalle.objects.get(venta=venta).cantidad, Decimal("3.00"))
        self.assertEqual(VentaDetalleModificador.objects.filter(venta_detalle__venta=venta).count(), 1)
        self.assertEqual(VentaPromocion.objects.filter(venta=venta).count(), 1)

        url_exito = reverse("ventas:pos_exito", kwargs={"venta_id": venta.id})
        for resp in respuestas:
            self.assertEqual(resp.status_code, 302)
            self.assertEqual(resp["Location"], url_exito)

        existencias = existencias_actuales_por_variante(datos["sucursal"])
        self.assertEqual(existencias[datos["variante"].pk]["cantidad_teorica"], Decimal("17.00"))
        self.assertEqual(existencias[datos["variante"].pk]["consumo_teorico"], Decimal("3.00"))
        self.assertEqual(existencias[datos["insumo_oreo"].pk]["cantidad_teorica"], Decimal("17.00"))
        self.assertEqual(existencias[datos["insumo_oreo"].pk]["consumo_teorico"], Decimal("3.00"))


class POSCobroIdempotenciaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.datos = _crear_escenario_pos()
        cls.url_pos = reverse("ventas:pos_nueva_venta")
        cls.url_cobro = reverse("ventas:pos_cobro")
        cls.url_sync = reverse("ventas:pos_sincronizar")

    def setUp(self):
        self.client.force_login(self.datos["usuario"])
        self._activar_sucursal(self.client, self.datos["sucursal"])

    def _activar_sucursal(self, cliente, sucursal):
        sesion = cliente.session
        sesion["sucursal_activa_id"] = sucursal.pk
        sesion.save()

    def _iniciar_cobro(self, *, cantidad="3", con_modificador=True):
        items = [
            {
                "variante_id": self.datos["variante"].pk,
                "cantidad": str(cantidad),
                "modificadores_ids": [self.datos["modificador"].pk] if con_modificador else [],
            }
        ]
        resp_pos = self.client.post(
            self.url_pos,
            {"sucursal_id": self.datos["sucursal"].pk, "items_json": json.dumps(items)},
        )
        self.assertRedirects(resp_pos, self.url_cobro, fetch_redirect_response=False)
        resp_get = self.client.get(self.url_cobro)
        self.assertEqual(resp_get.status_code, 200)
        return resp_get

    def test_reintento_despues_de_perder_respuesta_recupera_venta_original(self):
        resp_get = self._iniciar_cobro(cantidad="3", con_modificador=True)
        operacion_uuid = resp_get.context["operacion_uuid"]
        self.assertContains(resp_get, f'value="{operacion_uuid}"')
        self.assertContains(resp_get, "Procesando…")

        payload = {
            "operacion_uuid": operacion_uuid,
            "forma_pago": "efectivo",
            "monto_recibido": "100.00",
        }
        resp1 = self.client.post(self.url_cobro, payload)
        self.assertEqual(Venta.objects.count(), 1)
        venta = Venta.objects.get()
        url_exito = reverse("ventas:pos_exito", kwargs={"venta_id": venta.id})
        self.assertRedirects(resp1, url_exito, fetch_redirect_response=False)
        self.assertNotIn("pos_venta", self.client.session)

        # Reintento HTML después de haberse limpiado pos_venta (respuesta perdida)
        resp2 = self.client.post(self.url_cobro, payload)
        self.assertRedirects(resp2, url_exito, fetch_redirect_response=False)

        # Reintento AJAX después de haberse limpiado pos_venta
        resp3 = self.client.post(
            self.url_cobro,
            payload,
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(resp3.status_code, 200)
        self.assertEqual(
            resp3.json(),
            {"ok": True, "venta_id": venta.id, "redirect_url": url_exito},
        )

        # Solo una venta, un detalle, un modificador, una promoción y un descuento de inventario
        self.assertEqual(Venta.objects.count(), 1)
        self.assertEqual(VentaDetalle.objects.count(), 1)
        self.assertEqual(VentaDetalleModificador.objects.count(), 1)
        self.assertEqual(VentaPromocion.objects.count(), 1)
        existencias = existencias_actuales_por_variante(self.datos["sucursal"])
        self.assertEqual(existencias[self.datos["variante"].pk]["cantidad_teorica"], Decimal("17.00"))
        self.assertEqual(existencias[self.datos["variante"].pk]["consumo_teorico"], Decimal("3.00"))
        self.assertEqual(existencias[self.datos["insumo_oreo"].pk]["cantidad_teorica"], Decimal("17.00"))
        self.assertEqual(existencias[self.datos["insumo_oreo"].pk]["consumo_teorico"], Decimal("3.00"))

    def test_dos_ventas_legitimas_identicas_con_identificadores_diferentes(self):
        uuid1 = self._iniciar_cobro(cantidad="1", con_modificador=False).context["operacion_uuid"]
        resp1 = self.client.post(
            self.url_cobro,
            {"operacion_uuid": uuid1, "forma_pago": "tarjeta"},
        )
        self.assertEqual(resp1.status_code, 302)

        uuid2 = self._iniciar_cobro(cantidad="1", con_modificador=False).context["operacion_uuid"]
        self.assertNotEqual(uuid1, uuid2)
        resp2 = self.client.post(
            self.url_cobro,
            {"operacion_uuid": uuid2, "forma_pago": "tarjeta"},
        )
        self.assertEqual(resp2.status_code, 302)
        self.assertNotEqual(resp1["Location"], resp2["Location"])

        self.assertEqual(Venta.objects.count(), 2)
        existencias = existencias_actuales_por_variante(self.datos["sucursal"])
        self.assertEqual(existencias[self.datos["variante"].pk]["cantidad_teorica"], Decimal("18.00"))
        self.assertEqual(existencias[self.datos["variante"].pk]["consumo_teorico"], Decimal("2.00"))

    def test_uuid_con_datos_incompatibles_o_otro_usuario_o_sucursal_se_rechaza(self):
        operacion_uuid = self._iniciar_cobro(cantidad="1", con_modificador=False).context["operacion_uuid"]
        resp1 = self.client.post(
            self.url_cobro,
            {
                "operacion_uuid": operacion_uuid,
                "forma_pago": "efectivo",
                "monto_recibido": "50.00",
            },
        )
        self.assertEqual(resp1.status_code, 302)
        self.assertEqual(Venta.objects.count(), 1)

        # 1. Forma de pago incompatible
        resp_metodo = self.client.post(
            self.url_cobro,
            {"operacion_uuid": operacion_uuid, "forma_pago": "tarjeta"},
        )
        self.assertEqual(resp_metodo.status_code, 409)

        # 2. Monto recibido incompatible
        resp_monto = self.client.post(
            self.url_cobro,
            {
                "operacion_uuid": operacion_uuid,
                "forma_pago": "efectivo",
                "monto_recibido": "60.00",
            },
        )
        self.assertEqual(resp_monto.status_code, 409)

        # 3. Otro usuario en la misma sucursal
        otro_cliente = Client()
        otro_cliente.force_login(self.datos["otro_usuario"])
        self._activar_sucursal(otro_cliente, self.datos["sucursal"])
        resp_usuario = otro_cliente.post(
            self.url_cobro,
            {
                "operacion_uuid": operacion_uuid,
                "forma_pago": "efectivo",
                "monto_recibido": "50.00",
            },
        )
        self.assertEqual(resp_usuario.status_code, 409)

        # 4. Mismo usuario desde otra sucursal activa
        self._activar_sucursal(self.client, self.datos["otra_sucursal"])
        resp_sucursal = self.client.post(
            self.url_cobro,
            {
                "operacion_uuid": operacion_uuid,
                "forma_pago": "efectivo",
                "monto_recibido": "50.00",
            },
        )
        self.assertEqual(resp_sucursal.status_code, 409)

        # 5. Nuevo carrito activo intentando reutilizar el UUID de una venta previa
        self._activar_sucursal(self.client, self.datos["sucursal"])
        uuid_nuevo = self._iniciar_cobro(cantidad="2", con_modificador=False).context["operacion_uuid"]
        resp_carrito_distinto = self.client.post(
            self.url_cobro,
            {
                "operacion_uuid": operacion_uuid,
                "forma_pago": "efectivo",
                "monto_recibido": "50.00",
            },
        )
        self.assertEqual(resp_carrito_distinto.status_code, 409)
        self.assertEqual(self.client.session["pos_venta"]["operacion_uuid"], uuid_nuevo)

        # 6. UUID con formato inválido
        resp_invalido = self.client.post(
            self.url_cobro,
            {"operacion_uuid": "uuid-invalido", "forma_pago": "tarjeta"},
        )
        self.assertEqual(resp_invalido.status_code, 400)
        self.assertEqual(Venta.objects.count(), 1)

    def test_operacion_fallida_permite_reintentar_con_mismo_uuid(self):
        operacion_uuid = self._iniciar_cobro(cantidad="3", con_modificador=True).context["operacion_uuid"]

        # 1. Error de validación (efectivo insuficiente) mantiene pos_venta y mismo UUID
        resp_insuficiente = self.client.post(
            self.url_cobro,
            {
                "operacion_uuid": operacion_uuid,
                "forma_pago": "efectivo",
                "monto_recibido": "10.00",
            },
        )
        self.assertEqual(resp_insuficiente.status_code, 200)
        self.assertEqual(resp_insuficiente.context["operacion_uuid"], operacion_uuid)
        self.assertEqual(Venta.objects.count(), 0)
        self.assertIn("pos_venta", self.client.session)

        # 2. Error con reversión atómica durante el registro permite reintentar
        with patch(
            "apps.ventas.views.aplicar_promociones_venta",
            side_effect=RuntimeError("Fallo simulado en promociones"),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    self.url_cobro,
                    {
                        "operacion_uuid": operacion_uuid,
                        "forma_pago": "efectivo",
                        "monto_recibido": "100.00",
                    },
                )

        self.assertEqual(Venta.objects.count(), 0)
        self.assertEqual(VentaDetalle.objects.count(), 0)
        self.assertEqual(VentaDetalleModificador.objects.count(), 0)
        self.assertEqual(VentaPromocion.objects.count(), 0)
        self.assertIn("pos_venta", self.client.session)
        self.assertEqual(self.client.session["pos_venta"]["operacion_uuid"], operacion_uuid)
        existencias_previas = existencias_actuales_por_variante(self.datos["sucursal"])
        self.assertEqual(existencias_previas[self.datos["variante"].pk]["cantidad_teorica"], Decimal("20.00"))
        self.assertEqual(existencias_previas[self.datos["insumo_oreo"].pk]["cantidad_teorica"], Decimal("20.00"))

        # 3. Reintento posterior con el mismo UUID completa la operación una sola vez
        resp_ok = self.client.post(
            self.url_cobro,
            {
                "operacion_uuid": operacion_uuid,
                "forma_pago": "efectivo",
                "monto_recibido": "100.00",
            },
        )
        self.assertEqual(Venta.objects.count(), 1)
        venta = Venta.objects.get()
        self.assertEqual(venta.offline_uuid, UUID(operacion_uuid))
        self.assertRedirects(
            resp_ok,
            reverse("ventas:pos_exito", kwargs={"venta_id": venta.id}),
            fetch_redirect_response=False,
        )
        self.assertEqual(VentaDetalle.objects.count(), 1)
        self.assertEqual(VentaDetalleModificador.objects.count(), 1)
        self.assertEqual(VentaPromocion.objects.count(), 1)
        existencias_finales = existencias_actuales_por_variante(self.datos["sucursal"])
        self.assertEqual(existencias_finales[self.datos["variante"].pk]["cantidad_teorica"], Decimal("17.00"))
        self.assertEqual(existencias_finales[self.datos["variante"].pk]["consumo_teorico"], Decimal("3.00"))
        self.assertEqual(existencias_finales[self.datos["insumo_oreo"].pk]["cantidad_teorica"], Decimal("17.00"))
        self.assertEqual(existencias_finales[self.datos["insumo_oreo"].pk]["consumo_teorico"], Decimal("3.00"))

    def test_ventas_offline_continuan_funcionando_y_aisladas_del_cobro_online(self):
        uuid_offline = str(uuid4())
        datos_offline = {
            "uuid": uuid_offline,
            "usuario_id": self.datos["usuario"].pk,
            "sucursal_id": self.datos["sucursal"].pk,
            "fecha_hora": (timezone.now() - timedelta(minutes=10)).isoformat(),
            "items": [
                {
                    "variante_id": self.datos["variante"].pk,
                    "cantidad": "1",
                    "modificadores_ids": [],
                }
            ],
            "subtotal": "20.00",
            "descuento": "0.00",
            "total": "20.00",
            "metodo_pago": "efectivo",
            "monto_recibido": "50.00",
        }
        resp1 = self.client.post(
            self.url_sync,
            data=json.dumps(datos_offline),
            content_type="application/json",
        )
        resp2 = self.client.post(
            self.url_sync,
            data=json.dumps(datos_offline),
            content_type="application/json",
        )
        self.assertEqual(resp1.status_code, 200)
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp1.json()["venta_id"], resp2.json()["venta_id"])
        self.assertEqual(Venta.objects.count(), 1)
        existencias = existencias_actuales_por_variante(self.datos["sucursal"])
        self.assertEqual(
            existencias[self.datos["variante"].pk]["consumo_teorico"], Decimal("1.00")
        )

        # No se puede recuperar una venta offline mediante el endpoint de cobro online
        resp_online = self.client.post(
            self.url_cobro,
            {
                "operacion_uuid": uuid_offline,
                "forma_pago": "efectivo",
                "monto_recibido": "50.00",
            },
        )
        self.assertEqual(resp_online.status_code, 409)
        self.assertEqual(Venta.objects.count(), 1)

    def test_colision_integrity_error_en_carrera_recupera_venta_original(self):
        operacion_uuid = self._iniciar_cobro(cantidad="1", con_modificador=False).context["operacion_uuid"]
        payload = {
            "operacion_uuid": operacion_uuid,
            "forma_pago": "efectivo",
            "monto_recibido": "50.00",
        }
        # Primera solicitud registra la venta en BD
        resp1 = self.client.post(self.url_cobro, payload)
        self.assertEqual(Venta.objects.count(), 1)
        venta = Venta.objects.get()
        url_exito = reverse("ventas:pos_exito", kwargs={"venta_id": venta.id})
        self.assertRedirects(resp1, url_exito, fetch_redirect_response=False)

        # Simula una segunda solicitud que leyó pos_venta antes de limpiarse
        # y no vio la venta en el lookup inicial, chocando con UNIQUE en BD (IntegrityError)
        sesion = self.client.session
        sesion["pos_venta"] = {
            "operacion_uuid": operacion_uuid,
            "sucursal_id": self.datos["sucursal"].pk,
            "sucursal_nombre": self.datos["sucursal"].nombre,
            "items": [
                {
                    "variante_id": self.datos["variante"].pk,
                    "producto_nombre": "Cono",
                    "variante_nombre": "Sencillo",
                    "cantidad": "1",
                    "precio_unitario": "20.00",
                    "subtotal": "20.00",
                    "modificadores_ids": [],
                }
            ],
            "subtotal": "20.00",
            "descuento": "0.00",
            "total": "20.00",
        }
        sesion.save()

        from apps.ventas.views import POSCobroView

        original_buscar = POSCobroView._buscar_venta_por_uuid
        llamadas = {"n": 0}

        def buscar_con_carrera(view_self, identificador):
            llamadas["n"] += 1
            if llamadas["n"] == 1:
                return None
            return original_buscar(view_self, identificador)

        with patch.object(POSCobroView, "_buscar_venta_por_uuid", buscar_con_carrera):
            resp2 = self.client.post(self.url_cobro, payload)

        self.assertRedirects(resp2, url_exito, fetch_redirect_response=False)
        self.assertEqual(Venta.objects.count(), 1)
        self.assertEqual(llamadas["n"], 2)
