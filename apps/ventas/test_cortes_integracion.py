from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.inventario.models import MovimientoInventario
from apps.sucursales.models import Empresa, Sucursal
from apps.ventas.caja_config import FONDO_CAMBIO
from apps.ventas.models import CierreDiario, CorteCaja, Venta, VentaDiaria
from apps.ventas.services_cortes import generar_corte_caja


@override_settings(CAJA_CORTES_DESDE=timezone.localdate())
class CortesPOSIntegracionTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.usuario = User.objects.create_superuser(username="cajero_prueba")
        empresa = Empresa.objects.create(nombre="Empresa A", propietario=self.usuario)
        self.sucursal = Sucursal.objects.create(nombre="Centro", empresa=empresa)
        self.otra = Sucursal.objects.create(nombre="Norte", empresa=empresa)
        self.fecha = timezone.localdate()
        self.client.force_login(self.usuario)
        self.activar(self.sucursal)
        self.url = reverse("ventas:cierre_caja")

    def activar(self, sucursal):
        sesion = self.client.session
        sesion["sucursal_activa_id"] = sucursal.pk
        sesion.save()

    def venta(self, monto, metodo, sucursal=None, instante=None):
        importe = Decimal(monto)
        return Venta.objects.create(
            sucursal=sucursal or self.sucursal, usuario=self.usuario,
            fecha_hora=instante or timezone.now(), metodo_pago=metodo,
            total=importe,
            efectivo=importe if metodo == Venta.MetodoPago.EFECTIVO else Decimal("0.00"),
            tarjeta=importe if metodo == Venta.MetodoPago.TARJETA else Decimal("0.00"),
        )

    def test_tres_cortes_fondo_y_consolidado_sin_duplicar_inventario(self):
        self.venta("100.00", Venta.MetodoPago.EFECTIVO)
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, "Corte 1")
        self.assertEqual(respuesta.context["resumen"]["fondo_cambio"], FONDO_CAMBIO)
        self.assertContains(respuesta, 'const fondoCentavos = Math.round(Number("400.00") * 100)')
        self.client.post(self.url, {"efectivo_contado": "500.00"})
        self.venta("25.00", Venta.MetodoPago.TARJETA)
        self.assertContains(self.client.get(self.url), "Corte 2")
        self.client.post(self.url, {"efectivo_contado": "400.00"})
        self.venta("10.00", Venta.MetodoPago.EFECTIVO)
        self.client.post(self.url, {"efectivo_contado": "410.00"})
        self.client.post(self.url, {"efectivo_contado": "400.00"})
        cortes = list(CorteCaja.objects.filter(sucursal=self.sucursal, fecha=self.fecha))
        self.assertEqual([c.total for c in cortes], [Decimal("100.00"), Decimal("25.00"), Decimal("10.00")])
        self.assertTrue(all(c.fondo_cambio == FONDO_CAMBIO for c in cortes))
        self.assertEqual(VentaDiaria.objects.get(sucursal=self.sucursal, fecha=self.fecha).total, Decimal("135.00"))
        self.assertEqual(MovimientoInventario.objects.count(), 0)
        self.assertEqual(Venta.objects.filter(corte_caja__isnull=False).count(), 3)

    def test_ventas_posteriores_al_cierre_y_aislamiento(self):
        self.venta("100.00", Venta.MetodoPago.EFECTIVO)
        self.client.post(self.url, {"efectivo_contado": "500.00"})
        CierreDiario.objects.create(
            sucursal=self.sucursal, fecha=self.fecha, responsable=self.usuario,
            estado=CierreDiario.Estado.COMPLETADO,
        )
        self.venta("25.00", Venta.MetodoPago.TARJETA)
        self.venta("80.00", Venta.MetodoPago.EFECTIVO, sucursal=self.otra)
        respuesta = self.client.get(reverse("ventas:cierre_diario_flow"))
        self.assertContains(respuesta, "pendiente(s) de conciliación")
        self.assertEqual(respuesta.context["ventas_pendientes_corte"], 1)
        self.client.post(self.url, {"efectivo_contado": "400.00"})
        self.assertEqual(CorteCaja.objects.filter(sucursal=self.sucursal).count(), 2)
        self.assertEqual(Venta.objects.get(sucursal=self.otra).corte_caja_id, None)

    def test_usuario_sin_sucursal_no_puede_cortar(self):
        otro = get_user_model().objects.create_user(username="sin_acceso")
        self.client.force_login(otro)
        self.venta("10.00", Venta.MetodoPago.EFECTIVO)
        respuesta = self.client.post(self.url, {"efectivo_contado": "410.00"})
        self.assertNotEqual(respuesta.status_code, 200)
        self.assertEqual(CorteCaja.objects.count(), 0)


