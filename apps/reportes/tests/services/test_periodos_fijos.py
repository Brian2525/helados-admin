from datetime import date, datetime
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.inventario.models import CostoReferenciaHistorico, MovimientoInventario, Producto, VarianteProducto
from apps.reportes.models import ReporteMensual
from apps.reportes.services.mensual import generar_reporte_mensual
from apps.reportes.services.periodos import obtener_rango_fijo, obtener_rango_fijo_anterior
from apps.sucursales.models import Sucursal
from apps.ventas.models import VentaDiaria


class PeriodosFijosTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(username="periodos")
        self.sucursal = Sucursal.objects.create(nombre="Centro", propietario=self.usuario)

    def test_rangos_y_periodos_anteriores(self):
        casos = [
            ("bimestral", 3, date(2026, 3, 1), date(2026, 4, 30), date(2026, 1, 1)),
            ("trimestral", 4, date(2026, 4, 1), date(2026, 6, 30), date(2026, 1, 1)),
            ("anual", 1, date(2026, 1, 1), date(2026, 12, 31), date(2025, 1, 1)),
        ]
        for tipo, mes, inicio, fin, anterior in casos:
            with self.subTest(tipo=tipo):
                rango = obtener_rango_fijo(2026, mes, tipo)
                self.assertEqual((rango.inicio, rango.fin), (inicio, fin))
                self.assertEqual(obtener_rango_fijo_anterior(2026, mes, tipo).inicio, anterior)
        with self.assertRaises(ValidationError):
            obtener_rango_fijo(2026, 2, "bimestral")

    def test_mensual_y_bimestral_coexisten_y_costo_cambia_por_mes(self):
        producto = Producto.objects.create(nombre="Cajas", tipo=Producto.TipoProducto.INSUMO,
                                           controlar_inventario=True)
        variante = VarianteProducto.objects.create(producto=producto, nombre="Caja")
        for mes, costo in ((1, "600.00"), (2, "700.00")):
            CostoReferenciaHistorico.objects.create(
                variante=variante, vigente_desde=date(2026, mes, 1),
                costo_unitario=Decimal(costo),
            )
            MovimientoInventario.objects.create(
                sucursal=self.sucursal, variante=variante,
                fecha_hora=timezone.make_aware(datetime(2026, mes, 10, 12)),
                tipo=MovimientoInventario.TipoMovimiento.PRODUCCION_SALIDA,
                cantidad=Decimal("1"),
            )
            VentaDiaria.objects.create(
                sucursal=self.sucursal, usuario=self.usuario, fecha=date(2026, mes, 10),
                efectivo=Decimal("1000.00"),
            )
        mensual = generar_reporte_mensual(
            usuario=self.usuario, anio=2026, mes=1, sucursal_id=self.sucursal.pk,
        )
        bimestral = generar_reporte_mensual(
            usuario=self.usuario, anio=2026, mes=1, tipo_periodo="bimestral",
            sucursal_id=self.sucursal.pk,
        )
        self.assertEqual(ReporteMensual.objects.count(), 2)
        self.assertEqual(mensual.datos["inventario"]["costo_consumo_estimado"], "600.00")
        self.assertEqual(bimestral.datos["inventario"]["costo_consumo_estimado"], "1300.00")
        self.assertEqual(bimestral.datos["ventas"]["actual"]["total"], "2000.00")
        self.assertEqual(bimestral.datos["periodo"]["tipo"], "bimestral")
        self.assertEqual(bimestral.datos["periodo"]["fin"], "2026-02-28")
        self.assertEqual(bimestral.etiqueta_periodo, "Bimestre 1 de 2026")

    def test_reporte_anual_en_curso_se_marca_parcial(self):
        with patch("apps.reportes.services.mensual.timezone.localdate", return_value=date(2026, 6, 15)):
            reporte = generar_reporte_mensual(
                usuario=self.usuario, anio=2026, mes=1, tipo_periodo="anual",
                sucursal_id=self.sucursal.pk,
            )
        self.assertEqual(reporte.datos["periodo"]["fin"], "2026-12-31")
        self.assertIn("periodo_en_curso", reporte.datos["rentabilidad"]["evidencias"])
