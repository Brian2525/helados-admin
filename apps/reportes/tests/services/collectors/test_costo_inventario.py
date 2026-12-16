from datetime import datetime
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.inventario.models import CostoReferenciaHistorico, MovimientoInventario, Producto, Receta, RecetaDetalle, VarianteProducto
from apps.inventario.services import registrar_preparacion
from apps.reportes.services.mensual import generar_reporte_mensual
from apps.sucursales.models import Sucursal
from apps.ventas.models import Venta, VentaDetalle


class CostoConsumoMensualTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(username="dueno_costo")
        self.sucursal = Sucursal.objects.create(nombre="Centro", propietario=self.usuario)
        self.instante = timezone.make_aware(datetime(2026, 8, 10, 12))

    def variante(self, nombre, *, costo=None, tipo=Producto.TipoProducto.INSUMO):
        producto = Producto.objects.create(nombre=nombre, tipo=tipo, controlar_inventario=True)
        return VarianteProducto.objects.create(
            producto=producto, nombre="Caja", unidad_medida=VarianteProducto.UnidadMedida.UNIDAD,
            costo_unitario_referencia=costo,
        )

    def venta(self, variante, cantidad):
        venta = Venta.objects.create(
            sucursal=self.sucursal, usuario=self.usuario, fecha_hora=self.instante,
            metodo_pago=Venta.MetodoPago.EFECTIVO,
        )
        VentaDetalle.objects.create(
            venta=venta, variante=variante, producto_nombre=variante.producto.nombre,
            variante_nombre=variante.nombre, cantidad=cantidad, precio_unitario=Decimal("1000.00"),
        )

    def reporte(self, anio=2026, mes=8):
        return generar_reporte_mensual(
            usuario=self.usuario, anio=anio, mes=mes, sucursal_id=self.sucursal.pk,
        )

    def test_cinco_cajas_compradas_tres_consumidas_y_snapshot_estable(self):
        variante = self.variante("Materia prima", costo=Decimal("600.00"))
        MovimientoInventario.objects.create(
            sucursal=self.sucursal, variante=variante, fecha_hora=self.instante,
            tipo=MovimientoInventario.TipoMovimiento.COMPRA, cantidad=Decimal("5"),
        )
        self.venta(variante, Decimal("3"))
        otra_sucursal = Sucursal.objects.create(nombre="Norte", propietario=self.usuario)
        venta_otra = Venta.objects.create(
            sucursal=otra_sucursal, usuario=self.usuario, fecha_hora=self.instante,
            metodo_pago=Venta.MetodoPago.EFECTIVO,
        )
        VentaDetalle.objects.create(
            venta=venta_otra, variante=variante, producto_nombre=variante.producto.nombre,
            variante_nombre=variante.nombre, cantidad=Decimal("2"),
            precio_unitario=Decimal("1000.00"),
        )
        reporte = self.reporte()
        inventario = reporte.datos["inventario"]
        self.assertEqual(inventario["costo_consumo_estimado"], "1800.00")
        self.assertFalse(inventario["parcial"])
        self.assertTrue(inventario["estimado"])
        self.assertEqual(inventario["detalle"][0]["fuente_costo"], "referencia")
        self.assertEqual(inventario["detalle"][0]["cantidad_consumida"], "3.0000")

        variante.costo_unitario_referencia = Decimal("700.00")
        variante.save(update_fields=["costo_unitario_referencia"])
        reporte.refresh_from_db()
        self.assertEqual(reporte.datos["inventario"]["costo_consumo_estimado"], "1800.00")

    def test_preparacion_valora_insumos_sin_duplicar_producto_terminado(self):
        insumo = self.variante("Insumo", costo=Decimal("600.00"))
        terminado = self.variante(
            "Preparado", costo=Decimal("900.00"), tipo=Producto.TipoProducto.TERMINADO,
        )
        receta = Receta.objects.create(
            variante_vendida=terminado, momento_consumo=Receta.MomentoConsumo.PREPARACION,
        )
        RecetaDetalle.objects.create(receta=receta, insumo=insumo, cantidad=Decimal("1"))
        with patch("apps.inventario.services.timezone.now", return_value=self.instante):
            registrar_preparacion(
                sucursal=self.sucursal, variante=terminado, cantidad=3, usuario=self.usuario,
            )
        self.venta(terminado, Decimal("3"))
        inventario = self.reporte().datos["inventario"]
        self.assertEqual(inventario["costo_consumo_estimado"], "1800.00")
        self.assertEqual([fila["variante_id"] for fila in inventario["detalle"]], [insumo.pk])
        self.assertEqual(inventario["detalle"][0]["fuentes_consumo"], ["preparacion"])

    def test_sin_costo_marca_resultado_parcial(self):
        variante = self.variante("Sin costo")
        self.venta(variante, Decimal("2"))
        reporte = self.reporte()
        inventario = reporte.datos["inventario"]
        self.assertEqual(inventario["costo_consumo_estimado"], "0.00")
        self.assertTrue(inventario["parcial"])
        self.assertTrue(inventario["detalle"][0]["sin_costo"])
        self.assertIsNone(inventario["detalle"][0]["importe"])
        self.assertIn(
            "costo_consumo_inventario_parcial",
            [aviso["codigo"] for aviso in reporte.datos["advertencias"]],
        )

    def test_costo_por_litro_conserva_precision_de_conversion(self):
        variante = self.variante("Mezcla", costo=Decimal("33.33333333"))
        variante.unidad_medida = VarianteProducto.UnidadMedida.LITRO
        variante.save(update_fields=["unidad_medida"])
        MovimientoInventario.objects.create(
            sucursal=self.sucursal, variante=variante, fecha_hora=self.instante,
            tipo=MovimientoInventario.TipoMovimiento.PRODUCCION_SALIDA,
            cantidad=Decimal("18"),
        )
        inventario = self.reporte().datos["inventario"]
        self.assertEqual(inventario["costo_consumo_estimado"], "600.00")
        self.assertEqual(inventario["detalle"][0]["costo_unitario"], "33.33333333")
        self.assertEqual(inventario["detalle"][0]["unidad"], "l")

    def test_receta_y_reporte_usan_costo_vigente_de_cada_mes(self):
        helado = self.variante("Helado", costo=Decimal("120.00"))
        helado.unidad_medida = VarianteProducto.UnidadMedida.LITRO
        helado.save(update_fields=["unidad_medida"])
        barquillo = self.variante("Barquillo", costo=Decimal("3.00"))
        cono = self.variante("Cono sencillo", tipo=Producto.TipoProducto.TERMINADO)
        receta = Receta.objects.create(variante_vendida=cono)
        RecetaDetalle.objects.create(receta=receta, insumo=helado, cantidad=Decimal("0.125"))
        RecetaDetalle.objects.create(receta=receta, insumo=barquillo, cantidad=Decimal("1"))
        CostoReferenciaHistorico.objects.create(
            variante=helado, vigente_desde=timezone.datetime(2000, 1, 1).date(),
            costo_unitario=Decimal("80.00"),
        )
        CostoReferenciaHistorico.objects.create(
            variante=helado, vigente_desde=timezone.datetime(2027, 1, 1).date(),
            costo_unitario=Decimal("120.00"),
        )

        self.instante = timezone.make_aware(datetime(2026, 12, 20, 12))
        self.venta(cono, Decimal("1"))
        self.instante = timezone.make_aware(datetime(2027, 1, 10, 12))
        self.venta(cono, Decimal("1"))
        diciembre = self.reporte(2026, 12).datos["inventario"]
        enero = self.reporte(2027, 1).datos["inventario"]
        self.assertEqual(diciembre["costo_consumo_estimado"], "13.00")
        self.assertEqual(enero["costo_consumo_estimado"], "18.00")
        self.assertEqual(diciembre["productos_receta"][0]["costo_unitario_estimado"], "13.00")
        self.assertEqual(enero["productos_receta"][0]["costo_unitario_estimado"], "18.00")
        self.assertEqual(diciembre["detalle"][0]["costo_vigente_desde"], "2000-01-01")
        self.assertEqual(enero["detalle"][0]["costo_vigente_desde"], "2027-01-01")
