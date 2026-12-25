from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.usuarios.models import EmpresaUsuario

from .models import Empresa, Sucursal
from .acceso import sucursales_operativas


class TipoSucursalTests(TestCase):
    def test_filtro_operativo_conserva_empresa_y_permisos_del_queryset(self):
        usuario = User.objects.create_user("tipo_usuario")
        otra = User.objects.create_user("tipo_otra")
        empresa = Empresa.objects.create(nombre="Empresa tipo", propietario=usuario)
        ajena = Empresa.objects.create(nombre="Ajena tipo", propietario=otra)
        operativa = Sucursal.objects.create(nombre="Operativa", empresa=empresa)
        Sucursal.objects.create(nombre="Admin", empresa=empresa, tipo=Sucursal.Tipo.ADMINISTRATIVA)
        Sucursal.objects.create(nombre="Inactiva", empresa=empresa, activa=False)
        Sucursal.objects.create(nombre="Ajena", empresa=ajena)

        self.assertEqual(operativa.tipo, Sucursal.Tipo.OPERATIVA)
        self.assertEqual(
            list(sucursales_operativas(Sucursal.objects.filter(empresa=empresa))),
            [operativa],
        )


class SelectorEmpresaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.propietario = User.objects.create_user("propietario")
        cls.operador = User.objects.create_user("operador")
        cls.norte = Empresa.objects.create(nombre="Empresa Norte", propietario=cls.propietario)
        cls.centro = Empresa.objects.create(nombre="Empresa Centro", propietario=cls.propietario)
        cls.sucursal_norte = Sucursal.objects.create(nombre="Sucursal Norte", empresa=cls.norte)
        cls.sucursal_centro = Sucursal.objects.create(nombre="Sucursal Centro", empresa=cls.centro)
        cls.membresia = EmpresaUsuario.objects.create(
            empresa=cls.norte, usuario=cls.operador, rol=EmpresaUsuario.Rol.OPERADOR
        )
        cls.sucursal_norte.usuarios.add(cls.operador)

    def test_ver_dashboard_cambia_empresa_y_abre_dashboard(self):
        self.client.force_login(self.propietario)
        sesion = self.client.session
        sesion["empresa_activa_id"] = self.norte.pk
        sesion["sucursal_activa_id"] = self.sucursal_norte.pk
        sesion.save()

        lista = self.client.get(reverse("sucursales:empresas"))
        self.assertContains(lista, "Ver dashboard", count=2)
        self.assertContains(lista, "Empresa activa", count=1)
        self.assertContains(lista, "<table")
        self.assertContains(lista, 'value="dashboard"', count=2)
        respuesta = self.client.post(
            reverse("sucursales:cambiar_empresa"),
            {"empresa": self.centro.pk, "origen": "dashboard"},
        )
        self.assertRedirects(respuesta, reverse("dashboard:home"), fetch_redirect_response=False)
        self.assertEqual(self.client.session["empresa_activa_id"], self.centro.pk)
        self.assertNotIn("sucursal_activa_id", self.client.session)

    def test_cambiar_empresa_pide_confirmacion_si_hay_venta(self):
        self.client.force_login(self.propietario)
        sesion = self.client.session
        sesion["empresa_activa_id"] = self.norte.pk
        sesion["sucursal_activa_id"] = self.sucursal_norte.pk
        sesion["pos_venta"] = {"sucursal_id": self.sucursal_norte.pk, "items": []}
        sesion.save()

        cambiar = reverse("sucursales:cambiar_empresa")
        datos = {"empresa": self.centro.pk, "origen": "pos"}
        respuesta = self.client.post(cambiar, datos)
        self.assertTemplateUsed(respuesta, "sucursales/confirmar_empresa.html")
        self.assertEqual(self.client.session["sucursal_activa_id"], self.sucursal_norte.pk)
        self.assertIn("pos_venta", self.client.session)

        respuesta = self.client.post(cambiar, {**datos, "descartar_venta": "1"}, follow=True)
        self.assertContains(respuesta, "Sucursal Centro")
        self.assertNotContains(respuesta, "Sucursal Norte")
        self.assertEqual(self.client.session["empresa_activa_id"], self.centro.pk)
        self.assertNotIn("sucursal_activa_id", self.client.session)
        self.assertNotIn("pos_venta", self.client.session)

    def test_operador_ve_sus_sucursales_y_no_puede_elegir_otra_empresa(self):
        self.client.force_login(self.operador)
        Sucursal.objects.create(nombre="Sucursal no asignada", empresa=self.norte)
        cambiar = reverse("sucursales:cambiar_empresa")
        respuesta = self.client.post(cambiar, {"empresa": self.centro.pk, "origen": "pos"})
        self.assertEqual(respuesta.status_code, 404)

        respuesta = self.client.post(cambiar, {"empresa": self.norte.pk, "origen": "pos"}, follow=True)
        self.assertContains(respuesta, "Sucursal Norte")
        self.assertNotContains(respuesta, "Sucursal no asignada")
        self.assertNotContains(respuesta, "Empresa Centro")

        self.membresia.delete()
        self.sucursal_norte.usuarios.remove(self.operador)
        respuesta = self.client.get(reverse("sucursales:seleccionar_sucursal"))
        self.assertNotContains(respuesta, "Sucursal Norte")

    def test_vendedor_sin_membresia_puede_usar_sus_sucursales_activas_asignadas(self):
        self.membresia.delete()
        self.sucursal_centro.usuarios.add(self.operador)
        inactiva = Sucursal.objects.create(nombre="Sucursal Inactiva", empresa=self.norte, activa=False)
        inactiva.usuarios.add(self.operador)
        Sucursal.objects.create(nombre="Sucursal no asignada", empresa=self.norte)
        self.client.force_login(self.operador)
        seleccionar = reverse("sucursales:seleccionar_sucursal")

        respuesta = self.client.get(seleccionar)
        self.assertContains(respuesta, "Sucursal Norte")
        self.assertContains(respuesta, "Sucursal Centro")
        self.assertNotContains(respuesta, "Sucursal Inactiva")
        self.assertNotContains(respuesta, "Sucursal no asignada")

        respuesta = self.client.post(seleccionar, {"sucursal": self.sucursal_norte.pk})
        self.assertRedirects(respuesta, reverse("ventas:pos_nueva_venta"), fetch_redirect_response=False)
        self.assertEqual(self.client.session["sucursal_activa_id"], self.sucursal_norte.pk)
        self.assertEqual(self.client.session["empresa_activa_id"], self.norte.pk)
        self.assertEqual(self.client.get(reverse("sucursales:list")).status_code, 403)

        respuesta = self.client.post(
            reverse("sucursales:cambiar_empresa"), {"empresa": self.centro.pk, "origen": "pos"}, follow=True
        )
        self.assertContains(respuesta, "Sucursal Centro")
        self.assertNotContains(respuesta, "Sucursal Norte")

    def test_usuario_con_una_sola_empresa_muestra_su_empresa_sin_selector(self):
        self.client.force_login(self.operador)
        respuesta = self.client.get(reverse("sucursales:seleccionar_sucursal"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["empresa_activa"], self.norte)
        self.assertFalse(respuesta.context["puede_cambiar_empresa"])
        self.assertContains(respuesta, "Empresa Norte")
        self.assertNotContains(respuesta, 'id="selector-empresa"')
        self.assertNotContains(respuesta, "Seleccionar empresa")

    def test_usuario_con_varias_empresas_si_ve_selector(self):
        self.client.force_login(self.propietario)
        respuesta = self.client.get(reverse("sucursales:empresas"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIsNone(respuesta.context["empresa_activa"])
        self.assertTrue(respuesta.context["puede_cambiar_empresa"])
        self.assertContains(respuesta, 'id="selector-empresa"')
        self.assertContains(respuesta, "Seleccionar empresa")

    def test_usuario_con_una_empresa_y_sucursal_sin_empresa_si_puede_elegir(self):
        sucursal_huerfana = Sucursal.objects.create(nombre="Sucursal Libre", empresa=None)
        sucursal_huerfana.usuarios.add(self.operador)
        self.client.force_login(self.operador)

        respuesta = self.client.get(reverse("sucursales:seleccionar_sucursal"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIsNone(respuesta.context["empresa_activa"])
        self.assertTrue(respuesta.context["puede_cambiar_empresa"])
        self.assertContains(respuesta, 'id="selector-empresa"')
        self.assertContains(respuesta, "Empresa Norte")
        self.assertContains(respuesta, "Sucursales sin empresa")


class AdministracionEstructuraTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.finanzas = User.objects.create_user("solo_finanzas_estructura")
        cls.finanzas.perfil.finanzas = True
        cls.finanzas.perfil.save(update_fields=["finanzas"])
        cls.administrador = User.objects.create_user("administrador_estructura")
        cls.administrador.perfil.administracion = True
        cls.administrador.perfil.save(update_fields=["administracion"])
        cls.admin_empresa = User.objects.create_user("admin_empresa_estructura")
        cls.superusuario = User.objects.create_superuser("super_estructura", "super_estructura@example.com", "clave")
        cls.empresa_finanzas = Empresa.objects.create(nombre="Empresa previa finanzas", propietario=cls.finanzas)
        cls.empresa_admin = Empresa.objects.create(nombre="Empresa administrada", propietario=cls.administrador)
        EmpresaUsuario.objects.create(
            empresa=cls.empresa_admin, usuario=cls.admin_empresa, rol=EmpresaUsuario.Rol.ADMINISTRADOR,
        )

    def activar_empresa(self, usuario, empresa):
        self.client.force_login(usuario)
        sesion = self.client.session
        sesion["empresa_activa_id"] = empresa.pk
        sesion.save()

    def test_finanzas_no_crea_empresa_ni_sucursal_aunque_sea_propietario(self):
        self.activar_empresa(self.finanzas, self.empresa_finanzas)
        lista = self.client.get(reverse("sucursales:empresas"))
        self.assertNotContains(lista, "Nueva empresa")
        administracion = next((item for item in lista.context["sidebar_menu"] if item["titulo"] == "Administración"), None)
        self.assertFalse(administracion and any(
            opcion["titulo"] in ("Empresas", "Sucursales") for opcion in administracion["submenu"]
        ))
        empresas = Empresa.objects.count()
        sucursales = Sucursal.objects.count()
        for url, datos in (
            (reverse("sucursales:empresa_create"), {"nombre": "Empresa indebida"}),
            (reverse("sucursales:create"), {"nombre": "Sucursal indebida"}),
        ):
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.post(url, datos).status_code, 403)
        self.assertEqual(Empresa.objects.count(), empresas)
        self.assertEqual(Sucursal.objects.count(), sucursales)

    def test_administrador_puede_crear_empresa_y_administrar_sucursales(self):
        self.activar_empresa(self.administrador, self.empresa_admin)
        lista = self.client.get(reverse("sucursales:empresas"))
        self.assertContains(lista, "Nueva empresa")
        administracion = next(item for item in lista.context["sidebar_menu"] if item["titulo"] == "Administración")
        self.assertIn("Empresas", [opcion["titulo"] for opcion in administracion["submenu"]])
        self.assertEqual(self.client.get(reverse("sucursales:empresa_create")).status_code, 200)
        self.assertEqual(self.client.post(reverse("sucursales:empresa_create"), {
            "nombre": "Empresa autorizada",
        }).status_code, 302)
        self.assertTrue(Empresa.objects.filter(nombre="Empresa autorizada").exists())
        self.assertEqual(self.client.get(reverse("sucursales:create")).status_code, 200)

    def test_alta_sucursal_muestra_tipo_requerido_y_error_en_consola(self):
        self.activar_empresa(self.administrador, self.empresa_admin)
        respuesta = self.client.post(reverse("sucursales:create"), {"nombre": "Nueva sucursal"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("tipo", respuesta.context["form"].errors)
        self.assertContains(respuesta, "No se pudo guardar la sucursal")
        self.assertContains(respuesta, 'name="tipo"')
        self.assertContains(respuesta, 'id="sucursal-form-errors"')
        self.assertContains(respuesta, "console.error")
        self.assertFalse(Sucursal.objects.filter(nombre="Nueva sucursal").exists())

    def test_alta_sucursal_con_tipo_se_guarda_en_empresa_activa(self):
        self.activar_empresa(self.administrador, self.empresa_admin)
        respuesta = self.client.post(reverse("sucursales:create"), {
            "nombre": "Nueva sucursal", "tipo": Sucursal.Tipo.OPERATIVA, "activa": "on",
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(Sucursal.objects.filter(
            nombre="Nueva sucursal", empresa=self.empresa_admin,
            tipo=Sucursal.Tipo.OPERATIVA,
        ).exists())

    def test_administrador_de_empresa_puede_gestionar_solo_su_empresa(self):
        self.activar_empresa(self.admin_empresa, self.empresa_admin)
        lista = self.client.get(reverse("sucursales:empresas"))
        administracion = next(item for item in lista.context["sidebar_menu"] if item["titulo"] == "Administración")
        self.assertIn("Empresas", [opcion["titulo"] for opcion in administracion["submenu"]])
        self.assertEqual(self.client.get(reverse("sucursales:create")).status_code, 200)
        self.assertEqual(self.client.get(reverse("sucursales:empresa_create")).status_code, 403)
        self.activar_empresa(self.admin_empresa, self.empresa_finanzas)
        self.assertEqual(self.client.get(reverse("sucursales:create")).status_code, 403)

    def test_superusuario_conserva_acceso(self):
        self.activar_empresa(self.superusuario, self.empresa_admin)
        self.assertEqual(self.client.get(reverse("sucursales:empresa_create")).status_code, 200)
        self.assertEqual(self.client.get(reverse("sucursales:create")).status_code, 200)
