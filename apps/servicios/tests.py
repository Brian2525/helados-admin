from datetime import date
from decimal import Decimal

from django.test import TestCase

from apps.gastos.models import CategoriaGasto
from apps.sucursales.models import Sucursal

from .forms import PagoServicioForm, ServicioRecurrenteForm
from .models import ServicioRecurrente


class ServicioRecurrenteFormTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.sucursal = Sucursal.objects.create(nombre="Centro")
        cls.categoria = CategoriaGasto.objects.create(nombre="Servicios")

    def datos_servicio(self, **cambios):
        return {
            "sucursal": self.sucursal.pk,
            "categoria": self.categoria.pk,
            "nombre": "Agua",
            "monto_estimado": "300.00",
            "dia_pago": 31,
            "intervalo_meses": 2,
            "fecha_primer_vencimiento": "2026-12-31",
            "activo": True,
            **cambios,
        }

    def test_bimestral_elige_meses_y_ajusta_el_dia_en_febrero(self):
        form = ServicioRecurrenteForm(data=self.datos_servicio())
        self.assertTrue(form.is_valid(), form.errors)
        servicio = form.save()
        self.assertIsNone(servicio.vencimiento_en_mes(2026, 10))
        self.assertIsNone(servicio.vencimiento_en_mes(2027, 1))
        self.assertEqual(servicio.vencimiento_en_mes(2027, 2), date(2027, 2, 28))
        self.assertEqual(servicio.vencimiento_en_mes(2027, 8), date(2027, 8, 31))

    def test_fecha_inicial_es_obligatoria_para_bimestral_y_opcional_para_mensual(self):
        sin_fecha = ServicioRecurrenteForm(data=self.datos_servicio(fecha_primer_vencimiento=""))
        self.assertFalse(sin_fecha.is_valid())
        self.assertIn("fecha_primer_vencimiento", sin_fecha.errors)

        mensual = ServicioRecurrenteForm(data=self.datos_servicio(
            intervalo_meses=ServicioRecurrente.Frecuencia.MENSUAL, fecha_primer_vencimiento="",
        ))
        self.assertTrue(mensual.is_valid(), mensual.errors)
        self.assertEqual(mensual.save().vencimiento_en_mes(2028, 2), date(2028, 2, 29))

    def test_pago_atrasado_se_asocia_al_vencimiento_y_el_gasto_a_la_fecha_real(self):
        servicio = ServicioRecurrente.objects.create(
            sucursal=self.sucursal, categoria=self.categoria, nombre="Agua",
            monto_estimado=Decimal("300.00"), dia_pago=31, intervalo_meses=2,
            fecha_primer_vencimiento=date(2026, 12, 31),
        )
        datos = {"servicio": servicio.pk, "fecha_pago": "2027-03-05", "monto": "310.00"}

        for vencimiento_invalido in ("", "2027-03-31"):
            form = PagoServicioForm(data={**datos, "fecha_vencimiento": vencimiento_invalido})
            self.assertFalse(form.is_valid())
            self.assertIn("fecha_vencimiento", form.errors)

        form = PagoServicioForm(data={**datos, "fecha_vencimiento": "2027-02-28"})
        self.assertTrue(form.is_valid(), form.errors)
        pago = form.save()
        self.assertEqual(pago.fecha_vencimiento, date(2027, 2, 28))
        self.assertEqual(pago.gasto.fecha, date(2027, 3, 5))
        self.assertEqual(pago.gasto.sucursal, self.sucursal)
