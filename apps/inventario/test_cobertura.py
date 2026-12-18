from datetime import datetime, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.inventario.models import (
    InventarioInicialAutorizado, InventarioInicialDetalle, MovimientoInventario,
    GrupoModificador, Modificador, Producto, Receta, RecetaDetalle, VarianteProducto,
)
from apps.inventario.services import consumo_teorico_periodo, existencias_actuales_por_variante
from apps.inventario.services_cobertura import cobertura_semanal_insumo
from apps.sucursales.models import Sucursal
from apps.ventas.models import Venta, VentaDetalle, VentaDetalleModificador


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

    def test_resultado_coincide_con_calculo_actual_para_recetas_modificadores_y_movimientos(self):
        self.crear_corte(cantidad=100)
        producto = Producto.objects.create(nombre="Helado servido", controlar_inventario=False)
        servido = VarianteProducto.objects.create(producto=producto, nombre="Cono")
        receta = Receta.objects.create(variante_vendida=servido, momento_consumo=Receta.MomentoConsumo.VENTA)
        RecetaDetalle.objects.create(receta=receta, insumo=self.base, cantidad=Decimal("1.5"))
        grupo = GrupoModificador.objects.create(nombre="Extra")
        extra = Modificador.objects.create(grupo=grupo, nombre="Extra base", insumo=self.base)
        ajeno = VarianteProducto.objects.create(
            producto=Producto.objects.create(nombre="Otro insumo", controlar_inventario=True), nombre="Otro",
        )

        for indice in range(4):
            self.crear_semana(indice)
            fecha = timezone.make_aware(datetime(2026, 11, 16) + timedelta(weeks=indice, days=1, hours=1))
            venta = Venta.objects.create(
                sucursal=self.sucursal, usuario=self.usuario, fecha_hora=fecha,
                estado=Venta.EstadoVenta.CONFIRMADA, metodo_pago=Venta.MetodoPago.TARJETA,
            )
            detalle = VentaDetalle.objects.create(venta=venta, variante=servido, cantidad=2, precio_unitario=20)
            VentaDetalleModificador.objects.create(
                venta_detalle=detalle, modificador=extra, nombre="Extra base",
                insumo=self.base, cantidad_consumida=Decimal("0.5"),
            )
            VentaDetalle.objects.create(venta=venta, variante=self.base, cantidad=1, precio_unitario=20)
            VentaDetalle.objects.create(venta=venta, variante=ajeno, cantidad=30, precio_unitario=20)

        MovimientoInventario.objects.create(
            sucursal=self.sucursal, variante=self.base,
            tipo=MovimientoInventario.TipoMovimiento.COMPRA, cantidad=10,
            fecha_hora=self.instante - timedelta(days=1),
        )
        MovimientoInventario.objects.create(
            sucursal=self.sucursal, variante=self.base,
            tipo=MovimientoInventario.TipoMovimiento.VENTA, cantidad=999,
            fecha_hora=self.instante - timedelta(days=1),
        )

        for indice in range(12):
            producto_ajeno = Producto.objects.create(
                nombre=f"Producto ajeno {indice}", controlar_inventario=True,
            )
            VarianteProducto.objects.create(producto=producto_ajeno, nombre="Variante")

        with CaptureQueriesContext(connection) as consultas:
            datos = cobertura_semanal_insumo(self.sucursal, self.base, instante=self.instante)
        self.assertLessEqual(len(consultas), 10)
        for semana in datos["semanas"]:
            ventas = next(
                (item["cantidad"] for item in consumo_teorico_periodo(
                    self.sucursal, semana["inicio"], semana["fin"],
                ) if item["variante"].pk == self.base.pk),
                Decimal("0"),
            )
            self.assertEqual(semana["consumo"], ventas + Decimal("2"))
        esperado = existencias_actuales_por_variante(self.sucursal, instante=self.instante)[self.base.pk]
        self.assertEqual(datos["existencia_disponible"], esperado["cantidad_teorica"])
        self.assertEqual(datos["existencia_disponible"], Decimal("84"))
