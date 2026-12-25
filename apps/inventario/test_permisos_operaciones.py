from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Permission, User
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.permissions import tiene_permiso_operacion
from apps.sucursales.models import Empresa, Sucursal
from apps.usuarios.models import EmpresaUsuario

from .models import (
    InventarioInicialAutorizado, InventarioInicialDetalle, MovimientoInventario,
    Producto, Receta, VarianteProducto,
)
from .services import realizar_recuento, registrar_entrada_inventario


class PermisosOperacionesInventarioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = User.objects.create_user("dueno_inv_perm")
        cls.otro_dueno = User.objects.create_user("otro_dueno_inv_perm")
        cls.vendedor = User.objects.create_user("vendedor_inv_perm")
        cls.inventarista = User.objects.create_user("inventarista_inv_perm")
        cls.supervisor = User.objects.create_user("supervisor_inv_perm")
        cls.sin_modulo = User.objects.create_user("sin_modulo_inv_perm")
        cls.superusuario = User.objects.create_superuser("super_inv_perm", "super_inv@example.com", "clave")
        cls.empresa = Empresa.objects.create(nombre="Empresa inventario", propietario=cls.dueno)
        cls.otra_empresa = Empresa.objects.create(nombre="Otra empresa inventario", propietario=cls.otro_dueno)
        cls.sucursal = Sucursal.objects.create(nombre="Sucursal inventario", empresa=cls.empresa)
        cls.sucursal_otra_empresa = Sucursal.objects.create(nombre="Sucursal multiempresa", empresa=cls.otra_empresa)
        cls.sucursal_no_asignada = Sucursal.objects.create(nombre="Sucursal sin acceso", empresa=cls.otra_empresa)
        cls.legada = Sucursal.objects.create(nombre="Sucursal legada", propietario=cls.vendedor)
        for empresa in (cls.empresa, cls.otra_empresa):
            EmpresaUsuario.objects.create(empresa=empresa, usuario=cls.vendedor, rol=EmpresaUsuario.Rol.OPERADOR)
        cls.sucursal.usuarios.add(cls.vendedor, cls.inventarista, cls.supervisor, cls.sin_modulo)
        cls.sucursal_otra_empresa.usuarios.add(cls.vendedor)
        cls.vendedor.perfil.ventas = True
        cls.vendedor.perfil.save(update_fields=["ventas"])
        cls.inventarista.perfil.inventario = True
        cls.inventarista.perfil.save(update_fields=["inventario"])
        cls.supervisor.perfil.supervisor = True
        cls.supervisor.perfil.save(update_fields=["supervisor"])
        producto = Producto.objects.create(nombre="Insumo autorizado", empresa=cls.empresa, tipo=Producto.TipoProducto.INSUMO, controlar_inventario=True)
        cls.variante = VarianteProducto.objects.create(producto=producto, nombre="Presentacion")
        permiso = Permission.objects.get(content_type__app_label="inventario", codename="realizar_recuento_inventario")
        cls.vendedor.user_permissions.add(permiso)
        cls.sin_modulo.user_permissions.add(permiso)
        corte = InventarioInicialAutorizado.objects.create(
            sucursal=cls.sucursal, usuario=cls.dueno,
            estado=InventarioInicialAutorizado.Estado.AUTORIZADO,
            fecha_corte=timezone.now() - timedelta(hours=1),
        )
        InventarioInicialDetalle.objects.create(inventario=corte, variante=cls.variante, cantidad=Decimal("10.0000"))

    def entrar(self, usuario, sucursal, empresa):
        self.client.force_login(usuario)
        sesion = self.client.session
        sesion["empresa_activa_id"] = empresa.pk
        sesion["sucursal_activa_id"] = sucursal.pk
        sesion.save()

    def test_preparacion_respeta_empresa_de_sucursal_activa(self):
        receta = Receta.objects.create(
            variante_vendida=self.variante, momento_consumo=Receta.MomentoConsumo.PREPARACION,
        )
        url = reverse("inventario:preparacion_create", args=[self.variante.pk])
        self.entrar(self.vendedor, self.sucursal, self.empresa)
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["receta"], receta)

        self.entrar(self.vendedor, self.sucursal_otra_empresa, self.otra_empresa)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {"cantidad": 1}).status_code, 404)
        self.assertFalse(MovimientoInventario.objects.exists())

    def test_recepcion_en_vista_y_servicio_respeta_modulo_y_sucursal(self):
        url = reverse("inventario:recepcion_create", args=[self.variante.pk])
        self.entrar(self.vendedor, self.sucursal, self.empresa)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(url, {"cantidad": "2.0000"}).status_code, 302)
        self.assertEqual(MovimientoInventario.objects.count(), 1)
        self.entrar(self.sin_modulo, self.sucursal, self.empresa)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"cantidad": "2.0000"}).status_code, 403)
        self.assertEqual(MovimientoInventario.objects.count(), 1)
        for usuario, sucursal in ((self.sin_modulo, self.sucursal), (self.vendedor, self.sucursal_no_asignada)):
            with self.assertRaises(PermissionDenied):
                registrar_entrada_inventario(
                    sucursal=sucursal, variante=self.variante, cantidad=Decimal("2.0000"), usuario=usuario,
                )
        self.assertEqual(MovimientoInventario.objects.count(), 1)

    def test_multiempresa_y_sucursal_legada(self):
        for sucursal in (self.sucursal, self.sucursal_otra_empresa, self.legada):
            self.assertTrue(tiene_permiso_operacion(
                self.vendedor, sucursal=sucursal, modulos=("ventas", "inventario", "supervisor")
            ))
        self.assertFalse(tiene_permiso_operacion(
            self.vendedor, sucursal=self.sucursal_no_asignada, modulos=("ventas",)
        ))
        self.entrar(self.vendedor, self.sucursal_otra_empresa, self.otra_empresa)
        self.assertEqual(self.client.get(reverse("inventario:recepcion_list")).status_code, 200)
        self.entrar(self.vendedor, self.sucursal_otra_empresa, self.empresa)
        self.assertEqual(self.client.post(
            reverse("inventario:recepcion_create", args=[self.variante.pk]), {"cantidad": "2"}
        ).status_code, 302)
        self.assertEqual(MovimientoInventario.objects.count(), 0)

    def test_inventario_supervisor_y_superusuario_pueden_recibir(self):
        url = reverse("inventario:recepcion_create", args=[self.variante.pk])
        for usuario in (self.inventarista, self.supervisor, self.superusuario):
            with self.subTest(usuario=usuario.username):
                self.entrar(usuario, self.sucursal, self.empresa)
                self.assertEqual(self.client.get(url).status_code, 200)
                self.assertEqual(self.client.post(url, {"cantidad": "1"}).status_code, 302)
        self.assertEqual(MovimientoInventario.objects.count(), 3)

    def test_recuento_exige_permiso_especifico_y_sucursal(self):
        with self.assertRaises(PermissionDenied):
            realizar_recuento(sucursal_id=self.sucursal.pk, variante_id=self.variante.pk,
                             cantidad_fisica=Decimal("12"), usuario=self.dueno)
        with self.assertRaises(PermissionDenied):
            realizar_recuento(sucursal_id=self.sucursal_no_asignada.pk, variante_id=self.variante.pk,
                             cantidad_fisica=Decimal("12"), usuario=self.vendedor)
        self.assertEqual(MovimientoInventario.objects.count(), 0)
        movimiento = realizar_recuento(
            sucursal_id=self.sucursal.pk, variante_id=self.variante.pk,
            cantidad_fisica=Decimal("12"), usuario=self.vendedor,
        )
        self.assertEqual(movimiento.tipo, MovimientoInventario.TipoMovimiento.AJUSTE_ENTRADA)
        self.assertEqual(MovimientoInventario.objects.count(), 1)

    def test_usuario_inactivo_no_puede_operar(self):
        self.vendedor.is_active = False
        self.vendedor.save(update_fields=["is_active"])
        self.assertFalse(tiene_permiso_operacion(self.vendedor, sucursal=self.sucursal, modulos=("ventas",)))
        self.assertFalse(tiene_permiso_operacion(
            self.vendedor, "inventario.realizar_recuento_inventario", self.sucursal
        ))
