from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.sucursales.models import Empresa, Sucursal
from apps.ventas.models import CorteCaja, Venta


class TicketsPOSTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        owner = User.objects.create_user("owner_tkt")
        cls.empresa_a = Empresa.objects.create(nombre="Helados A", propietario=owner)
        cls.empresa_b = Empresa.objects.create(nombre="Helados B", propietario=owner)
        cls.sucursal_a = Sucursal.objects.create(nombre="Centro", empresa=cls.empresa_a)
        cls.sucursal_b = Sucursal.objects.create(nombre="Norte", empresa=cls.empresa_b)

        cls.vendedor_a = User.objects.create_user("vendedor_tkt_a")
        cls.vendedor_a.perfil.ventas = True
        cls.vendedor_a.perfil.save()
        cls.sucursal_a.usuarios.add(cls.vendedor_a)

        cls.vendedor_b = User.objects.create_user("vendedor_tkt_b")
        cls.vendedor_b.perfil.ventas = True
        cls.vendedor_b.perfil.save()
        cls.sucursal_b.usuarios.add(cls.vendedor_b)

        cls.venta_efectivo = Venta.objects.create(
            sucursal=cls.sucursal_a,
            usuario=cls.vendedor_a,
            metodo_pago=Venta.MetodoPago.EFECTIVO,
            subtotal=Decimal("100.00"),
            descuento=Decimal("10.00"),
            total=Decimal("90.00"),
            efectivo=Decimal("90.00"),
            monto_recibido=Decimal("100.00"),
            cambio=Decimal("10.00"),
        )
        cls.venta_tarjeta = Venta.objects.create(
            sucursal=cls.sucursal_a,
            usuario=cls.vendedor_a,
            metodo_pago=Venta.MetodoPago.TARJETA,
            subtotal=Decimal("50.00"),
            total=Decimal("50.00"),
            tarjeta=Decimal("50.00"),
        )
        cls.corte = CorteCaja.objects.create(
            sucursal=cls.sucursal_a,
            fecha=timezone.localdate(),
            responsable=cls.vendedor_a,
            tipo=CorteCaja.Tipo.MANUAL,
            efectivo=Decimal("90.00"),
            tarjeta=Decimal("50.00"),
            fondo_cambio=Decimal("500.00"),
            efectivo_contado=Decimal("590.00"),
        )

    def test_ticket_venta_html_y_json_y_abrir_cajon(self):
        self.client.force_login(self.vendedor_a)

        resp_html = self.client.get(reverse("ventas:pos_ticket_venta", args=[self.venta_efectivo.pk]))
        self.assertContains(resp_html, "Helados A")
        self.assertContains(resp_html, "$90.00")
        self.assertContains(resp_html, "80mm")

        resp_58 = self.client.get(reverse("ventas:pos_ticket_venta", args=[self.venta_efectivo.pk]) + "?ancho=58")
        self.assertContains(resp_58, "58mm")

        data_ef = self.client.get(reverse("ventas:pos_ticket_venta_json", args=[self.venta_efectivo.pk])).json()
        self.assertTrue(data_ef["abrir_cajon"])
        self.assertEqual(data_ef["total"], "90.00")
        self.assertEqual(data_ef["descuento"], "10.00")

        data_tj = self.client.get(reverse("ventas:pos_ticket_venta_json", args=[self.venta_tarjeta.pk])).json()
        self.assertFalse(data_tj["abrir_cajon"])

    def test_ticket_corte_html_y_json(self):
        self.client.force_login(self.vendedor_a)

        resp = self.client.get(reverse("ventas:pos_ticket_corte", args=[self.corte.pk]))
        self.assertContains(resp, "CORTE DE CAJA")
        self.assertContains(resp, "$590.00")

        data = self.client.get(reverse("ventas:pos_ticket_corte_json", args=[self.corte.pk])).json()
        self.assertEqual(data["tipo"], "corte_caja")
        self.assertTrue(data["abrir_cajon"])
        self.assertEqual(data["efectivo_esperado"], "590.00")
        self.assertEqual(data["diferencia"], "0.00")
        self.assertEqual(data["retiro_estimado"], "90.00")

    def test_aislamiento_entre_empresas(self):
        self.client.force_login(self.vendedor_b)
        self.assertEqual(self.client.get(reverse("ventas:pos_ticket_venta", args=[self.venta_efectivo.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("ventas:pos_ticket_venta_json", args=[self.venta_efectivo.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("ventas:pos_ticket_corte", args=[self.corte.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("ventas:pos_ticket_corte_json", args=[self.corte.pk])).status_code, 404)
