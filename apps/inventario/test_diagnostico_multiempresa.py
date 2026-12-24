from io import StringIO
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.inventario.models import CategoriaProducto, InventarioDiario, Producto, VarianteProducto
from apps.sucursales.models import Empresa, Sucursal
from apps.ventas.models import Venta, VentaDetalle


class DiagnosticoMultiempresaTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        propietario = User.objects.create_user(username="propietario")
        cls.empresa_a = Empresa.objects.create(nombre="Empresa A", propietario=propietario)
        cls.empresa_b = Empresa.objects.create(nombre="Empresa B", propietario=propietario)
        cls.sucursal = Sucursal.objects.create(nombre="Sucursal A", empresa=cls.empresa_a, propietario=propietario)
        categoria = CategoriaProducto.objects.create(nombre="Categoría", empresa=cls.empresa_a)
        producto = Producto.objects.create(nombre="Producto", empresa=cls.empresa_b)
        # Simula un registro preexistente inválido para comprobar el diagnóstico.
        Producto.objects.filter(pk=producto.pk).update(categoria=categoria)
        variante = VarianteProducto.objects.create(producto=producto, nombre="Variante")
        # bulk_create recrea un registro histórico inválido que ya existía antes
        # de las validaciones actuales del modelo.
        InventarioDiario.objects.bulk_create([
            InventarioDiario(sucursal=cls.sucursal, variante=variante, fecha="2026-12-01", cantidad=2)
        ])
        venta = Venta.objects.create(
            sucursal=cls.sucursal, usuario=propietario, metodo_pago=Venta.MetodoPago.EFECTIVO,
            subtotal=Decimal("12.50"), total=Decimal("12.50"), efectivo=Decimal("12.50"),
            monto_recibido=Decimal("12.50"),
        )
        VentaDetalle.objects.bulk_create([
            VentaDetalle(
                venta=venta, variante=variante, producto_nombre="Producto",
                variante_nombre="Variante", cantidad=1, precio_unitario=Decimal("12.50"),
            )
        ])

    def test_informe_agregado_detecta_cruces_y_no_escribe(self):
        salida = StringIO()
        with CaptureQueriesContext(connection) as consultas:
            call_command("diagnostico_multiempresa", stdout=salida)
        informe = salida.getvalue()
        self.assertIn("Cruces Inventario diario/producto: 1", informe)
        self.assertIn("Detalles de venta con producto de otra empresa o sin dueño: 1", informe)
        self.assertIn("ventas=1,12.5,0,12.5", informe)
        self.assertIn("Productos con categoría de otra empresa o sin dueño: 1", informe)
        self.assertIn("S1: E1", informe)
        self.assertNotIn("Sucursal A", informe)
        self.assertNotIn("Empresa A", informe)
        self.assertNotIn("Producto", informe.split("CATÁLOGO Y EMPRESAS")[0])
        self.assertFalse(any(
            consulta["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
            for consulta in consultas
        ))

    def test_funciona_sin_columnas_nuevas_en_base_de_datos(self):
        descripcion_original = connection.introspection.get_table_description

        def esquema_anterior(cursor, tabla):
            columnas = descripcion_original(cursor, tabla)
            if tabla in (Producto._meta.db_table, CategoriaProducto._meta.db_table):
                return [col for col in columnas if col.name != "empresa_id"]
            return columnas

        salida = StringIO()
        with patch.object(connection.introspection, "get_table_description", side_effect=esquema_anterior):
            call_command("diagnostico_multiempresa", stdout=salida)
        self.assertIn("Cruce venta/producto: NO VERIFICABLE", salida.getvalue())
        self.assertIn("Productos sin empresa: NO VERIFICABLE", salida.getvalue())
