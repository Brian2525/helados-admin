from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.compras.models import ConfiguracionCompraInsumo, Proveedor
from apps.compras.services_recomendacion import sugerencia_compra_centralizada, sugerencia_compra_insumo
from apps.compras.queries_recomendacion import tablas_recomendacion_compra
from apps.inventario.models import Producto, VarianteProducto
from apps.sucursales.models import Empresa, Sucursal


class SugerenciaCompraTests(TestCase):
    def setUp(self):
        self.dueno = User.objects.create_user(username="dueno")
        self.otro = User.objects.create_user(username="otro")
        self.empresa = Empresa.objects.create(nombre="Helados", propietario=self.dueno)
        self.sucursal = Sucursal.objects.create(nombre="Centro", empresa=self.empresa)
        self.base = VarianteProducto.objects.create(
            producto=Producto.objects.create(nombre="Base", empresa=self.empresa, tipo="insumo", controlar_inventario=True),
            nombre="Vainilla", unidad_medida="l",
        )
        self.proveedor = Proveedor.objects.create(propietario=self.dueno, nombre="Proveedor", activo=True)

    def configurar(self, **cambios):
        datos = dict(
            empresa=self.empresa, variante=self.base, proveedor=self.proveedor,
            plazo_entrega_dias=2, presentacion_compra=Decimal("18"), dias_cobertura_compra=14,
        )
        datos.update(cambios)
        configuracion = ConfiguracionCompraInsumo(**datos)
        configuracion.full_clean()
        configuracion.save()
        return configuracion

    def cobertura(self, existencia):
        return dict(
            sucursal=self.sucursal, variante=self.base, semanas=[],
            promedio_diario=Decimal("5"), existencia_disponible=Decimal(existencia),
            dias_cobertura=Decimal(existencia) / 5, motivo_revision=None,
        )

    def test_umbral_y_redondeo_a_cajas(self):
        self.configurar()
        with patch("apps.compras.services_recomendacion.cobertura_semanal_insumo", return_value=self.cobertura("15")):
            datos = sugerencia_compra_insumo(self.sucursal, self.base)
        # 2 días de entrega + 14 de cobertura + 1 de reserva = 85 L; 85 - 15 = 70 L.
        self.assertTrue(datos["pedir_hoy"])
        self.assertEqual(datos["cantidad_sugerida"], Decimal("72"))
        self.assertEqual(datos["cantidad_presentaciones"], 4)
        self.assertEqual(datos["nombre_presentacion"], "caja")
        self.assertEqual(datos["proveedor"], self.proveedor)
        self.assertTrue(datos["verificar_pedidos_pendientes"])
        with patch("apps.compras.services_recomendacion.cobertura_semanal_insumo", return_value=self.cobertura("16")):
            datos = sugerencia_compra_insumo(self.sucursal, self.base)
        self.assertFalse(datos["pedir_hoy"])
        self.assertEqual(datos["cantidad_sugerida"], Decimal("0"))

    def test_falta_configuracion_indica_datos(self):
        with patch("apps.compras.services_recomendacion.cobertura_semanal_insumo", return_value=self.cobertura("15")):
            datos = sugerencia_compra_insumo(self.sucursal, self.base)
        self.assertIsNone(datos["cantidad_sugerida"])
        self.assertIn("proveedor habitual", datos["motivo_revision"])

    def test_no_permite_proveedor_de_otro_propietario(self):
        ajeno = Proveedor.objects.create(propietario=self.otro, nombre="Ajeno")
        with self.assertRaises(ValidationError):
            self.configurar(proveedor=ajeno)

    def test_compra_central_suma_necesidades_y_redondea_una_vez(self):
        segunda = Sucursal.objects.create(nombre="Norte", empresa=self.empresa)
        self.configurar()

        def cobertura(sucursal, variante, instante=None):
            datos = self.cobertura("15" if sucursal == self.sucursal else "14")
            datos["sucursal"] = sucursal
            return datos

        with patch("apps.compras.services_recomendacion.cobertura_semanal_insumo", side_effect=cobertura):
            datos = sugerencia_compra_centralizada([self.sucursal, segunda], self.base)
        self.assertTrue(datos["pedir_hoy"])
        # Necesidades 70 + 71 L: una compra central de ocho cajas de 18 L.
        self.assertEqual(datos["cantidad_sugerida"], Decimal("144"))
        self.assertEqual(datos["cantidad_presentaciones"], 8)
        self.assertEqual(len(datos["sucursales"]), 2)

    def test_compra_central_no_oculta_sucursal_sin_historial(self):
        segunda = Sucursal.objects.create(nombre="Norte", empresa=self.empresa)
        self.configurar()

        def cobertura(sucursal, variante, instante=None):
            datos = self.cobertura("15")
            datos["sucursal"] = sucursal
            if sucursal == segunda:
                datos["motivo_revision"] = "Historial insuficiente."
            return datos

        with patch("apps.compras.services_recomendacion.cobertura_semanal_insumo", side_effect=cobertura):
            datos = sugerencia_compra_centralizada([self.sucursal, segunda], self.base)
        self.assertIsNone(datos["cantidad_sugerida"])
        self.assertIn("Norte", datos["motivo_revision"])

    def test_pedido_por_sucursal_redondea_cada_necesidad_hacia_arriba(self):
        segunda = Sucursal.objects.create(nombre="Norte", empresa=self.empresa)
        self.configurar(presentacion_compra=Decimal("10"))

        def cobertura(sucursal, variante, instante=None):
            return dict(sucursal=sucursal, variante=variante, semanas=[],
                        promedio_diario=Decimal("1"), existencia_disponible=Decimal("2"),
                        dias_cobertura=Decimal("2"), motivo_revision=None)

        with patch("apps.compras.services_recomendacion.cobertura_semanal_insumo", side_effect=cobertura):
            tabla = tablas_recomendacion_compra(Sucursal.objects.filter(pk__in=[self.sucursal.pk, segunda.pk]))[0]
        self.assertEqual(tabla["proveedores"][0]["filas"][0]["cantidad_presentaciones"], 3)
        grupos = tabla["proveedores_sucursal"]
        self.assertEqual({grupo["sucursal"].pk for grupo in grupos}, {self.sucursal.pk, segunda.pk})
        self.assertEqual([grupo["filas"][0]["cantidad_presentaciones"] for grupo in grupos], [2, 2])
