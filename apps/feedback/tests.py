from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from apps.feedback.models import Feedback
from apps.feedback.forms import FeedbackForm
from apps.sucursales.models import Sucursal


class ReporteProblemaPOSTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser(username="reporte_prueba")
        sucursal = Sucursal.objects.create(nombre="Centro")
        self.client.force_login(self.usuario)
        sesion = self.client.session
        sesion["sucursal_activa_id"] = sucursal.pk
        sesion.save()

    def test_mas_muestra_formulario_y_script(self):
        respuesta = self.client.get(reverse("ventas:pos_mas"))
        self.assertContains(respuesta, "Reportar problema")
        self.assertContains(respuesta, 'id="feedback-form"')
        self.assertContains(respuesta, reverse("feedback:crear"))
        self.assertContains(respuesta, "window.abrirFeedback = function")
        self.assertContains(respuesta, "form.addEventListener(\"submit\"")
        self.assertContains(respuesta, 'id="feedback-confirmacion"')
        self.assertContains(respuesta, "Tu reporte se envió correctamente.")
        self.assertNotContains(respuesta, 'name="captura"')
        self.assertNotIn("captura", FeedbackForm().fields)
        self.assertTrue(Feedback._meta.get_field("captura").blank)
        self.assertTrue(Feedback._meta.get_field("captura").null)
        nueva_venta = self.client.get(reverse("ventas:pos_nueva_venta"))
        self.assertContains(nueva_venta, 'id="atajos-pos"')
        self.assertContains(nueva_venta, "Reportar problema")
        self.assertContains(nueva_venta, 'id="feedback-form"')
        self.assertContains(nueva_venta, reverse("inventario:recepcion_list"))
        self.assertContains(nueva_venta, reverse("ventas:cierre_diario_flow"))
        self.assertContains(nueva_venta, reverse("gastos:caja_chica"))

    def test_envio_crea_reporte_y_error_permite_reintentar(self):
        url = reverse("feedback:crear")
        invalido = self.client.post(url, {"descripcion": ""})
        self.assertEqual(invalido.status_code, 400)
        self.assertFalse(invalido.json()["success"])
        self.assertEqual(Feedback.objects.count(), 0)

        valido = self.client.post(url, {
            "descripcion": "No puedo cerrar la caja",
            "url": "http://testserver/ventas/pos/mas/",
            "pagina": "Más opciones",
        })
        self.assertEqual(valido.status_code, 200)
        self.assertTrue(valido.json()["success"])
        reporte = Feedback.objects.get()
        self.assertEqual(reporte.usuario, self.usuario)
        self.assertEqual(reporte.descripcion, "No puedo cerrar la caja")
        self.assertFalse(reporte.captura)

    def test_archivo_enviado_manualmente_no_se_guarda(self):
        respuesta = self.client.post(reverse("feedback:crear"), {
            "descripcion": "Problema de prueba",
            "captura": SimpleUploadedFile("captura.png", b"archivo", content_type="image/png"),
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Feedback.objects.get().captura)

    def test_endpoint_requiere_sesion(self):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("feedback:crear"), {"descripcion": "Prueba"}).status_code, 302)
