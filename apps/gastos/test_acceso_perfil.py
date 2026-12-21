from decimal import Decimal

from django.contrib.auth.models import Permission, User
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse

from apps.sucursales.models import Empresa, Sucursal
from apps.usuarios.models import PerfilUsuario

from .models import CajaChica, CategoriaGasto, Gasto, MovimientoCajaChica
from .services import ingresar_dinero_caja_chica, registrar_gasto_caja_chica


class AccesoGastosPerfilTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = User.objects.create_user("dueno_acceso")
        cls.operador = User.objects.create_user("operador_acceso")
        cls.vendedor = User.objects.create_user("vendedor_acceso")
        cls.sin_perfil = User.objects.create_user("sin_perfil_acceso")
        cls.sin_permiso = User.objects.create_user("sin_permiso_acceso")
        cls.ajeno = User.objects.create_user("ajeno_acceso")
        cls.superusuario = User.objects.create_superuser("super_acceso", "super@example.com", "clave")
        cls.empresa = Empresa.objects.create(nombre="Empresa acceso", propietario=cls.dueno)
        cls.otra_empresa = Empresa.objects.create(nombre="Empresa ajena acceso", propietario=cls.ajeno)
        cls.sucursal = Sucursal.objects.create(nombre="Sucursal acceso", empresa=cls.empresa)
        cls.otra_sucursal = Sucursal.objects.create(nombre="Otra sucursal acceso", empresa=cls.empresa)
        cls.sucursal_ajena = Sucursal.objects.create(nombre="Sucursal ajena acceso", empresa=cls.otra_empresa)
        cls.sucursal.usuarios.add(cls.operador, cls.vendedor, cls.sin_perfil, cls.sin_permiso)
        cls.categoria = CategoriaGasto.objects.create(nombre="Categoria acceso", empresa=cls.empresa)
        cls.gasto = Gasto.objects.create(sucursal=cls.sucursal, categoria=cls.categoria, monto=Decimal("10.00"))
        cls.gasto_otra_sucursal = Gasto.objects.create(sucursal=cls.otra_sucursal, categoria=cls.categoria, monto=Decimal("10.00"))
        cls.gasto_ajeno = Gasto.objects.create(sucursal=cls.sucursal_ajena, categoria=CategoriaGasto.objects.create(nombre="Ajena", empresa=cls.otra_empresa), monto=Decimal("10.00"))
        cls.caja = CajaChica.objects.create(sucursal=cls.sucursal, fondo_objetivo=Decimal("100.00"), saldo_actual=Decimal("80.00"))
        cls.operador.perfil.ventas = True
        cls.operador.perfil.finanzas = True
        cls.operador.perfil.save()
        cls.vendedor.perfil.ventas = True
        cls.vendedor.perfil.save(update_fields=["ventas"])
        cls.dueno.perfil.ventas = True
        cls.dueno.perfil.finanzas = True
        cls.dueno.perfil.save()
        cls.ajeno.perfil.ventas = True
        cls.ajeno.perfil.finanzas = True
        cls.ajeno.perfil.save()
        PerfilUsuario.objects.filter(usuario=cls.sin_perfil).delete()
        permiso = Permission.objects.get(content_type__app_label="gastos", codename="puede_reponer_caja_chica")
        cls.dueno.user_permissions.add(permiso)

    def entrar(self, usuario, empresa=None):
        self.client.force_login(usuario)
        sesion = self.client.session
        sesion["empresa_activa_id"] = (empresa or self.empresa).pk
        sesion["sucursal_activa_id"] = self.sucursal.pk
        sesion.save()

    def datos(self, sucursal=None, categoria=None):
        return {"sucursal": (sucursal or self.sucursal).pk, "categoria": (categoria or self.categoria).pk,
                "fecha": "2026-12-20", "monto": "15.00", "descripcion": "Prueba acceso"}

    def test_perfiles_nuevos_y_sin_duplicados(self):
        nuevo = User.objects.create_user("nuevo_acceso")
        self.assertEqual(PerfilUsuario.objects.filter(usuario=nuevo).count(), 1)
        nuevo.save()
        self.assertEqual(PerfilUsuario.objects.filter(usuario=nuevo).count(), 1)
        self.assertFalse(nuevo.perfil.ventas)
        self.assertFalse(nuevo.perfil.finanzas)

    def test_modulos_denegados_no_modifican_gastos(self):
        casos = ((self.sin_perfil, 403), (self.sin_permiso, 403))
        for usuario, estado in casos:
            with self.subTest(usuario=usuario.username):
                self.entrar(usuario)
                for nombre, args, metodo in (
                    ("list", [], "get"), ("create", [], "get"), ("create", [], "post"),
                    ("update", [self.gasto.pk], "get"), ("update", [self.gasto.pk], "post"),
                    ("delete", [self.gasto.pk], "get"), ("delete", [self.gasto.pk], "post"),
                ):
                    url = reverse("gastos:" + nombre, args=args)
                    respuesta = getattr(self.client, metodo)(url, self.datos() if metodo == "post" else {})
                    self.assertEqual(respuesta.status_code, estado, (nombre, metodo))
                self.assertEqual(Gasto.objects.count(), 3)
                self.gasto.refresh_from_db()
                self.assertEqual(self.gasto.monto, Decimal("10.00"))

    def test_anonimo_redirigido_y_superusuario_autorizado(self):
        for nombre, args in (("create", []), ("update", [self.gasto.pk]), ("delete", [self.gasto.pk])):
            self.assertEqual(self.client.get(reverse("gastos:" + nombre, args=args)).status_code, 302)
        self.assertEqual(Gasto.objects.count(), 3)
        self.entrar(self.superusuario)
        self.assertEqual(self.client.get(reverse("gastos:create")).status_code, 200)
        self.assertEqual(self.client.get(reverse("gastos:update", args=[self.gasto.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("gastos:delete", args=[self.gasto.pk])).status_code, 200)

    def test_perfil_autorizado_y_aislamiento_de_sucursales(self):
        self.entrar(self.operador)
        self.assertEqual(self.client.post(reverse("gastos:create"), self.datos()).status_code, 302)
        self.assertEqual(Gasto.objects.count(), 4)
        for gasto in (self.gasto_otra_sucursal, self.gasto_ajeno):
            for nombre in ("update", "delete"):
                url = reverse("gastos:" + nombre, args=[gasto.pk])
                self.assertEqual(self.client.get(url).status_code, 404)
                self.assertEqual(self.client.post(url, self.datos()).status_code, 404)
        self.assertEqual(self.client.post(reverse("gastos:create"), self.datos(self.otra_sucursal)).status_code, 200)
        self.assertEqual(Gasto.objects.count(), 4)
        self.assertEqual(self.client.post(reverse("gastos:update", args=[self.gasto.pk]), self.datos()).status_code, 302)
        self.assertEqual(self.client.post(reverse("gastos:delete", args=[self.gasto.pk])).status_code, 302)
        self.assertFalse(Gasto.objects.filter(pk=self.gasto.pk).exists())

    def test_empresa_ajena_no_modifica_gastos(self):
        self.entrar(self.ajeno, self.otra_empresa)
        self.assertEqual(self.client.post(reverse("gastos:create"), self.datos()).status_code, 200)
        self.assertEqual(self.client.post(reverse("gastos:update", args=[self.gasto.pk]), self.datos()).status_code, 404)
        self.assertEqual(self.client.post(reverse("gastos:delete", args=[self.gasto.pk])).status_code, 404)
        self.assertEqual(Gasto.objects.count(), 3)

    def test_registro_y_reposicion_caja_son_operaciones_distintas(self):
        self.entrar(self.operador)
        url_gasto = reverse("gastos:caja_chica")
        url_reponer = reverse("gastos:caja_chica_reponer")
        self.assertFalse(self.client.get(url_gasto).context["puede_reponer"])
        self.assertEqual(self.client.post(url_reponer, {"monto": "10.00"}).status_code, 403)
        self.assertEqual(self.client.post(url_gasto, {"categoria": self.categoria.pk, "monto": "12.00", "descripcion": "Prueba"}).status_code, 302)
        self.caja.refresh_from_db()
        self.assertEqual(self.caja.saldo_actual, Decimal("68.00"))
        self.assertEqual(MovimientoCajaChica.objects.count(), 1)
        self.entrar(self.dueno)
        self.assertTrue(self.client.get(url_gasto).context["puede_reponer"])
        self.assertEqual(self.client.post(url_reponer, {"monto": "10.00"}).status_code, 302)
        self.caja.refresh_from_db()
        self.assertEqual(self.caja.saldo_actual, Decimal("78.00"))
        self.assertEqual(MovimientoCajaChica.objects.count(), 2)

    def test_vendedor_solo_registra_gastos_de_caja_chica(self):
        self.entrar(self.vendedor)
        total_inicial = Gasto.objects.count()
        for metodo in ("get", "post"):
            respuesta = getattr(self.client, metodo)(reverse("gastos:create"), self.datos())
            self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(Gasto.objects.count(), total_inicial)
        self.assertEqual(self.client.post(reverse("gastos:caja_chica"), {
            "categoria": self.categoria.pk, "monto": "12.00", "descripcion": "Compra menor",
        }).status_code, 302)
        self.assertEqual(Gasto.objects.count(), total_inicial + 1)
        gasto = Gasto.objects.latest("pk")
        self.assertEqual(gasto.origen_fondos, Gasto.OrigenFondos.CAJA_CHICA)
        self.assertEqual(gasto.sucursal, self.sucursal)
        self.assertEqual(self.client.post(reverse("gastos:caja_chica_reponer"), {"monto": "10.00"}).status_code, 403)

    def test_caja_chica_rechaza_usuarios_sin_permiso_de_modulo(self):
        for usuario in (self.sin_perfil, self.sin_permiso):
            self.entrar(usuario)
            saldo = self.caja.saldo_actual
            respuesta = self.client.post(reverse("gastos:caja_chica"), {
                "categoria": self.categoria.pk, "monto": "12.00", "descripcion": "No autorizado",
            })
            self.assertEqual(respuesta.status_code, 403)
            self.caja.refresh_from_db()
            self.assertEqual(self.caja.saldo_actual, saldo)
        self.assertEqual(MovimientoCajaChica.objects.count(), 0)

    def test_servicios_de_caja_chica_verifican_accion_y_sucursal(self):
        total_gastos = Gasto.objects.count()
        for usuario, sucursal in (
            (self.sin_permiso, self.sucursal),
            (self.operador, self.sucursal_ajena),
            (self.ajeno, self.sucursal),
        ):
            with self.assertRaises(PermissionDenied):
                registrar_gasto_caja_chica(
                    sucursal=sucursal, categoria=self.categoria, monto=Decimal("5.00"),
                    descripcion="Denegado", usuario=usuario,
                )
        with self.assertRaises(PermissionDenied):
            ingresar_dinero_caja_chica(
                sucursal=self.sucursal, monto=Decimal("5.00"), usuario=self.operador,
            )
        self.assertEqual(Gasto.objects.count(), total_gastos)
        self.assertEqual(MovimientoCajaChica.objects.count(), 0)
        self.caja.refresh_from_db()
        self.assertEqual(self.caja.saldo_actual, Decimal("80.00"))
