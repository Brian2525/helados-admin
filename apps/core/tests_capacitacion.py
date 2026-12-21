from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.usuarios.models import PerfilUsuario
from apps.sucursales.models import Sucursal
from apps.core.models import GuiaCapacitacion


class CapacitacionTests(TestCase):
    def setUp(self):
        self.vendedor = get_user_model().objects.create_user(username="vendedor_cap")
        PerfilUsuario.objects.filter(usuario=self.vendedor).update(ventas=True)
        self.gastos = get_user_model().objects.create_user(username="gastos_cap")
        PerfilUsuario.objects.filter(usuario=self.gastos).update(gastos=True)
        self.administrador = get_user_model().objects.create_user(username="admin_cap")
        PerfilUsuario.objects.filter(usuario=self.administrador).update(administracion=True)
        self.sin_perfil = get_user_model().objects.create_user(username="sin_perfil_cap")
        PerfilUsuario.objects.filter(usuario=self.sin_perfil).delete()
        self.url = reverse("capacitacion")

    def test_panel_y_navegacion_respetan_perfil(self):
        self.client.force_login(self.vendedor)
        sucursal = Sucursal.objects.create(nombre="Sucursal capacitación")
        sucursal.usuarios.add(self.vendedor)
        sesion = self.client.session
        sesion["sucursal_activa_id"] = sucursal.pk
        sesion.save()
        self.assertNotContains(self.client.get(reverse("ventas:pos_nueva_venta")), 'href="/capacitacion/"')
        mas = self.client.get(reverse("ventas:pos_mas"))
        self.assertContains(mas, 'href="/capacitacion/"')
        html = mas.content.decode()
        self.assertGreater(html.index("Capacitación"), html.index("Sucursal y usuario"))
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, "Software: registrar ventas, cobrar y hacer el cierre")
        self.assertContains(respuesta, "Regresar al POS")
        self.assertNotContains(respuesta, 'href="/capacitacion/"')
        self.assertContains(respuesta, reverse("capacitacion_guia", args=["software"]))
        self.assertContains(respuesta, "<iframe")
        self.assertRedirects(self.client.get(reverse("inicio")), reverse("ventas:pos_nueva_venta"), fetch_redirect_response=False)

        self.client.force_login(self.gastos)
        self.assertContains(self.client.get(self.url), "Todavía no hay guías para tu perfil")
        self.assertNotContains(self.client.get(self.url), "Administrar guías")
        self.client.force_login(self.administrador)
        self.assertNotContains(self.client.get(self.url), "Administrar guías")
        superadmin = get_user_model().objects.create_superuser(username="superadmin_cap")
        self.client.force_login(superadmin)
        self.assertContains(self.client.get(self.url), "Administrar guías")
        self.client.force_login(self.sin_perfil)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_recurso_se_limita_al_perfil_y_a_archivos_existentes(self):
        with TemporaryDirectory() as directorio:
            carpeta = Path(directorio) / "docs" / "capacitacion"
            carpeta.mkdir(parents=True)
            (carpeta / "manual_ventas.pdf").write_bytes(b"%PDF-1.4 prueba")
            with override_settings(BASE_DIR=Path(directorio)):
                self.client.force_login(self.vendedor)
                respuesta = self.client.get(self.url)
                self.assertContains(respuesta, "Software: registrar ventas, cobrar y hacer el cierre")
                ruta = reverse("capacitacion_guia", args=["software"])
                archivo = self.client.get(ruta)
                self.assertEqual(archivo.status_code, 200)
                self.assertEqual(archivo["Content-Type"], "application/pdf")
                self.assertEqual(archivo["Content-Disposition"], "inline")
                self.assertEqual(archivo["X-Frame-Options"], "SAMEORIGIN")
                self.assertEqual(b"".join(archivo.streaming_content), b"%PDF-1.4 prueba")
                self.assertEqual(self.client.get(reverse("capacitacion_guia", args=["cobrar"])).status_code, 404)

                self.client.force_login(self.gastos)
                self.assertNotContains(self.client.get(self.url), "Software: registrar ventas")
                self.assertEqual(self.client.get(ruta).status_code, 404)

    def test_admin_puede_sustituir_pdf_y_se_rechaza_otro_archivo(self):
        with TemporaryDirectory() as directorio:
            campo = GuiaCapacitacion._meta.get_field("archivo")
            almacenamiento_original = campo.storage
            campo.storage = FileSystemStorage(location=directorio, base_url=None)
            try:
                invalida = GuiaCapacitacion(
                    tema="software",
                    archivo=SimpleUploadedFile("falso.pdf", b"no es PDF"),
                )
                with self.assertRaises(ValidationError):
                    invalida.full_clean()

                guia = GuiaCapacitacion(
                    tema="software",
                    archivo=SimpleUploadedFile("actualizado.pdf", b"%PDF-1.4 actualizado"),
                )
                guia.full_clean()
                guia.save()
                self.client.force_login(self.vendedor)
                archivo = self.client.get(reverse("capacitacion_guia", args=["software"]))
                self.assertEqual(b"".join(archivo.streaming_content), b"%PDF-1.4 actualizado")
            finally:
                campo.storage = almacenamiento_original
