from datetime import datetime, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from apps.inventario.models import (
    InventarioInicialAutorizado, InventarioInicialDetalle, MovimientoInventario,
    Producto, Receta, RecetaDetalle, VarianteProducto,
)
from apps.inventario.services_cobertura import cobertura_semanal_insumo
from apps.sucursales.models import Sucursal
from apps.ventas.models import Venta, VentaDetalle


class CoberturaSemanalTests(TestCase):
    def setUp(self):
        self.instante = timezone.make_aware(datetime(2026, 12, 17, 12))
        self.sucursal = Sucursal.objects.create(nombre="Centro")
        self.otra = Sucursal.objects.create(nombre="Norte")
        self.usuario = User.objects.create_user(username="encargado")
        base = Producto.objects.create(nombre="Base de helado", tipo="insumo", controlar_inventario=True)
        self.base = VarianteProducto.objects.create(producto=base, nombre="Vainilla", unidad_medida="l")
        preparado = Producto.objects.create(nombre="Helado preparado", controlar_inventario=True)
        self.helado = VarianteProducto.objects.create(producto=preparado, nombre="Vaso")
        receta = Receta.objects.create(variante_vendida=self.helado, momento_consumo=Receta.MomentoConsumo.PREPARACION)
        RecetaDetalle.objects.create(receta=receta, insumo=self.base, cantidad=2)

    def crear_corte(self, cantidad=30):
        corte = InventarioInicialAutorizado.objects.create(
            sucursal=self.sucursal, usuario=self.usuario,
            estado=InventarioInicialAutorizado.Estado.AUTORIZADO,
            fecha_corte=timezone.make_aware(datetime(2026, 11, 16)),
        )
        InventarioInicialDetalle.objects.create(inventario=corte, variante=self.base, cantidad=cantidad)

    def crear_semana(self, indice):
        fecha = timezone.make_aware(datetime(2026, 11, 16) + timedelta(weeks=indice, days=1))
        venta = Venta.objects.create(
            sucursal=self.sucursal, usuario=self.usuario, fecha_hora=fecha,
            estado=Venta.EstadoVenta.CONFIRMADA, metodo_pago=Venta.MetodoPago.TARJETA,
        )
        VentaDetalle.objects.create(venta=venta, variante=self.helado, cantidad=1, precio_unitario=20)
        MovimientoInventario.objects.create(
            sucursal=self.sucursal, variante=self.base,
            tipo=MovimientoInventario.TipoMovimiento.PRODUCCION_SALIDA,
            cantidad=2, fecha_hora=fecha,
        )

    def test_preparacion_se_cuenta_una_vez_y_calcula_cobertura_por_sucursal(self):
        self.crear_corte()
        for indice in range(4):
            self.crear_semana(indice)
        datos = cobertura_semanal_insumo(self.sucursal, self.base, instante=self.instante)
        self.assertEqual([s["consumo"] for s in datos["semanas"]], [Decimal("2")] * 4)
        self.assertEqual(datos["promedio_diario"], Decimal("8") / 28)
        self.assertEqual(datos["existencia_disponible"], Decimal("22"))
        self.assertEqual(datos["dias_cobertura"], Decimal("77"))
        self.assertIsNone(datos["motivo_revision"])
        otra = cobertura_semanal_insumo(self.otra, self.base, instante=self.instante)
        self.assertIsNone(otra["dias_cobertura"])
        self.assertIn("corte autorizado", otra["motivo_revision"])

    def test_semana_sin_datos_deja_pendiente(self):
        self.crear_corte()
        for indice in range(3):
            self.crear_semana(indice)
        datos = cobertura_semanal_insumo(self.sucursal, self.base, instante=self.instante)
        self.assertIsNone(datos["dias_cobertura"])
        self.assertIn("semana completa", datos["motivo_revision"])

    def test_saldo_negativo_deja_pendiente(self):
        self.crear_corte(cantidad=1)
        for indice in range(4):
            self.crear_semana(indice)
        datos = cobertura_semanal_insumo(self.sucursal, self.base, instante=self.instante)
        self.assertIsNone(datos["dias_cobertura"])
        self.assertIn("saldo no es confiable", datos["motivo_revision"])
