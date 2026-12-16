from datetime import date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.reportes.services.collectors.ventas import obtener_metricas_ventas
from apps.sucursales.models import Sucursal
from apps.ventas.models import CierreDiario, CorteCaja, Venta, VentaDiaria


class VentasMensualesConciliacionTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(username="ventas_reporte")
        self.sucursal = Sucursal.objects.create(nombre="Centro", propietario=self.usuario)
        self.otra = Sucursal.objects.create(nombre="Norte", propietario=self.usuario)

    def venta(self, monto, metodo, *, dia=10, hora=10, estado=Venta.EstadoVenta.CONFIRMADA,
              sucursal=None, corte=None):
        monto = Decimal(monto)
        return Venta.objects.create(
            sucursal=sucursal or self.sucursal, usuario=self.usuario,
            fecha_hora=timezone.make_aware(datetime(2026, 8, dia, hora)),
            metodo_pago=metodo, estado=estado, total=monto,
            efectivo=monto if metodo == Venta.MetodoPago.EFECTIVO else Decimal("0"),
            tarjeta=monto if metodo == Venta.MetodoPago.TARJETA else Decimal("0"),
            corte_caja=corte,
        )

    def resumen(self):
        return obtener_metricas_ventas(
            sucursales_qs=Sucursal.objects.filter(pk=self.sucursal.pk),
            inicio=date(2026, 8, 1), fin=date(2026, 8, 31),
            inicio_anterior=date(2026, 7, 1), fin_anterior=date(2026, 7, 31),
        )

    @override_settings(CAJA_CORTES_DESDE=date(2026, 8, 1))
    def test_tickets_incluyen_otro_excluyen_anulados_y_detectan_diferencia_corte(self):
        corte = CorteCaja.objects.create(
            sucursal=self.sucursal, responsable=self.usuario, fecha=date(2026, 8, 10),
            efectivo=Decimal("130"), tarjeta=Decimal("50"), otro=Decimal("20"),
        )
        self.venta("100", Venta.MetodoPago.EFECTIVO, corte=corte)
        self.venta("50", Venta.MetodoPago.TARJETA, corte=corte)
        self.venta("20", Venta.MetodoPago.OTRO, corte=corte)
        self.venta("30", Venta.MetodoPago.EFECTIVO, estado=Venta.EstadoVenta.ANULADA, corte=corte)
        CierreDiario.objects.create(
            sucursal=self.sucursal, responsable=self.usuario, fecha=date(2026, 8, 10),
            estado=CierreDiario.Estado.COMPLETADO,
            completado_en=timezone.make_aware(datetime(2026, 8, 10, 20)),
        )
        self.venta("999", Venta.MetodoPago.EFECTIVO, sucursal=self.otra)
        datos = self.resumen()
        self.assertEqual(datos["actual"]["total"], Decimal("170"))
        self.assertEqual(datos["actual"]["otro"], Decimal("20"))
        self.assertEqual(datos["fuentes"]["tickets"], 1)
        self.assertEqual(datos["incidencias"][0]["codigo"], "diferencia_tickets_cierre")
        self.assertEqual(datos["incidencias"][0]["cierre"], Decimal("200"))

    @override_settings(CAJA_CORTES_DESDE=date(2026, 9, 1))
    def test_consolidado_historico_incluye_otro_y_indica_fuente_parcial(self):
        VentaDiaria.objects.create(
            sucursal=self.sucursal, usuario=self.usuario, fecha=date(2026, 8, 10),
            efectivo=Decimal("100"), tarjeta=Decimal("50"), otro=Decimal("20"),
        )
        datos = self.resumen()
        self.assertEqual(datos["actual"]["total"], Decimal("170"))
        self.assertEqual(datos["fuentes"]["consolidado_historico"], 1)
        self.assertTrue(datos["actual"]["parcial"])

    @override_settings(CAJA_CORTES_DESDE=date(2026, 9, 1))
    def test_tickets_historicos_son_fuente_neta_y_comparan_con_consolidado(self):
        VentaDiaria.objects.create(
            sucursal=self.sucursal, usuario=self.usuario, fecha=date(2026, 8, 10),
            efectivo=Decimal("130"), otro=Decimal("20"),
        )
        self.venta("100", Venta.MetodoPago.EFECTIVO)
        self.venta("20", Venta.MetodoPago.OTRO)
        self.venta("30", Venta.MetodoPago.EFECTIVO, estado=Venta.EstadoVenta.ANULADA)
        datos = self.resumen()
        self.assertEqual(datos["actual"]["total"], Decimal("120"))
        self.assertEqual(datos["fuentes"]["tickets"], 1)
        self.assertIn("diferencia_tickets_cierre", [item["codigo"] for item in datos["incidencias"]])

    @override_settings(CAJA_CORTES_DESDE=date(2026, 8, 1))
    def test_sin_cierre_y_venta_posterior_quedan_visibles(self):
        self.venta("10", Venta.MetodoPago.EFECTIVO, dia=11)
        CierreDiario.objects.create(
            sucursal=self.sucursal, responsable=self.usuario, fecha=date(2026, 8, 12),
            estado=CierreDiario.Estado.COMPLETADO,
            completado_en=timezone.make_aware(datetime(2026, 8, 12, 12)),
        )
        self.venta("20", Venta.MetodoPago.OTRO, dia=12, hora=14)
        datos = self.resumen()
        self.assertEqual(datos["actual"]["total"], Decimal("30"))
        self.assertEqual(datos["actual"]["dias_con_ventas"], 2)
        codigos = {item["codigo"] for item in datos["incidencias"]}
        self.assertIn("sin_cierre_diario", codigos)
        self.assertIn("ventas_posteriores_cierre", codigos)
        self.assertIn("tickets_sin_corte", codigos)
