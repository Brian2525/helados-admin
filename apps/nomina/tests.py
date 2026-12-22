from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.sucursales.models import Empresa, Sucursal

from .models import Empleado


class EmpleadoEdicionTests(TestCase):
    def test_editar_empleado_guarda_los_cambios(self):
        usuario = User.objects.create_superuser("admin_empleados", "admin@example.com", "clave")
        empresa = Empresa.objects.create(nombre="Empresa prueba", propietario=usuario)
        sucursal = Sucursal.objects.create(nombre="Sucursal prueba", empresa=empresa)
        empleado = Empleado.objects.create(
            nombre="Nombre anterior", sucursal=sucursal, puesto="Cajero",
            fecha_ingreso=date(2026, 1, 1), salario_periodo=Decimal("100.00"),
        )
        self.client.force_login(usuario)
        formulario = self.client.get(reverse("nomina:empleado_update", args=[empleado.pk]))
        self.assertContains(formulario, 'type="date"')
        self.assertContains(formulario, 'value="2026-01-01"')
        respuesta = self.client.post(reverse("nomina:empleado_update", args=[empleado.pk]), {
            "nombre": "Nombre nuevo", "sucursal": str(sucursal.pk),
            "tipo_nomina": "SEMANA", "puesto": "Cajero",
            "salario_periodo": "100.00", "fecha_ingreso": "2026-01-01", "activo": "on",
        })
        self.assertEqual(respuesta.status_code, 302, getattr(respuesta, "context", None))
        empleado.refresh_from_db()
        self.assertEqual(empleado.nombre, "Nombre nuevo")
