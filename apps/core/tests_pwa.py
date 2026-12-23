import json
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from apps.sucursales.models import Sucursal
from apps.usuarios.models import PerfilUsuario


class InstalacionTests(TestCase):
    def test_manifest_e_iconos(self):
        ruta = Path(finders.find("core/pwa/manifest.webmanifest"))
        manifest = json.loads(ruta.read_text())
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["scope"], "/")
        self.assertEqual(manifest["start_url"], reverse("inicio"))
        iconos = manifest["icons"]
        self.assertTrue({"192x192", "512x512"} <= {i["sizes"] for i in iconos})
        for icono in iconos + [{"src": "apple-touch-icon.png", "sizes": "180x180"}]:
            with Image.open(ruta.parent / icono["src"]) as imagen:
                self.assertEqual(imagen.format, "PNG")
                self.assertEqual(imagen.size, tuple(map(int, icono["sizes"].split("x"))))
                imagen.verify()

    def test_inicio_por_perfil(self):
        respuesta = self.client.get("/", follow=True)
        self.assertTemplateUsed(respuesta, "registration/login.html")
        self.verificar_metadatos(respuesta)

        for permiso, destino in [
            ("ventas", "ventas:pos_nueva_venta"),
            ("administracion", "dashboard:home"),
        ]:
            with self.subTest(permiso=permiso):
                usuario = get_user_model().objects.create_user(username=permiso)
                PerfilUsuario.objects.filter(usuario=usuario).update(**{permiso: True})
                sucursal = Sucursal.objects.create(nombre=permiso)
                sucursal.usuarios.add(usuario)
                self.client.force_login(usuario)
                sesion = self.client.session
                sesion["sucursal_activa_id"] = sucursal.pk
                sesion.save()
                respuesta = self.client.get("/", follow=True)
                self.assertRedirects(respuesta, reverse(destino))
                self.verificar_metadatos(respuesta)
                self.client.logout()

    def verificar_metadatos(self, respuesta):
        manifiesto = (reverse("ventas:pos_manifest")
            if respuesta.wsgi_request.path == reverse("ventas:pos_nueva_venta")
            else "/static/core/pwa/manifest.webmanifest")
        self.assertContains(respuesta, f'rel="manifest" href="{manifiesto}"', count=1)
        self.assertContains(respuesta, 'rel="apple-touch-icon"')
        self.assertContains(respuesta, 'name="apple-mobile-web-app-capable" content="yes"')
