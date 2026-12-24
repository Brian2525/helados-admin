from django.core.exceptions import ValidationError
from django.contrib.auth.models import User
from django.contrib import admin
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.test.client import RequestFactory
from django.urls import reverse

from apps.compras.models import ConfiguracionCompraInsumo, Proveedor
from apps.inventario.models import (
    CategoriaProducto, GrupoModificador, Modificador, Producto, Receta,
    RecetaDetalle, VarianteModificador, VarianteProducto,
)
from apps.sucursales.models import Empresa, Sucursal
from apps.inventario.models import InventarioDiario, InventarioInicialAutorizado, InventarioInicialDetalle, MovimientoInventario
from apps.sucursales.acceso import EMPRESA_ACTIVA
from apps.inventario.admin import CategoriaProductoAdmin, ProductoAdmin
from apps.ventas.admin import VentaAdmin
from apps.ventas.models import Venta


class PropiedadCatalogoTest(TestCase):
    def test_empresas_pueden_repetir_nombres_sin_compartir_catalogo(self):
        propietario = User.objects.create_user(username="propietario")
        empresa_a = Empresa.objects.create(nombre="Empresa A", propietario=propietario)
        empresa_b = Empresa.objects.create(nombre="Empresa B", propietario=propietario)
        categoria_a = CategoriaProducto.objects.create(empresa=empresa_a, nombre="Helados")
        producto_a = Producto.objects.create(empresa=empresa_a, categoria=categoria_a, nombre="Cono")
        variante_a = VarianteProducto.objects.create(producto=producto_a, nombre="Sencillo")

        self.assertFalse(Producto.objects.filter(empresa=empresa_b).exists())
        categoria_b = CategoriaProducto.objects.create(empresa=empresa_b, nombre="Helados")
        producto_b = Producto.objects.create(empresa=empresa_b, categoria=categoria_b, nombre="Cono")
        self.assertEqual(variante_a.producto.empresa, empresa_a)
        self.assertNotEqual(producto_a.pk, producto_b.pk)

    def test_producto_rechaza_categoria_de_otra_empresa(self):
        propietario = User.objects.create_user(username="propietario")
        empresa_a = Empresa.objects.create(nombre="Empresa A", propietario=propietario)
        empresa_b = Empresa.objects.create(nombre="Empresa B", propietario=propietario)
        categoria_a = CategoriaProducto.objects.create(empresa=empresa_a, nombre="Helados")
        with self.assertRaises(ValidationError):
            Producto(empresa=empresa_b, categoria=categoria_a, nombre="Cono").full_clean()
        with self.assertRaises(ValidationError):
            Producto.objects.create(empresa=empresa_b, categoria=categoria_a, nombre="Cono")

    def test_nombre_de_categoria_sin_empresa_conserva_unicidad(self):
        CategoriaProducto.objects.create(nombre="Legado")
        with self.assertRaises(IntegrityError), transaction.atomic():
            CategoriaProducto.objects.create(nombre="Legado")

    def test_receta_y_modificador_rechazan_insumo_de_otra_empresa(self):
        propietario = User.objects.create_user(username="propietario")
        empresa_a = Empresa.objects.create(nombre="Empresa A", propietario=propietario)
        empresa_b = Empresa.objects.create(nombre="Empresa B", propietario=propietario)
        venta = VarianteProducto.objects.create(
            producto=Producto.objects.create(nombre="Cono", empresa=empresa_a), nombre="Sencillo",
        )
        insumo = VarianteProducto.objects.create(
            producto=Producto.objects.create(nombre="Base", empresa=empresa_b, tipo=Producto.TipoProducto.INSUMO),
            nombre="Vainilla",
        )
        receta = Receta.objects.create(variante_vendida=venta)
        with self.assertRaises(ValidationError):
            RecetaDetalle(receta=receta, insumo=insumo, cantidad=1).full_clean()
        with self.assertRaises(ValidationError):
            RecetaDetalle.objects.create(receta=receta, insumo=insumo, cantidad=1)
        grupo = GrupoModificador.objects.create(nombre="Extras")
        modificador = Modificador.objects.create(grupo=grupo, nombre="Base", insumo=insumo)
        with self.assertRaises(ValidationError):
            VarianteModificador(variante=venta, modificador=modificador, cantidad=1).full_clean()
        with self.assertRaises(ValidationError):
            VarianteModificador.objects.create(variante=venta, modificador=modificador, cantidad=1)

    def test_compra_rechaza_variante_de_otra_empresa(self):
        propietario = User.objects.create_user(username="propietario")
        empresa_a = Empresa.objects.create(nombre="Empresa A", propietario=propietario)
        empresa_b = Empresa.objects.create(nombre="Empresa B", propietario=propietario)
        variante = VarianteProducto.objects.create(
            producto=Producto.objects.create(
                nombre="Base", empresa=empresa_a, tipo=Producto.TipoProducto.INSUMO,
                controlar_inventario=True,
            ),
            nombre="Vainilla",
        )
        proveedor = Proveedor.objects.create(nombre="Proveedor", propietario=propietario)
        with self.assertRaises(ValidationError):
            ConfiguracionCompraInsumo.objects.create(
                empresa=empresa_b, variante=variante, proveedor=proveedor,
                plazo_entrega_dias=2, presentacion_compra=1,
            )

    def test_inventarios_y_movimientos_rechazan_variante_ajena(self):
        propietario = User.objects.create_user(username="inventario_prop")
        empresa_a = Empresa.objects.create(nombre="A inventario", propietario=propietario)
        empresa_b = Empresa.objects.create(nombre="B inventario", propietario=propietario)
        sucursal = Sucursal.objects.create(nombre="Sucursal A", empresa=empresa_a)
        ajena = VarianteProducto.objects.create(
            producto=Producto.objects.create(nombre="Ajeno", empresa=empresa_b), nombre="Unidad",
        )
        with self.assertRaises(ValidationError):
            MovimientoInventario.objects.create(
                sucursal=sucursal, variante=ajena,
                tipo=MovimientoInventario.TipoMovimiento.COMPRA, cantidad=1,
            )
        with self.assertRaises(ValidationError):
            InventarioDiario.objects.create(sucursal=sucursal, variante=ajena, fecha="2026-12-23", cantidad=1)
        corte = InventarioInicialAutorizado.objects.create(sucursal=sucursal, usuario=propietario)
        with self.assertRaises(ValidationError):
            InventarioInicialDetalle.objects.create(inventario=corte, variante=ajena, cantidad=1)

    def test_alta_producto_asigna_empresa_del_contexto_validado(self):
        usuario = User.objects.create_superuser(username="admin", email="admin@example.invalid", password="clave")
        Empresa.objects.create(nombre="A", propietario=usuario)
        empresa_b = Empresa.objects.create(nombre="B", propietario=usuario)
        self.client.force_login(usuario)
        sesion = self.client.session
        sesion[EMPRESA_ACTIVA] = empresa_b.pk
        sesion.save()
        respuesta = self.client.post(reverse("inventario:producto_create"), {
            "nombre": "Cono", "descripcion": "", "tipo": Producto.TipoProducto.TERMINADO,
            "registrar_venta_diaria": "on", "activo": "on",
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Producto.objects.get(nombre="Cono").empresa_id, empresa_b.pk)

    def test_alta_producto_sin_contexto_y_varias_empresas_se_deniega(self):
        usuario = User.objects.create_superuser(username="admin", email="admin@example.invalid", password="clave")
        Empresa.objects.create(nombre="A", propietario=usuario)
        Empresa.objects.create(nombre="B", propietario=usuario)
        self.client.force_login(usuario)
        respuesta = self.client.post(reverse("inventario:producto_create"), {
            "nombre": "Cono", "tipo": Producto.TipoProducto.TERMINADO,
        })
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(Producto.objects.exists())

    def test_alta_producto_con_empresa_ajena_en_sesion_se_deniega(self):
        usuario = User.objects.create_user(username="admin", password="clave")
        Empresa.objects.create(nombre="Propia", propietario=usuario)
        usuario.perfil.finanzas = True
        usuario.perfil.save(update_fields=["finanzas"])
        otro_usuario = User.objects.create_user(username="otro")
        ajena = Empresa.objects.create(nombre="Ajena", propietario=otro_usuario)
        self.client.force_login(usuario)
        sesion = self.client.session
        sesion[EMPRESA_ACTIVA] = ajena.pk
        sesion.save()
        respuesta = self.client.post(reverse("inventario:producto_create"), {
            "nombre": "Cono", "tipo": Producto.TipoProducto.TERMINADO,
        })
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(Producto.objects.filter(empresa=ajena).exists())

    def test_catalogo_exige_permiso_administrativo_en_urls_directas(self):
        usuario = User.objects.create_user(username="catalogo_sin_permiso")
        empresa = Empresa.objects.create(nombre="Empresa propia", propietario=usuario)
        producto = Producto.objects.create(nombre="Producto", empresa=empresa)
        self.client.force_login(usuario)
        sesion = self.client.session
        sesion[EMPRESA_ACTIVA] = empresa.pk
        sesion.save()

        for url in (
            reverse("inventario:producto_list"),
            reverse("inventario:producto_update", args=[producto.pk]),
            reverse("inventario:variante_list", args=[producto.pk]),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

        respuesta = self.client.post(
            reverse("inventario:variante_create", args=[producto.pk]),
            {"nombre": "No autorizada", "precio_venta": "10", "activo": "on"},
        )
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(VarianteProducto.objects.filter(producto=producto).exists())

    def test_borrado_de_variante_resuelve_producto_dentro_de_empresa_activa(self):
        usuario = User.objects.create_user(username="catalogo_multiempresa")
        empresa_a = Empresa.objects.create(nombre="Empresa A", propietario=usuario)
        empresa_b = Empresa.objects.create(nombre="Empresa B", propietario=usuario)
        usuario.perfil.administracion = True
        usuario.perfil.save(update_fields=["administracion"])
        producto_b = Producto.objects.create(nombre="Producto B", empresa=empresa_b)
        variante_b = VarianteProducto.objects.create(producto=producto_b, nombre="B")
        self.client.force_login(usuario)
        sesion = self.client.session
        sesion[EMPRESA_ACTIVA] = empresa_a.pk
        sesion.save()

        respuesta = self.client.get(reverse(
            "inventario:variante_delete", args=[producto_b.pk, variante_b.pk]
        ))
        self.assertEqual(respuesta.status_code, 404)
        self.assertTrue(VarianteProducto.objects.filter(pk=variante_b.pk).exists())

    def test_admin_de_ventas_limita_listados_a_empresa_activa(self):
        usuario = User.objects.create_user(username="admin_ventas_multi")
        empresa_a = Empresa.objects.create(nombre="Empresa A", propietario=usuario)
        empresa_b = Empresa.objects.create(nombre="Empresa B", propietario=usuario)
        sucursal_a = Sucursal.objects.create(nombre="Sucursal A", empresa=empresa_a)
        sucursal_b = Sucursal.objects.create(nombre="Sucursal B", empresa=empresa_b)
        venta_a = Venta.objects.create(
            sucursal=sucursal_a, usuario=usuario, metodo_pago=Venta.MetodoPago.OTRO,
        )
        Venta.objects.create(
            sucursal=sucursal_b, usuario=usuario, metodo_pago=Venta.MetodoPago.OTRO,
        )
        request = RequestFactory().get("/admin/")
        request.user = usuario
        request.session = {EMPRESA_ACTIVA: empresa_a.pk}

        qs = VentaAdmin(Venta, admin.site).get_queryset(request)
        self.assertEqual(list(qs.values_list("pk", flat=True)), [venta_a.pk])

    def test_admin_exige_empresa_al_crear_producto_y_categoria(self):
        usuario = User.objects.create_superuser(username="admin", email="admin@example.invalid", password="clave")
        peticion = RequestFactory().get("/admin/")
        peticion.user = usuario
        for modelo, administrador in ((Producto, ProductoAdmin), (CategoriaProducto, CategoriaProductoAdmin)):
            formulario = administrador(modelo, admin.site).get_form(peticion)
            self.assertTrue(formulario.base_fields["empresa"].required)
