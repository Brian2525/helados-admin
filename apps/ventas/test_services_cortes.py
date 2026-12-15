from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.sucursales.models import Empresa, Sucursal
from apps.ventas.caja_config import CAJA_CORTES_DESDE, FONDO_CAMBIO
from apps.ventas.models import CorteCaja, Venta, VentaDiaria
from apps.ventas.services_cortes import (
    anulaciones_posteriores_corte, fecha_transicion_cortes, generar_corte_caja,
    ventas_pendientes_corte,
)


class CortesCajaServiceTests(TestCase):
    def test_fecha_transicion_sin_setting_usa_configuracion_de_caja(self):
        with patch("apps.ventas.services_cortes.settings", SimpleNamespace()):
            self.assertEqual(fecha_transicion_cortes(), CAJA_CORTES_DESDE)

    def setUp(self):
        self.usuario = get_user_model().objects.create_user(username="cajero_prueba")
        self.empresa = Empresa.objects.create(nombre="Empresa prueba", propietario=self.usuario)
        self.sucursal = Sucursal.objects.create(nombre="Sucursal prueba", empresa=self.empresa)
        self.fecha = timezone.localdate()

    def venta(self, total, metodo, sucursal=None, fecha=None):
        monto = Decimal(total)
        return Venta.objects.create(
            sucursal=sucursal or self.sucursal, usuario=self.usuario,
            fecha_hora=timezone.now() if fecha is None else fecha,
            metodo_pago=metodo, total=monto,
            efectivo=monto if metodo == Venta.MetodoPago.EFECTIVO else Decimal("0.00"),
            tarjeta=monto if metodo == Venta.MetodoPago.TARJETA else Decimal("0.00"),
        )

    def cortar(self):
        return generar_corte_caja(
            sucursal=self.sucursal, usuario=self.usuario, fecha=self.fecha,
            fecha_transicion=self.fecha, efectivo_contado=FONDO_CAMBIO,
        )

    def test_dos_cortes_y_consolidado_sin_tercer_corte_vacio(self):
        primera = self.venta("100.00", Venta.MetodoPago.EFECTIVO)
        corte1 = self.cortar()
        segunda = self.venta("25.00", Venta.MetodoPago.TARJETA)
        corte2 = self.cortar()
        self.assertEqual(corte1.efectivo, Decimal("100.00"))
        self.assertEqual(corte2.tarjeta, Decimal("25.00"))
        self.assertEqual(corte1.fondo_cambio, FONDO_CAMBIO)
        self.assertEqual(corte2.fondo_cambio, FONDO_CAMBIO)
        self.assertEqual(VentaDiaria.objects.get(sucursal=self.sucursal, fecha=self.fecha).total, Decimal("125.00"))
        self.assertEqual(self.cortar(), None)
        self.assertEqual(CorteCaja.objects.count(), 2)
        self.assertEqual(primera.corte_caja_id or Venta.objects.get(pk=primera.pk).corte_caja_id, corte1.pk)
        self.assertEqual(Venta.objects.get(pk=segunda.pk).corte_caja_id, corte2.pk)

    def test_historicos_no_son_pendientes_y_sucursales_aisladas(self):
        ayer = timezone.now() - timedelta(days=1)
        self.venta("50.00", Venta.MetodoPago.EFECTIVO, fecha=ayer)
        otra = Sucursal.objects.create(nombre="Otra", empresa=self.empresa)
        self.venta("70.00", Venta.MetodoPago.EFECTIVO, sucursal=otra)
        self.assertFalse(ventas_pendientes_corte(
            sucursal=self.sucursal, fecha=self.fecha, fecha_transicion=self.fecha,
        ).exists())
        with self.assertRaises(ValidationError):
            ventas_pendientes_corte(
                sucursal=self.sucursal, fecha=self.fecha - timedelta(days=1),
                fecha_transicion=self.fecha,
            )

    def test_fondo_registrado_en_corte_historico_se_conserva(self):
        self.venta("100.00", Venta.MetodoPago.EFECTIVO)
        corte = self.cortar()
        CorteCaja.objects.filter(pk=corte.pk).update(fondo_cambio=Decimal("200.00"))
        corte.refresh_from_db()
        self.assertEqual(corte.fondo_cambio, Decimal("200.00"))
        self.assertEqual(corte.efectivo_esperado, Decimal("300.00"))

    def test_anulacion_posterior_no_reescribe_importe(self):
        venta = self.venta("100.00", Venta.MetodoPago.EFECTIVO)
        corte = self.cortar()
        venta.estado = Venta.EstadoVenta.ANULADA
        venta.anulada_at = corte.creado_en + timedelta(seconds=1)
        venta.save(update_fields=["estado", "anulada_at"])
        self.assertEqual(list(anulaciones_posteriores_corte(corte=corte)), [venta])
        corte.refresh_from_db()
        self.assertEqual(corte.efectivo, Decimal("100.00"))

    def test_corte_automatico_ayer_queda_sin_verificar(self):
        ayer = self.fecha - timedelta(days=1)
        instante = timezone.now() - timedelta(days=1)
        self.venta("15.00", Venta.MetodoPago.TARJETA, fecha=instante)
        corte = generar_corte_caja(
            sucursal=self.sucursal, usuario=self.usuario, fecha=ayer,
            fecha_transicion=ayer, tipo=CorteCaja.Tipo.AUTOMATICO,
        )
        self.assertFalse(corte.verificado)
        self.assertIsNone(corte.efectivo_contado)
        self.assertEqual(corte.tarjeta, Decimal("15.00"))

    def test_no_sobrescribe_consolidado_historico(self):
        diario = VentaDiaria.objects.create(
            sucursal=self.sucursal, usuario=self.usuario, fecha=self.fecha,
            efectivo=Decimal("90.00"),
        )
        self.venta("10.00", Venta.MetodoPago.EFECTIVO)
        with self.assertRaises(ValidationError):
            self.cortar()
        diario.refresh_from_db()
        self.assertEqual(diario.efectivo, Decimal("90.00"))
        self.assertEqual(CorteCaja.objects.count(), 0)
