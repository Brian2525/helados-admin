from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.compras.models import ConfiguracionCompraInsumo, Proveedor
from apps.inventario.models import MovimientoInventario, Producto, VarianteProducto
from apps.sucursales.models import Empresa, Sucursal
from apps.usuarios.models import PerfilUsuario


class RecomendacionesDashboardTests(TestCase):
    def setUp(self):
        self.dueno = User.objects.create_user(username="dueno")
        self.empresa = Empresa.objects.create(nombre="Helados", propietario=self.dueno)
        self.centro = Sucursal.objects.create(nombre="Centro", empresa=self.empresa)
        self.norte = Sucursal.objects.create(nombre="Norte", empresa=self.empresa)
        self.variante = VarianteProducto.objects.create(
            producto=Producto.objects.create(nombre="Base de helado", tipo="insumo", controlar_inventario=True),
            nombre="Vainilla", unidad_medida="l",
        )
        self.proveedor = Proveedor.objects.create(propietario=self.dueno, nombre="Proveedor", telefono="5551234")
        ConfiguracionCompraInsumo.objects.create(
            empresa=self.empresa, variante=self.variante, proveedor=self.proveedor,
            plazo_entrega_dias=2, presentacion_compra=18,
        )
        self.url = reverse("dashboard:home")

    def test_muestra_compra_central_y_enlaces_sin_modificar_inventario(self):
        self.client.force_login(self.dueno)
        datos = {
            "variante": self.variante, "empresa": self.empresa,
            "sucursales": [
                {"sucursal": self.centro, "dias_cobertura": Decimal("2"), "motivo_revision": None},
                {"sucursal": self.norte, "dias_cobertura": Decimal("3"), "motivo_revision": None},
            ],
            "proveedor": self.proveedor, "pedir_hoy": True,
            "cantidad_sugerida": Decimal("36"), "cantidad_presentaciones": 2,
            "nombre_presentacion": "caja", "presentacion_compra": Decimal("18"),
            "motivo_revision": None,
        }
        with patch("apps.dashboard.views.sugerencia_compra_centralizada", return_value=datos) as calcular:
            respuesta = self.client.get(self.url, {"sucursal": self.centro.pk})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual({s.pk for s in calcular.call_args.args[0]}, {self.centro.pk, self.norte.pk})
        self.assertContains(respuesta, "Qué pedir hoy")
        self.assertContains(respuesta, "2 cajas de 18 L cada una")
        self.assertContains(respuesta, "36 L en total")
        self.assertContains(respuesta, "Proveedor")
        self.assertContains(respuesta, reverse("inventario:recepcion_list"))
        self.assertContains(respuesta, reverse("inventario:revisar_inventario"))
        self.assertNotContains(respuesta, reverse("inventario:pos_movimiento_create"))
        self.assertFalse(MovimientoInventario.objects.exists())

    def test_sin_acceso_completo_no_publica_cantidad_parcial(self):
        encargado = User.objects.create_user(username="encargado")
        PerfilUsuario.objects.create(usuario=encargado, administracion=True)
        self.centro.usuarios.add(encargado)
        self.client.force_login(encargado)
        with patch("apps.dashboard.views.sugerencia_compra_centralizada") as calcular:
            respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 200)
        calcular.assert_not_called()
        self.assertContains(respuesta, "Se requiere acceso a todas las sucursales")
        self.assertNotContains(respuesta, "Pedir hoy:")

    def test_respeta_permiso_del_dashboard(self):
        usuario = User.objects.create_user(username="sin_permiso")
        PerfilUsuario.objects.create(usuario=usuario, administracion=False)
        self.centro.usuarios.add(usuario)
        self.client.force_login(usuario)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_empresa_activa_sin_configuracion_explica_por_que_esta_vacio(self):
        otra = Empresa.objects.create(nombre="Otra empresa", propietario=self.dueno)
        self.client.force_login(self.dueno)
        sesion = self.client.session
        sesion["empresa_activa_id"] = otra.pk
        sesion.save()
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, "No hay insumos configurados para recomendación en esta empresa")
        self.assertContains(respuesta, reverse("sucursales:empresas"))
        self.assertNotContains(respuesta, "DEMO Base de helado")
