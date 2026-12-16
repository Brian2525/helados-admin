from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib import admin
from django.test import RequestFactory, TestCase

from apps.inventario.models import (
    CostoReferenciaHistorico, Producto, Receta, RecetaDetalle, VarianteProducto,
)
from apps.inventario.services_costos import costos_recetas_estimados, costos_referencia_para_mes


class CostosReferenciaTests(TestCase):
    def setUp(self):
        helado = Producto.objects.create(nombre="Helado", tipo=Producto.TipoProducto.INSUMO)
        barquillo = Producto.objects.create(nombre="Barquillo", tipo=Producto.TipoProducto.INSUMO)
        cono = Producto.objects.create(nombre="Cono sencillo", tipo=Producto.TipoProducto.TERMINADO)
        self.helado = VarianteProducto.objects.create(
            producto=helado, nombre="Litro", unidad_medida=VarianteProducto.UnidadMedida.LITRO,
            costo_unitario_referencia=Decimal("80.00"),
        )
        self.barquillo = VarianteProducto.objects.create(
            producto=barquillo, nombre="Pieza", costo_unitario_referencia=Decimal("3.00"),
        )
        self.cono = VarianteProducto.objects.create(producto=cono, nombre="Sencillo")
        receta = Receta.objects.create(variante_vendida=self.cono)
        RecetaDetalle.objects.create(receta=receta, insumo=self.helado, cantidad=Decimal("0.125"))
        RecetaDetalle.objects.create(receta=receta, insumo=self.barquillo, cantidad=Decimal("1"))

    def test_costo_estimado_del_cono_visible_en_admin(self):
        dato = costos_recetas_estimados([self.cono], date(2026, 12, 1))[self.cono.pk]
        self.assertEqual(dato["costo_unitario_estimado"], "13.00")
        self.assertFalse(dato["parcial"])
        administrador = admin.site._registry[VarianteProducto]
        with patch("apps.inventario.admin.timezone.localdate", return_value=date(2026, 12, 10)):
            self.assertEqual(administrador.costo_estimado_receta(self.cono), "$13.00")
            self.assertIn("Helado - Litro", str(administrador.desglose_costo_receta(self.cono)))

    def test_edicion_aplica_desde_mes_actual_y_conserva_costo_anterior(self):
        administrador = admin.site._registry[VarianteProducto]
        self.helado.costo_unitario_referencia = Decimal("120.00")
        with patch("apps.inventario.admin.timezone.localdate", return_value=date(2027, 1, 10)):
            administrador.save_model(RequestFactory().post("/admin/"), self.helado, None, True)

        diciembre = costos_recetas_estimados([self.cono], date(2026, 12, 1))[self.cono.pk]
        enero = costos_recetas_estimados([self.cono], date(2027, 1, 1))[self.cono.pk]
        self.assertEqual(diciembre["costo_unitario_estimado"], "13.00")
        self.assertEqual(enero["costo_unitario_estimado"], "18.00")
        self.assertEqual(CostoReferenciaHistorico.objects.filter(variante=self.helado).count(), 2)

        self.helado.costo_unitario_referencia = Decimal("160.00")
        with patch("apps.inventario.admin.timezone.localdate", return_value=date(2027, 1, 20)):
            administrador.save_model(RequestFactory().post("/admin/"), self.helado, None, True)
        self.assertEqual(
            costos_recetas_estimados([self.cono], date(2027, 1, 1))[self.cono.pk]["costo_unitario_estimado"],
            "23.00",
        )
        self.assertEqual(CostoReferenciaHistorico.objects.filter(variante=self.helado).count(), 2)

        self.helado.costo_unitario_referencia = None
        with patch("apps.inventario.admin.timezone.localdate", return_value=date(2027, 2, 5)):
            administrador.save_model(RequestFactory().post("/admin/"), self.helado, None, True)
        self.assertEqual(
            costos_referencia_para_mes([self.helado], date(2027, 1, 1))[self.helado.pk][0],
            Decimal("160.00"),
        )
        self.assertIsNone(
            costos_referencia_para_mes([self.helado], date(2027, 2, 1))[self.helado.pk][0],
        )

    def test_costo_nuevo_no_se_aplica_a_meses_anteriores(self):
        nuevo = VarianteProducto.objects.create(producto=self.helado.producto, nombre="Nuevo")
        administrador = admin.site._registry[VarianteProducto]
        nuevo.costo_unitario_referencia = Decimal("5.00")
        with patch("apps.inventario.admin.timezone.localdate", return_value=date(2027, 1, 10)):
            administrador.save_model(RequestFactory().post("/admin/"), nuevo, None, True)
        self.assertEqual(costos_referencia_para_mes([nuevo], date(2026, 12, 1))[nuevo.pk], (None, None))
        self.assertEqual(costos_referencia_para_mes([nuevo], date(2027, 1, 1))[nuevo.pk][0], Decimal("5.00"))
