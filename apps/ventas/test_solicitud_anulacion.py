from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.sucursales.models import Empresa, Sucursal
from apps.ventas.models import SolicitudAnulacionVenta, Venta
from apps.ventas.services_anulacion import anular_venta, usuario_puede_anular


class SolicitudAnulacionVentaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        owner = User.objects.create_user("owner_anul")
        cls.empresa_a = Empresa.objects.create(nombre="Empresa A", propietario=owner)
        cls.empresa_b = Empresa.objects.create(nombre="Empresa B", propietario=owner)
        cls.sucursal_a = Sucursal.objects.create(nombre="Sucursal A", empresa=cls.empresa_a)
        cls.sucursal_b = Sucursal.objects.create(nombre="Sucursal B", empresa=cls.empresa_b)

        cls.vendedor = User.objects.create_user("vendedor_anul")
        cls.vendedor.perfil.ventas = True
        cls.vendedor.perfil.save()
        cls.sucursal_a.usuarios.add(cls.vendedor)

        cls.admin_a = User.objects.create_user("admin_a")
        cls.admin_a.perfil.administracion = True
        cls.admin_a.perfil.save()
        cls.sucursal_a.usuarios.add(cls.admin_a)

        cls.admin_b = User.objects.create_user("admin_b")
        cls.admin_b.perfil.administracion = True
        cls.admin_b.perfil.save()
        cls.sucursal_b.usuarios.add(cls.admin_b)

    def _crear_venta(self, sucursal, usuario, total="50.00"):
        return Venta.objects.create(
            sucursal=sucursal,
            usuario=usuario,
            metodo_pago=Venta.MetodoPago.EFECTIVO,
            subtotal=Decimal(total),
            total=Decimal(total),
            efectivo=Decimal(total),
            monto_recibido=Decimal(total),
        )

    def _activar_sucursal(self, sucursal):
        session = self.client.session
        session["empresa_activa_id"] = sucursal.empresa_id
        session["sucursal_activa_id"] = sucursal.pk
        session.save()

    def test_permisos_anular_incluye_admin_de_sucursal(self):
        self.assertTrue(usuario_puede_anular(self.admin_a, sucursal=self.sucursal_a))
        self.assertFalse(usuario_puede_anular(self.admin_a, sucursal=self.sucursal_b))
        self.assertFalse(usuario_puede_anular(self.vendedor, sucursal=self.sucursal_a))

    def test_vendedor_solicita_y_no_puede_anular_ni_duplicar(self):
        venta = self._crear_venta(self.sucursal_a, self.vendedor)
        self.client.force_login(self.vendedor)
        self._activar_sucursal(self.sucursal_a)

        # Vendedor ve "Solicitar anular" y no puede anular directamente
        resp_tx = self.client.get(reverse("ventas:pos_transacciones"))
        self.assertContains(resp_tx, "Solicitar anular")
        self.assertNotContains(resp_tx, "Anular venta")
        self.assertEqual(self.client.get(reverse("ventas:venta_anular", args=[venta.pk])).status_code, 403)

        # Solicitar anulación con motivo
        resp = self.client.post(
            reverse("ventas:venta_solicitar_anulacion", args=[venta.pk]),
            {"motivo": "Cobro duplicado"},
        )
        self.assertRedirects(resp, reverse("ventas:pos_transacciones"))
        venta.refresh_from_db()
        self.assertEqual(venta.estado, Venta.EstadoVenta.CONFIRMADA)
        self.assertEqual(SolicitudAnulacionVenta.objects.filter(venta=venta, estado="pendiente").count(), 1)

        # Duplicado rechazado
        self.client.post(
            reverse("ventas:venta_solicitar_anulacion", args=[venta.pk]),
            {"motivo": "Intento duplicado"},
        )
        self.assertEqual(SolicitudAnulacionVenta.objects.filter(venta=venta).count(), 1)

        # Transacciones muestra badge
        resp_tx2 = self.client.get(reverse("ventas:pos_transacciones"))
        self.assertContains(resp_tx2, "Anulación solicitada")

        # Vendedor no puede resolver la solicitud
        sol = SolicitudAnulacionVenta.objects.get(venta=venta)
        resp_res = self.client.post(
            reverse("ventas:solicitud_anulacion_resolver", args=[sol.pk]),
            {"accion": "aprobar"},
        )
        self.assertEqual(resp_res.status_code, 403)

    def test_admin_aprueba_solicitud_y_aislamiento_entre_empresas(self):
        venta = self._crear_venta(self.sucursal_a, self.vendedor)
        sol = SolicitudAnulacionVenta.objects.create(
            venta=venta,
            sucursal=self.sucursal_a,
            solicitada_por=self.vendedor,
            motivo="Cliente canceló",
        )

        # Admin B no ve ni puede resolver solicitud de Empresa A
        self.client.force_login(self.admin_b)
        self._activar_sucursal(self.sucursal_b)
        resp_b = self.client.get(reverse("ventas:venta_list"))
        self.assertNotContains(resp_b, "Cliente canceló")
        resp_res_b = self.client.post(
            reverse("ventas:solicitud_anulacion_resolver", args=[sol.pk]),
            {"accion": "aprobar"},
        )
        self.assertEqual(resp_res_b.status_code, 404)

        # Admin A ve la solicitud y la aprueba -> anula la venta
        self.client.force_login(self.admin_a)
        self._activar_sucursal(self.sucursal_a)
        resp_a = self.client.get(reverse("ventas:venta_list"))
        self.assertContains(resp_a, "Solicitudes de anulación pendientes (1)")
        self.assertContains(resp_a, "Cliente canceló")

        resp_ok = self.client.post(
            reverse("ventas:solicitud_anulacion_resolver", args=[sol.pk]),
            {"accion": "aprobar", "observacion": "Autorizado"},
        )
        self.assertRedirects(resp_ok, reverse("ventas:venta_list"))
        venta.refresh_from_db()
        sol.refresh_from_db()
        self.assertEqual(venta.estado, Venta.EstadoVenta.ANULADA)
        self.assertEqual(venta.anulada_por, self.admin_a)
        self.assertEqual(venta.motivo_anulacion, "Cliente canceló")
        self.assertEqual(sol.estado, SolicitudAnulacionVenta.Estado.APROBADA)
        self.assertEqual(sol.revisada_por, self.admin_a)
        self.assertEqual(sol.observacion_revision, "Autorizado")

    def test_admin_rechaza_solicitud_sin_anular_venta(self):
        venta = self._crear_venta(self.sucursal_a, self.vendedor)
        sol = SolicitudAnulacionVenta.objects.create(
            venta=venta,
            sucursal=self.sucursal_a,
            solicitada_por=self.vendedor,
            motivo="Error supuesto",
        )
        self.client.force_login(self.admin_a)
        self._activar_sucursal(self.sucursal_a)
        self.client.post(
            reverse("ventas:solicitud_anulacion_resolver", args=[sol.pk]),
            {"accion": "rechazar", "observacion": "Sí se entregó"},
        )
        venta.refresh_from_db()
        sol.refresh_from_db()
        self.assertEqual(venta.estado, Venta.EstadoVenta.CONFIRMADA)
        self.assertEqual(sol.estado, SolicitudAnulacionVenta.Estado.RECHAZADA)
        self.assertEqual(sol.observacion_revision, "Sí se entregó")

    def test_anulacion_directa_cierra_solicitud_pendiente(self):
        venta = self._crear_venta(self.sucursal_a, self.vendedor)
        sol = SolicitudAnulacionVenta.objects.create(
            venta=venta,
            sucursal=self.sucursal_a,
            solicitada_por=self.vendedor,
            motivo="Motivo original",
        )
        anular_venta(
            venta_id=venta.pk,
            usuario=self.admin_a,
            motivo="Anulada directo",
            sucursales_autorizadas=Sucursal.objects.filter(pk=self.sucursal_a.pk),
        )
        sol.refresh_from_db()
        self.assertEqual(sol.estado, SolicitudAnulacionVenta.Estado.APROBADA)
