from datetime import date

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from apps.compras.forms import CuentaPorPagarForm
from apps.compras.models import Proveedor
from apps.reportes.services.collectors.gastos import obtener_metricas_gastos
from apps.servicios.forms import ServicioRecurrenteForm
from apps.servicios.models import PagoServicio, ServicioRecurrente
from apps.sucursales.models import Empresa, Sucursal

from .forms import GastoCajaChicaForm, GastoForm
from .models import CategoriaGasto, Gasto


class CatalogosDeGastosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dueno = User.objects.create_user("dueno")
        cls.operador = User.objects.create_user("operador")
        cls.admin = User.objects.create_superuser("plataforma")
        cls.otra_persona = User.objects.create_user("otra_persona")
        cls.empresa = Empresa.objects.create(nombre="Norte", propietario=cls.dueno)
        cls.otra_empresa = Empresa.objects.create(nombre="Sur", propietario=cls.otra_persona)
        cls.sucursal = Sucursal.objects.create(nombre="Centro", empresa=cls.empresa)
        cls.otra_sucursal = Sucursal.objects.create(nombre="Terminal", empresa=cls.otra_empresa)
        cls.anterior = Sucursal.objects.create(nombre="Legado", propietario=cls.operador)
        cls.sucursal.usuarios.add(cls.operador)
        cls.generica = CategoriaGasto.objects.create(nombre="Renta general")
        cls.local = CategoriaGasto.objects.create(nombre="Congeladores", empresa=cls.empresa)
        cls.ajena = CategoriaGasto.objects.create(nombre="Refrigeradores ajenos", empresa=cls.otra_empresa)

    def test_categorias_personalizadas_se_administran_en_la_empresa_activa(self):
        self.client.force_login(self.dueno)
        sesion = self.client.session
        sesion["empresa_activa_id"] = self.empresa.pk
        sesion.save()
        listado = self.client.get(reverse("gastos:categoria_list"))
        self.assertContains(listado, "Renta general")
        self.assertContains(listado, "Congeladores")
        self.assertNotContains(listado, self.ajena.nombre)
        url = reverse("gastos:categoria_create")
        respuesta = self.client.post(url, {"nombre": "Fuera de contexto", "activa": True, "empresa_contexto": self.otra_empresa.pk})
        self.assertContains(respuesta, "Cambió la empresa activa")
        self.assertFalse(CategoriaGasto.objects.filter(nombre="Fuera de contexto").exists())
        self.assertEqual(self.client.post(url, {"nombre": "Café", "activa": True, "empresa": self.otra_empresa.pk}).status_code, 302)
        self.assertEqual(CategoriaGasto.objects.get(nombre="Café").empresa, self.empresa)
        self.assertEqual(self.client.post(url, {"nombre": "CAFÉ", "activa": True}).status_code, 200)
        CategoriaGasto.objects.create(nombre="CAFÉ", empresa=self.otra_empresa)
        self.assertEqual(self.client.get(reverse("gastos:categoria_update", args=[self.ajena.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("gastos:categoria_update", args=[self.generica.pk])).status_code, 404)

        self.client.force_login(self.operador)
        sesion = self.client.session
        sesion["empresa_activa_id"] = self.empresa.pk
        sesion.save()
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_validacion_de_categoria_en_gasto_servicio_cuenta_y_caja(self):
        proveedor = Proveedor.objects.create(nombre="Proveedor de prueba", propietario=self.operador)
        hoy = "2026-12-11"
        for formulario, extras in (
            (GastoForm, {"fecha": hoy, "monto": "20.00", "descripcion": "Prueba"}),
            (ServicioRecurrenteForm, {"nombre": "Agua", "monto_estimado": "20.00", "dia_pago": 15, "intervalo_meses": 1}),
            (CuentaPorPagarForm, {"proveedor": proveedor.pk, "fecha": hoy, "fecha_vencimiento": hoy, "monto_total": "20.00", "descripcion": "Prueba"}),
        ):
            with self.subTest(formulario=formulario.__name__):
                form = formulario(data={"sucursal": self.sucursal.pk, "categoria": self.ajena.pk, **extras})
                self.assertFalse(form.is_valid())
                self.assertIn("categoria", form.errors)
                form = formulario(data={"sucursal": self.anterior.pk, "categoria": self.generica.pk, **extras})
                self.assertTrue(form.is_valid(), form.errors)
        self.assertFalse(GastoCajaChicaForm(data={"categoria": self.ajena.pk, "monto": 10, "descripcion": "Prueba"}, sucursal=self.sucursal).is_valid())

    def test_operador_ve_historial_y_puede_conservar_categoria_inactiva(self):
        hoy = date(2026, 12, 11)
        gasto = Gasto.objects.create(sucursal=self.sucursal, categoria=self.local, monto=20, fecha=hoy, descripcion="Visible histórico")
        Gasto.objects.create(sucursal=self.otra_sucursal, categoria=self.ajena, monto=20, fecha=hoy, descripcion="Privado ajeno")
        self.local.activa = False
        self.local.save(update_fields=["activa"])
        self.client.force_login(self.operador)
        respuesta = self.client.get(reverse("gastos:list"))
        self.assertContains(respuesta, "Visible histórico")
        self.assertNotContains(respuesta, "Privado ajeno")
        self.assertNotContains(respuesta, self.ajena.nombre)
        alta = self.client.get(reverse("gastos:create"))
        self.assertContains(alta, "categorias_por_sucursal.js")
        self.assertNotContains(alta, self.local.nombre)
        self.assertNotContains(alta, self.ajena.nombre)
        self.assertContains(alta, "data-empresa=")
        cambio = self.client.post(reverse("gastos:update", args=[gasto.pk]), {
            "sucursal": self.sucursal.pk, "categoria": self.local.pk, "fecha": hoy.isoformat(),
            "monto": "23.00", "descripcion": "Cambio histórico permitido",
        })
        self.assertEqual(cambio.status_code, 302)
        gasto.refresh_from_db()
        self.assertEqual(gasto.categoria_id, self.local.pk)

    def test_admin_gestiona_genericas_y_nomina_reservada_no_depende_del_nombre(self):
        general = CategoriaGasto.objects.get(codigo_sistema=CategoriaGasto.CODIGO_NOMINA)
        local = CategoriaGasto.objects.create(nombre="Nómina", empresa=self.empresa)
        with self.assertRaises(IntegrityError), transaction.atomic():
            CategoriaGasto.objects.create(nombre="NÓMINA")
        hoy = date(2026, 12, 11)
        Gasto.objects.create(sucursal=self.sucursal, categoria=general, monto=30, fecha=hoy)
        Gasto.objects.create(sucursal=self.sucursal, categoria=local, monto=10, fecha=hoy)
        reporte = obtener_metricas_gastos(
            sucursales_qs=Sucursal.objects.filter(pk=self.sucursal.pk), inicio=hoy, fin=hoy,
            inicio_anterior=date(2026, 11, 1), fin_anterior=date(2026, 11, 30),
        )
        self.assertEqual({fila["categoria_id"]: fila["es_nomina"] for fila in reporte["por_categoria"]}, {
            general.pk: True, local.pk: False,
        })
        self.client.force_login(self.admin)
        self.assertNotContains(self.client.get(reverse("admin:gastos_categoriagasto_changelist")), self.ajena.nombre)
        self.assertEqual(self.client.get(reverse("admin:gastos_gasto_add")).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:gastos_categoriagasto_delete", args=[general.pk])).status_code, 403)

    def test_pago_de_servicio_rechaza_un_servicio_de_otra_sucursal(self):
        self.client.force_login(self.operador)
        local = ServicioRecurrente.objects.create(sucursal=self.sucursal, categoria=self.local, nombre="Internet", monto_estimado=20, dia_pago=15)
        ajeno = ServicioRecurrente.objects.create(sucursal=self.otra_sucursal, categoria=self.ajena, nombre="Renta ajena", monto_estimado=20, dia_pago=15)
        self.assertEqual(self.client.get(reverse("servicios:registrar_pago", args=[ajeno.pk])).status_code, 404)
        respuesta = self.client.post(reverse("servicios:registrar_pago", args=[local.pk]), {
            "servicio": ajeno.pk, "fecha_pago": "2026-12-11", "monto": "20.00",
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("servicio", respuesta.context["form"].errors)
        self.assertFalse(PagoServicio.objects.exists())
