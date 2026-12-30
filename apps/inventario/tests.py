from django.test import TestCase

# Create your tests here.
"""Pegar/adaptar en apps/inventario/tests/test_corte.py.

Tests unitarios de fórmula. Además se requieren pruebas integrales Django
con la BD real para fechas de corte, recetas y movimientos.
"""
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from django.contrib.auth.models import User
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone
from apps.sucursales.models import Sucursal
from apps.ventas.models import Venta, VentaDetalle
from apps.inventario.forms import MovimientoInventarioPOSForm
from apps.inventario.models import (
    InventarioInicialAutorizado, InventarioInicialDetalle, MovimientoInventario,
    Producto, VarianteProducto,
)
from apps.inventario.services import calcular_saldo_desde_corte, existencias_actuales_por_variante


class SaldoDesdeCorteTests(SimpleTestCase):
    def test_compras_ventas_y_mermas(self):
        # 100 + compra 25 - merma 5 - venta 15 = 105
        saldo = calcular_saldo_desde_corte(
            Decimal("100.0000"), Decimal("20.0000"), Decimal("15.0000")
        )
        self.assertEqual(saldo, Decimal("105.0000"))

    def test_existencia_cero_es_valida(self):
        self.assertEqual(
            calcular_saldo_desde_corte(
                Decimal("0.0000"), Decimal("0.0000"), Decimal("0.0000")
            ),
            Decimal("0.0000"),
        )

    def test_no_recorta_saldo_negativo(self):
        # Un negativo es señal de inconsistencia; no ocultarlo.
        saldo = calcular_saldo_desde_corte(
            Decimal("2.0000"), Decimal("0.0000"), Decimal("3.0000")
        )
        self.assertEqual(saldo, Decimal("-1.0000"))


class MovimientoInventarioVariantesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_superuser(username="administrador")
        cls.sucursal = Sucursal.objects.create(nombre="Sucursal Centro")
        conos = Producto.objects.create(nombre="Conos", controlar_inventario=False)
        envases = Producto.objects.create(
            nombre="Envases", tipo=Producto.TipoProducto.INSUMO, controlar_inventario=True,
        )
        cls.cono = VarianteProducto.objects.create(producto=conos, nombre="Cono sencillo", precio_venta=15)
        cls.barquillo = VarianteProducto.objects.create(producto=envases, nombre="Barquillo")

    def test_admin_acepta_el_insumo_y_rechaza_la_variante_de_venta(self):
        self.client.force_login(self.usuario)
        url = reverse("admin:inventario_movimientoinventario_add")
        respuesta = self.client.get(url)
        self.assertContains(respuesta, "Barquillo")
        self.assertNotContains(respuesta, "Cono sencillo")

        datos = {
            "sucursal": self.sucursal.pk,
            "fecha_hora_0": "2026-12-12",
            "fecha_hora_1": "12:00:00",
            "tipo": MovimientoInventario.TipoMovimiento.AJUSTE_ENTRADA,
            "cantidad": "1.0000",
        }
        respuesta = self.client.post(url, {**datos, "variante": self.cono.pk})
        self.assertIn("variante", respuesta.context["adminform"].form.errors)
        self.assertFalse(MovimientoInventario.objects.exists())
        respuesta = self.client.post(url, {**datos, "variante": self.barquillo.pk})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(MovimientoInventario.objects.get().variante, self.barquillo)

    def test_el_pos_distingue_el_formulario_de_inventario_del_catalogo_de_venta(self):
        datos = {
            "tipo": MovimientoInventario.TipoMovimiento.AJUSTE_ENTRADA,
            "cantidad": "1.0000",
            "observaciones": "Prueba de inventario",
        }
        form = MovimientoInventarioPOSForm(data={**datos, "variante": self.cono.pk})
        self.assertFalse(form.is_valid())
        self.assertIn("variante", form.errors)
        form = MovimientoInventarioPOSForm(data={**datos, "variante": self.barquillo.pk})
        self.assertTrue(form.is_valid(), form.errors)

        self.client.force_login(self.usuario)
        sesion = self.client.session
        sesion["sucursal_activa_id"] = self.sucursal.pk
        sesion.save()
        respuesta = self.client.get(reverse("ventas:pos_nueva_venta"))
        self.assertContains(respuesta, "Cono sencillo")
        self.assertNotContains(respuesta, "Barquillo")


class ExistenciasActualesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_user(username="inventario")
        cls.usuario.perfil.ventas = True
        cls.usuario.perfil.save(update_fields=["ventas"])
        cls.centro = Sucursal.objects.create(nombre="Centro")
        cls.norte = Sucursal.objects.create(nombre="Norte")
        cls.sin_corte = Sucursal.objects.create(nombre="Sucursal sin corte")
        topping = Producto.objects.create(nombre="Topping", controlar_inventario=True)
        cls.oreo = VarianteProducto.objects.create(producto=topping, nombre="Oreo")
        cls.nuez = VarianteProducto.objects.create(producto=topping, nombre="Nuez")
        cls.instante = timezone.make_aware(datetime(2026, 12, 12, 13, 0))
        for sucursal, cantidad in ((cls.centro, 10), (cls.norte, 0)):
            corte = InventarioInicialAutorizado.objects.create(
                sucursal=sucursal,
                usuario=cls.usuario,
                estado=InventarioInicialAutorizado.Estado.AUTORIZADO,
                fecha_corte=cls.instante - timedelta(hours=3),
            )
            InventarioInicialDetalle.objects.create(inventario=corte, variante=cls.oreo, cantidad=cantidad)

    def test_reutiliza_el_calculo_solo_hasta_el_instante_de_consulta(self):
        MovimientoInventario.objects.create(
            sucursal=self.centro, variante=self.oreo,
            tipo=MovimientoInventario.TipoMovimiento.COMPRA, cantidad=3,
            fecha_hora=self.instante - timedelta(hours=1),
        )
        MovimientoInventario.objects.create(
            sucursal=self.centro, variante=self.oreo,
            tipo=MovimientoInventario.TipoMovimiento.MERMA, cantidad=30,
            fecha_hora=self.instante + timedelta(hours=1),
        )
        for fecha, cantidad in ((self.instante - timedelta(minutes=30), 2), (self.instante + timedelta(minutes=30), 20)):
            venta = Venta.objects.create(
                sucursal=self.centro, usuario=self.usuario, fecha_hora=fecha,
                estado=Venta.EstadoVenta.CONFIRMADA, metodo_pago=Venta.MetodoPago.TARJETA,
            )
            VentaDetalle.objects.create(venta=venta, variante=self.oreo, cantidad=cantidad, precio_unitario=15)

        with patch("apps.inventario.services.timezone.now", return_value=self.instante):
            actual = existencias_actuales_por_variante(self.centro)[self.oreo.pk]
        self.assertEqual(actual["cantidad_teorica"], Decimal("11"))
        self.assertEqual(actual["consumo_teorico"], Decimal("2"))
        self.assertEqual(actual["movimientos_netos"], Decimal("3"))

    def test_distingue_cero_de_un_saldo_sin_inicializar_por_sucursal(self):
        norte = existencias_actuales_por_variante(self.norte, instante=self.instante)
        otra = existencias_actuales_por_variante(self.sin_corte, instante=self.instante)
        self.assertEqual(norte[self.oreo.pk]["cantidad_teorica"], Decimal("0"))
        self.assertFalse(norte[self.oreo.pk]["sin_inventario_inicial"])
        for fila in (norte[self.nuez.pk], otra[self.oreo.pk]):
            self.assertIsNone(fila["cantidad_teorica"])
            self.assertTrue(fila["sin_inventario_inicial"])

    def activar_sucursal(self, sucursal):
        sucursal.usuarios.add(self.usuario)
        self.client.force_login(self.usuario)
        sesion = self.client.session
        sesion["sucursal_activa_id"] = sucursal.pk
        sesion.save()

    def test_recepcion_y_merma_muestran_saldo_recalculado_al_confirmar(self):
        self.activar_sucursal(self.centro)
        InventarioInicialAutorizado.objects.filter(sucursal=self.centro).update(
            fecha_corte=timezone.now() - timedelta(hours=1),
        )
        lista_recepcion = reverse("inventario:recepcion_list")
        with patch("apps.inventario.views.existencias_actuales_por_variante", wraps=existencias_actuales_por_variante) as calcular:
            respuesta = self.client.get(lista_recepcion)
        calcular.assert_called_once_with(self.centro)
        self.assertContains(respuesta, "Existencia teórica · 10 pzas")
        recibir = reverse("inventario:recepcion_create", args=[self.oreo.pk])
        respuesta = self.client.get(recibir)
        self.assertEqual(respuesta.context["cantidad_teorica"], Decimal("10"))
        self.assertContains(respuesta, 'data-factor="1"')
        self.assertContains(respuesta, 'data-unidad="pzas"')
        self.assertContains(respuesta, 'data-cantidad-campo="cantidad"')
        self.assertContains(respuesta, 'input.addEventListener("input", actualizarExistencia)')

        respuesta = self.client.post(recibir, {"cantidad": "5.0000"}, follow=True)
        self.assertRedirects(respuesta, lista_recepcion)
        self.assertContains(respuesta, "Saldo teórico actual: 15 pzas.")
        self.assertContains(respuesta, "Existencia teórica · 15 pzas")

        merma = reverse("inventario:merma_create", args=[self.oreo.pk])
        # Con solo perfil ventas o inventario, merma debe estar denegada (403).
        self.assertEqual(self.client.get(merma).status_code, 403)
        self.usuario.perfil.inventario = True
        self.usuario.perfil.save(update_fields=["inventario"])
        self.assertEqual(self.client.get(merma).status_code, 403)
        # Solo Administración puede registrar merma.
        self.usuario.perfil.administracion = True
        self.usuario.perfil.save(update_fields=["administracion"])
        respuesta = self.client.get(merma)
        self.assertEqual(respuesta.context["cantidad_teorica"], Decimal("15"))
        self.assertContains(respuesta, 'data-factor="-1"')
        respuesta = self.client.post(merma, {"cantidad": "18", "motivo": "roto"}, follow=True)
        self.assertRedirects(respuesta, reverse("inventario:merma_list"))
        self.assertContains(respuesta, "Saldo teórico actual: -3 pzas.")
        self.assertContains(respuesta, "Existencia teórica · -3 pzas")
        self.assertEqual(set(MovimientoInventario.objects.values_list("tipo", "cantidad")), {
            (MovimientoInventario.TipoMovimiento.COMPRA, Decimal("5")),
            (MovimientoInventario.TipoMovimiento.MERMA, Decimal("18")),
        })

    def test_inventario_inicial_permite_supervisor_y_administracion(self):
        self.activar_sucursal(self.sin_corte)
        url = reverse("inventario:pos_inventario_inicial")
        # Usuario solo ventas/inventario no puede autorizar inventario inicial
        self.assertEqual(self.client.get(url).status_code, 403)
        # Supervisor sí puede acceder
        self.usuario.perfil.supervisor = True
        self.usuario.perfil.save(update_fields=["supervisor"])
        self.assertEqual(self.client.get(url).status_code, 200)
        # Administración también puede acceder
        self.usuario.perfil.supervisor = False
        self.usuario.perfil.administracion = True
        self.usuario.perfil.save(update_fields=["supervisor", "administracion"])
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_sin_corte_se_muestra_saldo_desconocido_en_el_formulario(self):
        self.activar_sucursal(self.sin_corte)
        respuesta = self.client.get(reverse("inventario:recepcion_create", args=[self.oreo.pk]))
        self.assertIsNone(respuesta.context["cantidad_teorica"])
        self.assertContains(respuesta, 'data-saldo=""')
        self.assertContains(respuesta, "Sin inventario inicial")
