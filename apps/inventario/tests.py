from django.test import TestCase

# Create your tests here.
"""Pegar/adaptar en apps/inventario/tests/test_corte.py.

Tests unitarios de fórmula. Además se requieren pruebas integrales Django
con la BD real para fechas de corte, recetas y movimientos.
"""
from decimal import Decimal
from django.contrib.auth.models import User
from django.test import SimpleTestCase
from django.urls import reverse
from apps.sucursales.models import Sucursal
from apps.inventario.forms import MovimientoInventarioPOSForm
from apps.inventario.models import MovimientoInventario, Producto, VarianteProducto
from apps.inventario.services import calcular_saldo_desde_corte


class SaldoDesdeCorteTests(SimpleTestCase):
    def test_compras_ventas_y_mermas(self):
        # 100 + compra 25 - merma 5 - venta 15 = 105
        saldo = calcular_saldo_desde_corte(
            Decimal("100.0000"), Decimal("20.0000"), Decimal("15.0000")
        )
        self.assertEqual(saldo, Decimal("105.0000"))

    def test_existencia_cero_es_valida(self):
        self.assertEqual(
            calcular_saldo_desde_corte(
                Decimal("0.0000"), Decimal("0.0000"), Decimal("0.0000")
            ),
            Decimal("0.0000"),
        )

    def test_no_recorta_saldo_negativo(self):
        # Un negativo es señal de inconsistencia; no ocultarlo.
        saldo = calcular_saldo_desde_corte(
            Decimal("2.0000"), Decimal("0.0000"), Decimal("3.0000")
        )
        self.assertEqual(saldo, Decimal("-1.0000"))


class MovimientoInventarioVariantesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_superuser(username="administrador")
        cls.sucursal = Sucursal.objects.create(nombre="Sucursal Centro")
        conos = Producto.objects.create(nombre="Conos", controlar_inventario=False)
        envases = Producto.objects.create(
            nombre="Envases", tipo=Producto.TipoProducto.INSUMO, controlar_inventario=True,
        )
        cls.cono = VarianteProducto.objects.create(producto=conos, nombre="Cono sencillo", precio_venta=15)
        cls.barquillo = VarianteProducto.objects.create(producto=envases, nombre="Barquillo")

    def test_admin_acepta_el_insumo_y_rechaza_la_variante_de_venta(self):
        self.client.force_login(self.usuario)
        url = reverse("admin:inventario_movimientoinventario_add")
        respuesta = self.client.get(url)
        self.assertContains(respuesta, "Barquillo")
        self.assertNotContains(respuesta, "Cono sencillo")

        datos = {
            "sucursal": self.sucursal.pk,
            "fecha_hora_0": "2026-12-12",
            "fecha_hora_1": "12:00:00",
            "tipo": MovimientoInventario.TipoMovimiento.AJUSTE_ENTRADA,
            "cantidad": "1.0000",
        }
        respuesta = self.client.post(url, {**datos, "variante": self.cono.pk})
        self.assertIn("variante", respuesta.context["adminform"].form.errors)
        self.assertFalse(MovimientoInventario.objects.exists())
        respuesta = self.client.post(url, {**datos, "variante": self.barquillo.pk})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(MovimientoInventario.objects.get().variante, self.barquillo)

    def test_el_pos_distingue_el_formulario_de_inventario_del_catalogo_de_venta(self):
        datos = {
            "tipo": MovimientoInventario.TipoMovimiento.AJUSTE_ENTRADA,
            "cantidad": "1.0000",
            "observaciones": "Prueba de inventario",
        }
        form = MovimientoInventarioPOSForm(data={**datos, "variante": self.cono.pk})
        self.assertFalse(form.is_valid())
        self.assertIn("variante", form.errors)
        form = MovimientoInventarioPOSForm(data={**datos, "variante": self.barquillo.pk})
        self.assertTrue(form.is_valid(), form.errors)

        self.client.force_login(self.usuario)
        sesion = self.client.session
        sesion["sucursal_activa_id"] = self.sucursal.pk
        sesion.save()
        respuesta = self.client.get(reverse("ventas:pos_nueva_venta"))
        self.assertContains(respuesta, "Cono sencillo")
        self.assertNotContains(respuesta, "Barquillo")
