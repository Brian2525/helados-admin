from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from decimal import Decimal

from apps.inventario.models import CategoriaProducto, MovimientoInventario, Producto, VarianteProducto
from apps.sucursales.models import Empresa, Sucursal
from apps.ventas.models import Venta, VentaDetalle


asignar_catalogo = import_module(
    "apps.inventario.migrations.0030_asignar_catalogo_empresa_confirmada"
).asignar_catalogo


class AsignacionCatalogoEmpresaTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        usuario = User.objects.create_user(username="responsable")
        cls.empresa = Empresa.objects.create(nombre="Empresa de prueba", propietario=usuario)
        cls.sucursales = [
            Sucursal.objects.create(
                nombre=f"Operativa {i}", propietario=usuario, empresa=cls.empresa,
                tipo=Sucursal.Tipo.OPERATIVA,
            ) for i in range(6)
        ]
        cls.sucursales.append(Sucursal.objects.create(
            nombre="Administrativa", propietario=usuario, empresa=cls.empresa,
            tipo=Sucursal.Tipo.ADMINISTRATIVA,
        ))
        categorias = [CategoriaProducto.objects.create(nombre=f"Categoría {i}") for i in range(5)]
        for i in range(10):
            producto = Producto.objects.create(nombre=f"Producto {i}", categoria=categorias[i % 5])
            for j in range(3):
                VarianteProducto.objects.create(producto=producto, nombre=f"Variante {j}")
        variante = VarianteProducto.objects.first()
        venta = Venta.objects.create(
            sucursal=cls.sucursales[0], usuario=usuario, metodo_pago=Venta.MetodoPago.EFECTIVO,
            subtotal=Decimal("25.00"), total=Decimal("25.00"), efectivo=Decimal("25.00"),
            monto_recibido=Decimal("25.00"),
        )
        cls.detalle = VentaDetalle.objects.bulk_create([
            VentaDetalle(
                venta=venta, variante=variante, producto_nombre="Histórico",
                variante_nombre="Histórica", cantidad=1, precio_unitario=Decimal("25.00"),
                subtotal=Decimal("25.00"),
            )
        ])[0]
        cls.movimiento = MovimientoInventario.objects.bulk_create([
            MovimientoInventario(
                sucursal=cls.sucursales[0], variante=variante, venta=venta,
                venta_detalle=cls.detalle, tipo=MovimientoInventario.TipoMovimiento.VENTA,
                cantidad=Decimal("1.0000"),
            )
        ])[0]

    def ejecutar(self):
        asignar_catalogo(apps, SimpleNamespace(connection=connection))

    def test_asigna_unica_empresa_y_conserva_ids_y_relaciones(self):
        producto_ids = list(Producto.objects.values_list("pk", flat=True))
        variante_relaciones = list(VarianteProducto.objects.values_list("pk", "producto_id"))
        categoria_relaciones = list(Producto.objects.values_list("pk", "categoria_id"))
        venta_id = self.detalle.venta_id
        detalle_id = self.detalle.pk
        movimiento_id = self.movimiento.pk

        self.ejecutar()

        self.assertEqual(Producto.objects.filter(empresa=self.empresa).count(), 10)
        self.assertEqual(CategoriaProducto.objects.filter(empresa=self.empresa).count(), 5)
        self.assertEqual(list(Producto.objects.values_list("pk", flat=True)), producto_ids)
        self.assertEqual(list(VarianteProducto.objects.values_list("pk", "producto_id")), variante_relaciones)
        self.assertEqual(list(Producto.objects.values_list("pk", "categoria_id")), categoria_relaciones)
        self.detalle.refresh_from_db()
        self.movimiento.refresh_from_db()
        self.assertEqual((self.detalle.pk, self.detalle.venta_id, self.detalle.subtotal),
                         (detalle_id, venta_id, Decimal("25.00")))
        self.assertEqual((self.movimiento.pk, self.movimiento.venta_detalle_id, self.movimiento.cantidad),
                         (movimiento_id, detalle_id, Decimal("1.0000")))
        usuario_b = User.objects.create_user(username="empresa_b")
        empresa_b = Empresa.objects.create(nombre="Empresa B", propietario=usuario_b)
        self.assertFalse(Producto.objects.filter(empresa=empresa_b).exists())
        categoria_b = CategoriaProducto.objects.create(nombre="Categoría 0", empresa=empresa_b)
        Producto.objects.create(nombre="Producto 0", empresa=empresa_b, categoria=categoria_b)
        self.assertEqual(Producto.objects.filter(empresa=empresa_b).count(), 1)

    def test_empresa_adicional_detiene_migracion_sin_asignar(self):
        usuario = User.objects.create_user(username="otro")
        Empresa.objects.create(nombre="Otra empresa", propietario=usuario)
        with self.assertRaisesRegex(RuntimeError, "exactamente una empresa"):
            self.ejecutar()
        self.assertFalse(Producto.objects.filter(empresa__isnull=False).exists())

    def test_cambio_de_conteo_detiene_migracion_sin_asignar(self):
        Producto.objects.create(nombre="Producto imprevisto")
        with self.assertRaisesRegex(RuntimeError, "conteos de catálogo"):
            self.ejecutar()
        self.assertFalse(CategoriaProducto.objects.filter(empresa__isnull=False).exists())

    def test_asignacion_previa_detiene_migracion(self):
        CategoriaProducto.objects.filter(pk=CategoriaProducto.objects.first().pk).update(empresa=self.empresa)
        with self.assertRaisesRegex(RuntimeError, "asignaciones previas"):
            self.ejecutar()
        self.assertFalse(Producto.objects.filter(empresa__isnull=False).exists())

    def test_sucursal_inesperada_detiene_migracion(self):
        Sucursal.objects.filter(pk=self.sucursales[0].pk).update(empresa=None)
        with self.assertRaisesRegex(RuntimeError, "sucursales distintas"):
            self.ejecutar()
        self.assertFalse(Producto.objects.filter(empresa__isnull=False).exists())
