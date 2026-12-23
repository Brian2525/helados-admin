from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.usuarios.models import EmpresaUsuario

from .models import Empresa, Sucursal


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
