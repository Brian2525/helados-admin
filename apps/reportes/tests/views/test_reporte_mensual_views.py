from decimal import Decimal
from datetime import date
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.core.exceptions import PermissionDenied

from apps.gastos.models import CategoriaGasto, Gasto
from apps.nomina.models import Empleado, Nomina, PagoNomina
from apps.reportes.models import ReporteMensual
from apps.reportes.services.mensual import DEFAULT_SCHEMA_VERSION
from apps.reportes.services.permisos import resolver_alcance_reporte
from apps.sucursales.models import Sucursal
from apps.ventas.models import VentaDiaria


class ReporteMensualViewsTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="123456"
        )

        self.owner = User.objects.create_user(
            username="owner",
            password="123456"
        )

        self.sucursal = Sucursal.objects.create(
            propietario=self.user,
            nombre="Sucursal Centro",
            activa=True,
        )

        self.cat_renta = CategoriaGasto.objects.create(nombre="Renta")
        self.cat_nomina = CategoriaGasto.objects.get(codigo_sistema=CategoriaGasto.CODIGO_NOMINA)

        VentaDiaria.objects.create(
            sucursal=self.sucursal,
            usuario=self.user,
            fecha=date(2026, 8, 5),
            efectivo=Decimal("700.00"),
            tarjeta=Decimal("300.00"),
        )

        Gasto.objects.create(
            sucursal=self.sucursal,
            fecha=date(2026, 8, 10),
            categoria=self.cat_renta,
            monto=Decimal("400.00"),
        )

        empleado = Empleado.objects.create(
            nombre="Ana",
            sucursal=self.sucursal,
            puesto="Cajera",
            fecha_ingreso=date(2026, 1, 1),
            tipo_nomina="SEMANA",
            salario_periodo=Decimal("1000.00"),
        )

        nomina = Nomina.objects.create(
            empleado=empleado,
            fecha_inicio=date(2026, 8, 1),
            fecha_fin=date(2026, 8, 7),
            fecha_vencimiento=date(2026, 8, 8),
            monto=Decimal("1000.00"),
            estado="pagada",
        )

        PagoNomina.objects.create(
            nomina=nomina,
            fecha_pago=date(2026, 8, 8),
            monto=Decimal("1000.00"),
        )

        self.client.login(
            username="admin",
            password="123456"
        )

    def test_generar_reporte_mensual_view(self):
        url = reverse("reportes:reporte_mensual_generar")

        response = self.client.post(
            url,
            data={
                "anio": 2026,
                "mes": 8,
                "tipo_periodo": "mensual",
            },
            follow=False,
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(ReporteMensual.objects.count(), 1)

        reporte = ReporteMensual.objects.first()
        self.assertEqual(reporte.propietario, self.user)
        self.assertIsNone(reporte.sucursal)
        self.assertEqual(reporte.schema_version, DEFAULT_SCHEMA_VERSION)
        self.assertEqual(reporte.datos["ventas"]["actual"]["total"], "1000.00")

    def test_generar_bimestral_desde_formulario(self):
        url = reverse("reportes:reporte_mensual_generar")
        response = self.client.post(url, data={
            "tipo_periodo": "bimestral", "anio": 2026, "mes": 7,
            "sucursal": self.sucursal.pk,
        })
        self.assertEqual(response.status_code, 302)
        reporte = ReporteMensual.objects.get(tipo_periodo="bimestral")
        self.assertEqual(reporte.datos["periodo"]["inicio"], "2026-07-01")
        self.assertEqual(reporte.datos["periodo"]["fin"], "2026-08-31")
        self.assertEqual(reporte.datos["ventas"]["actual"]["total"], "1000.00")
        self.assertContains(self.client.get(reverse("reportes:reporte_mensual_list")),
                            "Bimestre 4 de 2026")

    def test_ver_json_reporte_mensual_view(self):
        reporte = ReporteMensual.objects.create(
            propietario=self.user,
            sucursal=None,
            anio=2026,
            mes=8,
            schema_version=1,
            datos={
                "schema_version": 1,
                "tipo": "reporte_mensual",
                "ventas": {"actual": {"total": "1000.00"}},
            },
        )

        url = reverse(
            "reportes:reporte_mensual_json",
            kwargs={"pk": reporte.pk},
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertContains(response, '"schema_version": 1')
        self.assertContains(response, '"tipo": "reporte_mensual"')

    def test_detalle_muestra_resultado_y_respeta_acceso(self):
        reporte = ReporteMensual.objects.create(
            propietario=self.user, sucursal=self.sucursal, anio=2026, mes=8,
            datos={"rentabilidad": {
                "ventas_netas": "1000.00", "costo_consumo_estimado": "200.00",
                "margen_bruto_estimado": "800.00", "gastos_operativos_pagados": "400.00",
                "resultado_operativo_estimado": "400.00", "parcial": False,
            }},
        )
        url = reverse("reportes:reporte_mensual_detalle", kwargs={"pk": reporte.pk})
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Rentabilidad operativa estimada")
        self.assertContains(respuesta, "400.00")
        otro = User.objects.create_user(username="sin_acceso", password="123456")
        self.client.force_login(otro)
        self.assertNotEqual(self.client.get(url).status_code, 200)

    def test_superusuario_no_ve_ni_genera_reportes_ajenos(self):
        sucursal_ajena = Sucursal.objects.create(propietario=self.owner, nombre="Ajena")
        reporte_ajeno = ReporteMensual.objects.create(
            propietario=self.owner, sucursal=sucursal_ajena, anio=2026, mes=8, datos={},
        )
        self.assertNotContains(self.client.get(reverse("reportes:reporte_mensual_list")), "Ajena")
        for nombre in ("reporte_mensual_detalle", "reporte_mensual_json"):
            url = reverse(f"reportes:{nombre}", kwargs={"pk": reporte_ajeno.pk})
            self.assertEqual(self.client.get(url).status_code, 404)
        url = reverse("reportes:reporte_mensual_regenerar", kwargs={"pk": reporte_ajeno.pk})
        self.assertEqual(self.client.post(url).status_code, 404)
        with self.assertRaises(PermissionDenied):
            resolver_alcance_reporte(usuario=self.user, sucursal_id=sucursal_ajena.pk)
        with self.assertRaises(PermissionDenied):
            resolver_alcance_reporte(usuario=self.user, propietario_id=self.owner.pk)

    def test_detalle_explica_alertas_y_json_conserva_codigos(self):
        reporte = ReporteMensual.objects.create(
            propietario=self.user, sucursal=self.sucursal, anio=2026, mes=8,
            datos={"rentabilidad": {
                "parcial": True,
                "evidencias": ["costos_sin_capturar", "ventas_sin_conciliar"],
                "ventas_netas": "100.00", "costo_consumo_estimado": "0.00",
                "margen_bruto_estimado": "100.00", "gastos_operativos_pagados": "0.00",
                "resultado_operativo_estimado": "100.00",
            }},
        )
        detalle = self.client.get(reverse("reportes:reporte_mensual_detalle", kwargs={"pk": reporte.pk}))
        self.assertContains(detalle, "Hay insumos consumidos sin precio de compra registrado")
        self.assertContains(detalle, "Hay diferencias entre ventas, cortes o cierres")
        self.assertNotContains(detalle, "costos_sin_capturar")
        json = self.client.get(reverse("reportes:reporte_mensual_json", kwargs={"pk": reporte.pk}))
        self.assertContains(json, "costos_sin_capturar")
        self.assertContains(json, "ventas_sin_conciliar")

    def test_formulario_tiene_periodo_actual_y_no_pide_propietario(self):
        with patch("apps.reportes.forms.timezone.localdate", return_value=date(2026, 12, 15)):
            response = self.client.get(reverse("reportes:reporte_mensual_generar"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="propietario"')
        self.assertContains(response, '<option value="2026" selected>2026</option>', html=True)
        self.assertContains(response, '<option value="12" selected>Diciembre</option>', html=True)

    def test_regenerar_reporte_mensual_view_actualiza_mismo_registro(self):
        reporte = ReporteMensual.objects.create(
            propietario=self.user,
            sucursal=None,
            anio=2026,
            mes=8,
            schema_version=1,
            datos={"schema_version": 1},
        )

        Gasto.objects.create(
            sucursal=self.sucursal,
            fecha=date(2026, 8, 20),
            categoria=self.cat_renta,
            monto=Decimal("100.00"),
        )

        url = reverse(
            "reportes:reporte_mensual_regenerar",
            kwargs={"pk": reporte.pk},
        )

        response = self.client.post(url, follow=False)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(ReporteMensual.objects.count(), 1)

        reporte.refresh_from_db()
        self.assertEqual(reporte.id, reporte.pk)
        self.assertEqual(reporte.schema_version, DEFAULT_SCHEMA_VERSION)
        self.assertEqual(
            reporte.datos["gastos"]["actual"]["total_registrado"],
            "500.00",
        )

    def test_list_view_muestra_reportes(self):
        ReporteMensual.objects.create(
            propietario=self.user,
            sucursal=None,
            anio=2026,
            mes=8,
            schema_version=1,
            datos={"schema_version": 1},
        )

        url = reverse("reportes:reporte_mensual_list")
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Reportes mensuales")
        self.assertContains(response, "Todas mis sucursales")
        self.assertContains(response, "Generar nuevo reporte")
        self.assertContains(response, "Ver reporte")
        self.assertNotContains(response, '<form method="get">')

    def test_list_view_filtra_por_anio_y_mes(self):
        ReporteMensual.objects.create(
            propietario=self.user,
            sucursal=None,
            anio=2026,
            mes=8,
            schema_version=1,
            datos={"schema_version": 1},
        )

        ReporteMensual.objects.create(
            propietario=self.user,
            sucursal=None,
            anio=2025,
            mes=7,
            schema_version=1,
            datos={"schema_version": 1},
        )

        url = reverse("reportes:reporte_mensual_list")
        response = self.client.get(
            url,
            data={
                "anio": 2026,
                "mes": 8,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "2026")
        self.assertContains(response, "8/2026")
        self.assertNotContains(response, "7/2025")


    def test_regenerar_reporte_no_permite_get(self):
        reporte = ReporteMensual.objects.create(
            propietario=self.user,
            sucursal=None,
            anio=2026,
            mes=8,
            schema_version=1,
            datos={"schema_version": 1},
        )

        url = reverse(
            "reportes:reporte_mensual_regenerar",
            kwargs={"pk": reporte.pk},
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 405)