class CierreAutomaticoIntegracionTests(TestCase):
    def test_ayer_se_corta_una_vez_y_queda_pendiente_de_verificacion(self):
        User = get_user_model()
        sistema = User.objects.create_user(username="sistema_cierres")
        empresa = Empresa.objects.create(nombre="Empresa prueba", propietario=sistema)
        sucursal = Sucursal.objects.create(nombre="Centro", empresa=empresa)
        ayer = timezone.localdate() - timedelta(days=1)
        Venta.objects.create(
            sucursal=sucursal, usuario=sistema, fecha_hora=timezone.now() - timedelta(days=1),
            metodo_pago=Venta.MetodoPago.EFECTIVO, total=Decimal("100.00"),
            efectivo=Decimal("100.00"),
        )
        with override_settings(CAJA_CORTES_DESDE=ayer):
            call_command("cerrar_cajas", stdout=StringIO())
            call_command("cerrar_cajas", stdout=StringIO())
        corte = CorteCaja.objects.get(sucursal=sucursal)
        self.assertEqual(corte.tipo, CorteCaja.Tipo.AUTOMATICO)
        self.assertFalse(corte.verificado)
        self.assertIsNone(corte.efectivo_contado)
        self.assertEqual(CorteCaja.objects.count(), 1)
        self.assertEqual(VentaDiaria.objects.get(sucursal=sucursal, fecha=ayer).total, Decimal("100.00"))


class VerificacionAutomaticaTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(username="admin_empresa")
        self.vendedor = User.objects.create_user(username="vendedor")
        self.empresa = Empresa.objects.create(nombre="Empresa de prueba", propietario=self.admin)
        self.sucursal = Sucursal.objects.create(nombre="Centro", empresa=self.empresa)
        self.sucursal.usuarios.add(self.vendedor)
        ayer = timezone.localdate() - timedelta(days=1)
        Venta.objects.create(
            sucursal=self.sucursal, usuario=self.admin,
            fecha_hora=timezone.now() - timedelta(days=1),
            metodo_pago=Venta.MetodoPago.EFECTIVO,
            total=Decimal("100.00"), efectivo=Decimal("100.00"),
        )
        self.corte = generar_corte_caja(
            sucursal=self.sucursal, usuario=self.admin, fecha=ayer,
            fecha_transicion=ayer, tipo=CorteCaja.Tipo.AUTOMATICO,
        )
        self.url = reverse("ventas:verificar_corte_automatico", args=[self.corte.pk])

    def test_admin_verifica_una_vez_sin_alterar_ventas(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(self.url), "Efectivo esperado: $500")
        self.client.post(self.url, {"efectivo_contado": "490.00", "observacion": "Faltan diez"})
        self.corte.refresh_from_db()
        self.assertTrue(self.corte.verificado)
        self.assertEqual(self.corte.diferencia_efectivo, Decimal("-10.00"))
        self.assertEqual(self.corte.verificado_por, self.admin)
        self.assertIsNotNone(self.corte.verificado_en)
        self.assertEqual(self.corte.observacion_verificacion, "Faltan diez")
        self.client.post(self.url, {"efectivo_contado": "500.00"})
        self.corte.refresh_from_db()
        self.assertEqual(self.corte.efectivo_contado, Decimal("490.00"))
        self.assertEqual(self.corte.total, Decimal("100.00"))
        self.assertEqual(VentaDiaria.objects.get(sucursal=self.sucursal, fecha=self.corte.fecha).total, Decimal("100.00"))
        self.assertEqual(MovimientoInventario.objects.count(), 0)

    def test_vendedor_no_puede_verificar(self):
        self.client.force_login(self.vendedor)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"efectivo_contado": "500.00"}).status_code, 403)
        self.corte.refresh_from_db()
        self.assertFalse(self.corte.verificado)

    def test_administrador_de_otra_empresa_no_puede_verificar(self):
        otro_admin = get_user_model().objects.create_user(username="admin_ajeno")
        Empresa.objects.create(nombre="Otra empresa", propietario=otro_admin)
        self.client.force_login(otro_admin)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"efectivo_contado": "500.00"}).status_code, 403)
        self.corte.refresh_from_db()
        self.assertFalse(self.corte.verificado)

    def test_anonimo_no_puede_verificar(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertEqual(self.client.post(self.url, {"efectivo_contado": "500.00"}).status_code, 302)
        self.corte.refresh_from_db()
        self.assertFalse(self.corte.verificado)
