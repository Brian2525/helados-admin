import json
import os
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone
from openai import OpenAIError

from apps.core.agente.herramientas import ConsultaExistencias, HERRAMIENTAS, Herramienta
from apps.compras.models import CuentaPorPagar, PagoCuentaPorPagar, Proveedor
from apps.servicios.models import ServicioRecurrente
from apps.ventas.models import CierreDiario, CorteCaja, Venta
from apps.core.agente.services import proponer
from apps.core.models import OperacionAgente
from apps.gastos.models import CajaChica, CategoriaGasto, Gasto
from apps.inventario.models import (
    InventarioDiario, InventarioInicialAutorizado, InventarioInicialDetalle, MovimientoInventario,
    Producto, Receta, RecetaDetalle, VarianteProducto,
)
from apps.inventario.services import (
    existencias_actuales_por_variante, registrar_merma, registrar_preparacion,
)
from apps.sucursales.models import Empresa, Sucursal


class AgenteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_user("operador")
        cls.usuario.perfil.inventario = True
        cls.usuario.perfil.save()
        propietario = User.objects.create_user("propietario")
        cls.empresa = Empresa.objects.create(nombre="A", propietario=propietario)
        otra = Empresa.objects.create(nombre="B", propietario=propietario)
        cls.local = Sucursal.objects.create(nombre="Centro", empresa=cls.empresa)
        cls.otro = Sucursal.objects.create(nombre="Norte", empresa=otra)
        for sucursal in (cls.local, cls.otro):
            sucursal.usuarios.add(cls.usuario)
            producto = Producto.objects.create(
                empresa=sucursal.empresa, nombre="Helado", controlar_inventario=True,
            )
            VarianteProducto.objects.create(producto=producto, nombre="Sabor " + sucursal.nombre)

    def seleccionar(self, sucursal):
        sesion = self.client.session
        sesion["empresa_activa_id"] = sucursal.empresa_id
        sesion["sucursal_activa_id"] = sucursal.pk
        sesion.save()

    def setUp(self):
        self.url = reverse("agente")
        self.client.force_login(self.usuario)
        self.seleccionar(self.local)
        self.token = self.client.get(self.url).context["token"]
        self.proponer = self.enterContext(patch("apps.core.agente.services.proponer"))
        self.proponer.return_value = SimpleNamespace(
            name="consultar_existencias", arguments='{"producto":"Helado"}',
        )

    def enviar(self, **extra):
        return self.client.post(self.url, {"token": self.token, "mensaje": "Stock de Helado", **extra})

    def test_consulta_y_reintento(self):
        for _ in range(2):
            respuesta = self.enviar(empresa_id=self.otro.empresa_id, sucursal_id=self.otro.pk)
            self.assertContains(respuesta, "Sabor Centro")
            self.assertNotContains(respuesta, "Sabor Norte")
        self.proponer.assert_called_once()
        op = OperacionAgente.objects.get()
        self.assertEqual((op.usuario, op.empresa, op.sucursal), (self.usuario, self.empresa, self.local))
        self.assertEqual(op.estado, "completada")

    def test_consulta_nombre_compuesto_de_producto_y_variante(self):
        producto = Producto.objects.create(
            empresa=self.empresa, nombre="Bolsas de helado", controlar_inventario=True,
        )
        VarianteProducto.objects.create(producto=producto, nombre="Vainilla")
        self.proponer.return_value.arguments = '{"producto":"bolsas de helado de vainilla"}'
        self.assertContains(self.enviar(), "Bolsas de helado - Vainilla")

    def test_consulta_plural_del_nombre_de_producto(self):
        producto = Producto.objects.create(
            empresa=self.empresa, nombre="Mordiscon", controlar_inventario=True,
        )
        VarianteProducto.objects.create(producto=producto, nombre="Mordiscon vainilla")
        self.proponer.return_value.arguments = '{"producto":"mordiscones de vainilla"}'
        respuesta = self.enviar(mensaje="¿Cuántos mordiscones de vainilla tenemos?")
        self.assertContains(respuesta, "Mordiscon - Mordiscon vainilla")
        self.assertNotContains(respuesta, "No encontré productos")

    def test_consulta_producto_sin_control_de_inventario(self):
        producto = Producto.objects.create(empresa=self.empresa, nombre="Mordiscon")
        VarianteProducto.objects.create(producto=producto, nombre="Vainilla")
        self.proponer.return_value.arguments = '{"producto":"Mordiscon vainilla"}'
        respuesta = self.enviar(mensaje="¿Cuántas unidades hay de Mordiscon vainilla?")
        self.assertContains(respuesta, "no tiene activado Controlar inventario")
        self.assertNotContains(respuesta, "No encontré productos")

    def test_listar_variantes_sin_control_de_inventario(self):
        producto = Producto.objects.create(empresa=self.empresa, nombre="Bolsas de helado")
        VarianteProducto.objects.create(producto=producto, nombre="Vainilla")
        producto_ajeno = Producto.objects.create(empresa=self.otro.empresa, nombre="Bolsas de helado")
        VarianteProducto.objects.create(producto=producto_ajeno, nombre="Chocolate Norte")
        self.proponer.return_value = SimpleNamespace(
            name="listar_variantes", arguments='{"producto":"bolsas de helado"}',
        )
        respuesta = self.enviar(mensaje="¿Qué variantes hay en bolsas de helado?")
        self.assertContains(respuesta, "Bolsas de helado - Vainilla")
        self.assertNotContains(respuesta, "Chocolate Norte")

    def test_listar_variantes_no_mezcla_productos(self):
        bolsas = Producto.objects.create(empresa=self.empresa, nombre="Bolsas de helado")
        litros = Producto.objects.create(empresa=self.empresa, nombre="Litro de helado")
        VarianteProducto.objects.create(producto=bolsas, nombre="Vainilla")
        VarianteProducto.objects.create(producto=litros, nombre="Chocolate")
        self.proponer.return_value = SimpleNamespace(
            name="listar_variantes", arguments='{"producto":"helado"}',
        )
        respuesta = self.enviar(mensaje="¿Qué variantes hay de helado?")
        self.assertContains(respuesta, "Encontré varios productos")
        self.assertNotContains(respuesta, "Variantes disponibles")

    def test_listar_productos_solo_de_empresa_activa(self):
        producto = Producto.objects.create(empresa=self.empresa, nombre="Bolsas de helado")
        VarianteProducto.objects.create(producto=producto, nombre="Vainilla")
        ajeno = Producto.objects.create(empresa=self.otro.empresa, nombre="Solo Norte")
        VarianteProducto.objects.create(producto=ajeno, nombre="Única")
        self.proponer.return_value = SimpleNamespace(
            name="listar_productos", arguments='{}',
        )
        respuesta = self.enviar(mensaje="¿Qué productos tengo disponibles?")
        self.assertContains(respuesta, "Productos disponibles (1-2 de 2)")
        self.assertContains(respuesta, "Bolsas de helado")
        self.assertNotContains(respuesta, "Solo Norte")

    def preparar_inventario_inicial(self):
        corte = InventarioInicialAutorizado.objects.create(
            sucursal=self.local, usuario=self.usuario,
            estado=InventarioInicialAutorizado.Estado.AUTORIZADO,
            fecha_corte=timezone.now(),
        )
        variante = VarianteProducto.objects.get(producto__empresa=self.empresa, producto__nombre="Helado")
        InventarioInicialDetalle.objects.create(inventario=corte, variante=variante, cantidad=Decimal("10"))
        return variante

    def test_recibir_existencias_confirmacion_e_idempotencia(self):
        variante = self.preparar_inventario_inicial()
        self.proponer.return_value = SimpleNamespace(
            name="recibir_existencias",
            arguments='{"producto":"Helado","variante":"Sabor Centro","cantidad":"2.5"}',
        )
        respuesta = self.enviar(mensaje="Recibe 2.5 de Helado Sabor Centro")
        self.assertContains(respuesta, "Confirmar operación")
        self.assertFalse(MovimientoInventario.objects.filter(variante=variante).exists())
        token = respuesta.context["confirmacion"]
        for _ in range(2):
            self.assertContains(self.enviar(token=token), "Recibidas")
        self.assertEqual(MovimientoInventario.objects.filter(variante=variante).count(), 1)
        self.assertTrue(
            MovimientoInventario.objects.get(variante=variante).observaciones.startswith("[AURORA]")
        )
        self.assertEqual(existencias_actuales_por_variante(self.local)[variante.pk]["cantidad_teorica"], Decimal("12.5"))

    def test_seguimiento_usa_ultima_variante_en_la_sucursal(self):
        variante = self.preparar_inventario_inicial()
        consulta = self.enviar(mensaje="¿Cuánto Helado queda?")
        referencia = self.client.session["agente_referencia"]
        self.assertEqual((referencia["producto"], referencia["variante"]), ("Helado", "Sabor Centro"))
        self.token = consulta.context["token"]
        self.proponer.return_value = SimpleNamespace(
            name="recibir_existencias",
            arguments='{"producto":"Helado","variante":"Sabor Centro","cantidad":"13"}',
        )
        propuesta = self.enviar(mensaje="Agrega 13 unidades")
        self.proponer.assert_called_once()
        self.assertEqual(propuesta.context["operacion"].argumentos["unidad"], "unidad")
        self.assertContains(propuesta, "Confirmar operación")
        self.assertFalse(MovimientoInventario.objects.filter(variante=variante).exists())
        self.assertContains(self.enviar(token=propuesta.context["confirmacion"]), "Recibidas 13")
        self.assertEqual(MovimientoInventario.objects.filter(variante=variante).count(), 1)
        self.assertTrue(
            MovimientoInventario.objects.get(variante=variante).observaciones.startswith("[AURORA]")
        )

    def test_contexto_no_cruza_empresa_ni_sucursal(self):
        self.enviar()
        self.seleccionar(self.otro)
        respuesta = self.client.get(self.url)
        self.assertNotContains(respuesta, "Referencia reciente")
        self.assertNotIn("agente_referencia", self.client.session)

    def test_contexto_expira(self):
        self.enviar()
        sesion = self.client.session
        referencia = sesion["agente_referencia"]
        referencia["creada"] -= 901
        sesion["agente_referencia"] = referencia
        sesion.save()
        respuesta = self.client.get(self.url)
        self.assertNotContains(respuesta, "Referencia reciente")
        self.assertNotIn("agente_referencia", self.client.session)

    def test_listado_general_limpia_referencia_anterior(self):
        consulta = self.enviar()
        self.assertIn("agente_referencia", self.client.session)
        self.token = consulta.context["token"]
        self.proponer.return_value = SimpleNamespace(name="listar_productos", arguments='{}')
        self.enviar(mensaje="¿Qué productos hay?")
        self.assertNotIn("agente_referencia", self.client.session)

    def test_olvidar_referencia(self):
        self.enviar()
        self.assertIn("agente_referencia", self.client.session)
        respuesta = self.client.post(self.url, {"olvidar_referencia": "1"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn("agente_referencia", self.client.session)
        self.proponer.assert_called_once()

    def test_recibir_existencias_resuelve_y_confirma_nombre_del_catalogo(self):
        self.preparar_inventario_inicial()
        producto = Producto.objects.create(
            empresa=self.empresa, nombre="Mordiscon", controlar_inventario=True,
        )
        variante = VarianteProducto.objects.create(producto=producto, nombre="Mordiscon vainilla")
        corte = InventarioInicialAutorizado.objects.get(sucursal=self.local)
        InventarioInicialDetalle.objects.create(inventario=corte, variante=variante, cantidad=Decimal("10"))
        self.proponer.return_value = SimpleNamespace(
            name="recibir_existencias",
            arguments='{"producto":"mordiscones de vainilla","variante":"vainilla","cantidad":"2"}',
        )
        respuesta = self.enviar(mensaje="Recibe 2 mordiscones de vainilla")
        self.assertContains(respuesta, "Confirmar operación")
        self.assertEqual(respuesta.context["operacion"].argumentos["producto"], "Mordiscon")
        self.assertEqual(respuesta.context["operacion"].argumentos["variante"], "Mordiscon vainilla")
        self.assertContains(self.enviar(token=respuesta.context["confirmacion"]), "Recibidas 2")
        self.assertEqual(MovimientoInventario.objects.filter(variante=variante).count(), 1)
        self.assertTrue(
            MovimientoInventario.objects.get(variante=variante).observaciones.startswith("[AURORA]")
        )

    def test_crear_producto_con_precio_y_existencia(self):
        self.preparar_inventario_inicial()
        self.usuario.perfil.administracion = True
        self.usuario.perfil.save()
        self.proponer.return_value = SimpleNamespace(
            name="crear_producto_con_existencias",
            arguments='{"producto":"Paleta","variante":"Fresa","unidad":"unidad","cantidad":"3","precio_venta":"29.50"}',
        )
        respuesta = self.enviar(mensaje="Crea Paleta Fresa, 3 unidades, precio 29.50")
        self.assertContains(respuesta, "Confirmar operación")
        self.assertFalse(Producto.objects.filter(nombre="Paleta").exists())
        token = respuesta.context["confirmacion"]
        for _ in range(2):
            self.assertContains(self.enviar(token=token), "Creado Paleta - Fresa")
        variante = VarianteProducto.objects.get(producto__nombre="Paleta")
        self.assertEqual(variante.precio_venta, Decimal("29.50"))
        self.assertEqual(MovimientoInventario.objects.filter(variante=variante).count(), 1)
        self.assertTrue(
            MovimientoInventario.objects.get(variante=variante).observaciones.startswith("[AURORA]")
        )
        self.assertEqual(existencias_actuales_por_variante(self.local)[variante.pk]["cantidad_teorica"], Decimal("3"))

    def test_crear_producto_exige_administracion(self):
        self.preparar_inventario_inicial()
        self.proponer.return_value = SimpleNamespace(
            name="crear_producto_con_existencias",
            arguments='{"producto":"Paleta","variante":"Fresa","unidad":"unidad","cantidad":"3","precio_venta":"29.50"}',
        )
        self.assertNotContains(self.enviar(), "Confirmar operación")
        self.assertFalse(Producto.objects.filter(nombre="Paleta").exists())

    def test_crear_producto_sin_administracion_da_mensaje_claro(self):
        self.preparar_inventario_inicial()
        respuesta = self.enviar(mensaje="Crea un nuevo producto Paleta Fresa, 3 unidades, precio 29.50")
        self.assertContains(respuesta, "No tienes permiso para crear productos")
        self.assertContains(respuesta, "Administración e Inventario")
        self.assertNotContains(respuesta, "Confirmar operación")
        self.assertFalse(Producto.objects.filter(nombre="Paleta").exists())
        self.proponer.assert_not_called()

    def test_registrar_gasto_confirmacion_e_idempotencia(self):
        self.usuario.perfil.finanzas = True
        self.usuario.perfil.save()
        categoria = CategoriaGasto.objects.create(nombre="Servicios", empresa=self.empresa)
        self.proponer.return_value = SimpleNamespace(
            name="registrar_gasto",
            arguments='{"categoria":"servicios","descripcion":"Pago de luz","monto":"450.50","fecha":"2026-12-28"}',
        )
        propuesta = self.enviar(mensaje="Registra un gasto de 450.50 en servicios por pago de luz el 2026-12-28")
        self.assertContains(propuesta, "Resumen — Revisa antes de confirmar")
        self.assertContains(propuesta, "Servicios")
        self.assertContains(propuesta, "Pago de luz")
        self.assertContains(propuesta, "$450.50")
        self.assertContains(propuesta, "Volver al chat")
        self.assertFalse(Gasto.objects.exists())
        token = propuesta.context["confirmacion"]
        for _ in range(2):
            confirmada = self.enviar(token=token)
            self.assertContains(confirmada, "Gasto registrado")
        gasto = Gasto.objects.get()
        self.assertEqual(gasto.sucursal, self.local)
        self.assertEqual(gasto.categoria, categoria)
        self.assertEqual(gasto.descripcion, "Pago de luz")
        self.assertEqual(gasto.monto, Decimal("450.50"))
        self.assertEqual(gasto.usuario, self.usuario)
        self.assertEqual(gasto.estado, Gasto.Estado.REGISTRADO)
        self.assertNotIn("agente_referencia", self.client.session)

    def test_registrar_gasto_usa_fecha_hoy_y_permite_cancelar(self):
        self.usuario.perfil.finanzas = True
        self.usuario.perfil.save()
        CategoriaGasto.objects.create(nombre="Hielo", empresa=self.empresa)
        self.proponer.return_value = SimpleNamespace(
            name="registrar_gasto",
            arguments='{"categoria":"Hielo","descripcion":"Bolsa de hielo","monto":"35.00"}',
        )
        propuesta = self.enviar(mensaje="Registra gasto de 35 en hielo, bolsa de hielo")
        self.assertContains(propuesta, timezone.localdate().isoformat())
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertFalse(Gasto.objects.exists())

    def test_registrar_gasto_pide_datos_faltantes_y_rechaza_monto_invalido(self):
        self.usuario.perfil.finanzas = True
        self.usuario.perfil.save()
        CategoriaGasto.objects.create(nombre="Limpieza", empresa=self.empresa)
        self.proponer.return_value = SimpleNamespace(
            name="registrar_gasto",
            arguments='{"categoria":"Limpieza","descripcion":"Cloro"}',
        )
        self.assertContains(self.enviar(mensaje="Registra gasto de limpieza cloro"), "Faltan datos: monto")
        self.token = self.client.get(self.url).context["token"]
        self.proponer.return_value = SimpleNamespace(
            name="registrar_gasto",
            arguments='{"categoria":"Limpieza","descripcion":"Cloro","monto":"0"}',
        )
        self.assertContains(self.enviar(mensaje="Registra gasto de 0 en limpieza cloro"), "Datos inválidos")
        self.token = self.client.get(self.url).context["token"]
        self.proponer.return_value = SimpleNamespace(name="listar_categorias_gasto", arguments="{}")
        self.assertContains(
            self.enviar(mensaje="Registra un gasto en limpieza por cloro"),
            "Faltan datos para registrar el gasto",
        )
        self.assertFalse(Gasto.objects.exists())

    def test_registrar_gasto_exige_finanzas_con_mensaje_claro(self):
        respuesta = self.enviar(mensaje="Registra un gasto de 100 en hielo")
        self.assertContains(respuesta, "No tienes permiso para registrar gastos")
        self.assertContains(respuesta, "Finanzas")
        self.assertNotContains(respuesta, "Confirmar operación")
        self.assertFalse(Gasto.objects.exists())


    def test_usuario_solo_finanzas_puede_listar_categorias_y_registrar_gasto(self):
        self.usuario.perfil.inventario = False
        self.usuario.perfil.finanzas = True
        self.usuario.perfil.save()
        CategoriaGasto.objects.create(nombre="Gas", empresa=self.empresa)
        CategoriaGasto.objects.create(nombre="Externa", empresa=self.otro.empresa)
        self.token = self.client.get(self.url).context["token"]
        self.proponer.return_value = SimpleNamespace(name="listar_categorias_gasto", arguments="{}")
        respuesta = self.enviar(mensaje="¿Qué categorías de gasto tengo?")
        self.assertContains(respuesta, "Gas")
        self.assertNotContains(respuesta, "Externa")

    def test_registrar_gasto_no_usa_categoria_de_otra_empresa_ni_inactiva(self):
        self.usuario.perfil.finanzas = True
        self.usuario.perfil.save()
        CategoriaGasto.objects.create(nombre="Externa", empresa=self.otro.empresa)
        CategoriaGasto.objects.create(nombre="Vieja", empresa=self.empresa, activa=False)
        for cat in ("Externa", "Vieja"):
            self.token = self.client.get(self.url).context["token"]
            self.proponer.return_value = SimpleNamespace(
                name="registrar_gasto",
                arguments=json.dumps({"categoria": cat, "descripcion": "Prueba", "monto": "20.00"}),
            )
            respuesta = self.enviar(mensaje=f"Registra gasto de 20 en {cat}")
            self.assertContains(respuesta, "No encontré esa categoría de gasto")
            self.assertNotIn("confirmacion", respuesta.context)
        self.assertFalse(Gasto.objects.exists())

    def test_registrar_gastos_lote_con_correccion_y_aprendizaje(self):
        self.usuario.perfil.finanzas = True
        self.usuario.perfil.save()
        insumos = CategoriaGasto.objects.create(nombre="Insumos", empresa=self.empresa)
        eventos = CategoriaGasto.objects.create(nombre="Eventos", empresa=self.empresa)
        # Categoría y gasto de otra empresa no deben filtrarse a ejemplos.
        otra_cat = CategoriaGasto.objects.create(nombre="Ajena", empresa=self.otro.empresa)
        Gasto.objects.create(
            sucursal=self.otro, categoria=otra_cat, descripcion="Secreto",
            monto=Decimal("99.00"), usuario=self.usuario,
        )
        self.proponer.return_value = SimpleNamespace(
            name="registrar_gastos_lote",
            arguments=json.dumps({"gastos": [
                {"categoria": "Insumos", "descripcion": "Comida cena navideña", "monto": "2000.00"},
                {"categoria": "Insumos", "descripcion": "Compra de barquillos", "monto": "7000.00"},
                {"categoria": "Insumos", "descripcion": "Compra de galletas vainilla", "monto": "2350.00"},
            ]}),
        )
        propuesta = self.enviar(
            mensaje=(
                "Comida cena navideña - 2000\n"
                "Compra de barquillos - 7000\n"
                "Compra de galletas vainilla - 2350"
            )
        )
        self.proponer.assert_called_once()
        self.assertContains(propuesta, "Resumen del lote")
        self.assertContains(propuesta, "$11350.00")
        self.assertContains(propuesta, 'name="categoria_0"')
        self.assertContains(propuesta, "Volver al chat")
        self.assertFalse(Gasto.objects.filter(sucursal=self.local).exists())

        # Corregir la categoría del primer gasto y confirmar dos veces (idempotencia)
        token = propuesta.context["confirmacion"]
        for _ in range(2):
            confirmada = self.enviar(token=token, categoria_0=str(eventos.pk))
            self.assertContains(confirmada, "Se registraron 3 gastos")
        self.assertEqual(Gasto.objects.filter(sucursal=self.local).count(), 3)
        cena = Gasto.objects.get(sucursal=self.local, descripcion="Comida cena navideña")
        self.assertEqual(cena.categoria, eventos)
        barquillos = Gasto.objects.get(sucursal=self.local, descripcion="Compra de barquillos")
        self.assertEqual(barquillos.categoria, insumos)

        # El aprendizaje usa ejemplos recientes de la empresa activa sin filtrar otra empresa
        from apps.core.agente.herramientas import contexto_gastos_para_llm
        contexto = contexto_gastos_para_llm(self.local)
        self.assertIn({"concepto": "Comida cena navideña", "categoria": "Eventos"}, contexto["ejemplos_recientes_empresa"])
        self.assertNotIn("Ajena", contexto["categorias_disponibles"])
        self.assertFalse(
            any(e["concepto"] == "Secreto" for e in contexto["ejemplos_recientes_empresa"])
        )

    def test_registrar_gastos_lote_rechaza_categoria_de_otra_empresa_al_confirmar(self):
        self.usuario.perfil.finanzas = True
        self.usuario.perfil.save()
        CategoriaGasto.objects.create(nombre="Insumos", empresa=self.empresa)
        otra_cat = CategoriaGasto.objects.create(nombre="Ajena", empresa=self.otro.empresa)
        self.proponer.return_value = SimpleNamespace(
            name="registrar_gastos_lote",
            arguments=json.dumps({"gastos": [
                {"categoria": "Insumos", "descripcion": "Barquillos", "monto": "500.00"},
                {"categoria": "Insumos", "descripcion": "Galletas", "monto": "300.00"},
            ]}),
        )
        propuesta = self.enviar(mensaje="Barquillos - 500\nGalletas - 300")
        respuesta = self.enviar(token=propuesta.context["confirmacion"], categoria_0=str(otra_cat.pk))
        self.assertContains(respuesta, "no está disponible en esta sucursal")
        self.assertFalse(Gasto.objects.filter(sucursal=self.local).exists())

    def test_varios_montos_en_una_linea_limita_a_registrar_gastos_lote(self):
        self.usuario.perfil.finanzas = True
        self.usuario.perfil.save()
        CategoriaGasto.objects.create(nombre="Insumos", empresa=self.empresa)
        self.proponer.return_value = SimpleNamespace(
            name="registrar_gastos_lote",
            arguments=json.dumps({"gastos": [
                {"categoria": "Insumos", "descripcion": "Galletas de vainilla", "monto": "2600.00"},
                {"categoria": "Insumos", "descripcion": "Toppings variados", "monto": "1400.00"},
                {"categoria": "Insumos", "descripcion": "Hersheys de fresa", "monto": "2000.00"},
            ]}),
        )
        propuesta = self.enviar(
            mensaje="Galletas de vainilla $2600, Compra de toppings variados $1400 hersheys de fresa $2000"
        )
        herramientas_enviadas = self.proponer.call_args.args[1]
        self.assertEqual(list(herramientas_enviadas.keys()), ["registrar_gastos_lote"])
        self.assertContains(propuesta, "$6000.00")

    def test_modo_gastos_solo_envia_herramientas_de_gastos(self):
        self.usuario.perfil.finanzas = True
        self.usuario.perfil.save()
        CategoriaGasto.objects.create(nombre="Insumos", empresa=self.empresa)
        self.proponer.return_value = SimpleNamespace(
            name="registrar_gastos_lote",
            arguments=json.dumps({"gastos": [
                {"categoria": "Insumos", "descripcion": "Barquillos", "monto": "7000.00"},
                {"categoria": "Insumos", "descripcion": "Galletas", "monto": "2350.00"},
            ]}),
        )
        propuesta = self.enviar(modo="gastos", mensaje="Barquillos 7000\nGalletas 2350")
        herramientas_enviadas = self.proponer.call_args.args[1]
        self.assertEqual(
            set(herramientas_enviadas.keys()),
            {"registrar_gastos_lote", "registrar_gasto", "listar_categorias_gasto"},
        )
        self.assertNotIn("listar_productos", herramientas_enviadas)
        self.assertContains(propuesta, "$9350.00")

    def test_vendedor_aurora_caja_chica_preparar_y_bloqueo_merma(self):
        from django.core.exceptions import PermissionDenied

        self.usuario.perfil.inventario = False
        self.usuario.perfil.finanzas = False
        self.usuario.perfil.ventas = True
        self.usuario.perfil.save()

        # Acceso compacto para popup del POS sin opción de gastos generales
        respuesta_embed = self.client.get(self.url + "?embed=1")
        self.assertEqual(respuesta_embed.status_code, 200)
        self.assertEqual(respuesta_embed.headers.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertContains(respuesta_embed, "AURORA")
        self.assertContains(respuesta_embed, "Caja chica")
        self.assertNotContains(respuesta_embed, "Gastos (uno o varios)")

        # Merma bloqueada tanto en el asistente como en el servicio
        self.token = respuesta_embed.context["token"]
        respuesta_merma = self.enviar(mensaje="Registra merma de 2 helados", embed="1")
        self.assertContains(respuesta_merma, "No tienes permiso para registrar merma")
        variante_helado = VarianteProducto.objects.get(producto__empresa=self.empresa, producto__nombre="Helado")
        with self.assertRaises(PermissionDenied):
            registrar_merma(
                sucursal=self.local, variante=variante_helado, cantidad=Decimal("1"),
                usuario=self.usuario, motivo=MovimientoInventario.MotivoMerma.ROTO,
            )

        # Gasto de caja chica permitido con confirmación
        CategoriaGasto.objects.create(nombre="Hielo", empresa=self.empresa)
        caja = CajaChica.objects.create(sucursal=self.local, saldo_actual=Decimal("200.00"))
        self.token = self.client.get(self.url).context["token"]
        self.proponer.return_value = SimpleNamespace(
            name="registrar_gasto_caja_chica",
            arguments='{"categoria":"Hielo","descripcion":"Bolsa hielo","monto":"50.00"}',
        )
        propuesta = self.enviar(modo="caja_chica", mensaje="Gasto de caja chica 50 hielo")
        self.assertContains(propuesta, "Saldo estimado al confirmar")
        self.assertContains(propuesta, "$150.00")
        confirmada = self.enviar(token=propuesta.context["confirmacion"])
        self.assertContains(confirmada, "Gasto de caja chica registrado")
        caja.refresh_from_db()
        self.assertEqual(caja.saldo_actual, Decimal("150.00"))

    def test_supervisor_caja_chica_y_preparacion_permisos(self):
        from django.core.exceptions import PermissionDenied

        self.usuario.perfil.inventario = False
        self.usuario.perfil.finanzas = False
        self.usuario.perfil.ventas = False
        self.usuario.perfil.supervisor = True
        self.usuario.perfil.save()
        CategoriaGasto.objects.create(nombre="Limpieza", empresa=self.empresa)
        CajaChica.objects.create(sucursal=self.local, saldo_actual=Decimal("100.00"))
        self.assertEqual(self.client.get(reverse("gastos:caja_chica")).status_code, 200)

        # Preparación exige ventas, inventario o supervisor
        insumo_prod = Producto.objects.create(empresa=self.empresa, nombre="Leche", tipo=Producto.TipoProducto.INSUMO)
        insumo = VarianteProducto.objects.create(producto=insumo_prod, nombre="Entera")
        terminado = VarianteProducto.objects.get(producto__empresa=self.empresa, producto__nombre="Helado")
        receta = Receta.objects.create(
            variante_vendida=terminado, momento_consumo=Receta.MomentoConsumo.PREPARACION, activa=True,
        )
        RecetaDetalle.objects.create(receta=receta, insumo=insumo, cantidad=Decimal("1.0000"))

        self.token = self.client.get(self.url).context["token"]
        self.proponer.return_value = SimpleNamespace(
            name="preparar_mercancia",
            arguments='{"producto":"Helado","variante":"Sabor Centro","cantidad":"2"}',
        )
        propuesta = self.enviar(modo="inventario", mensaje="Prepara 2 de Helado Sabor Centro")
        self.assertContains(propuesta, "Preparación de mercancía")
        self.assertContains(self.enviar(token=propuesta.context["confirmacion"]), "Preparación registrada")

        # Usuario sin ventas/inventario/supervisor no puede preparar
        sin_permiso = User.objects.create_user("solo_finanzas")
        sin_permiso.perfil.finanzas = True
        sin_permiso.perfil.save()
        self.local.usuarios.add(sin_permiso)
        with self.assertRaises(PermissionDenied):
            registrar_preparacion(
                sucursal=self.local, variante=terminado, cantidad=Decimal("1"), usuario=sin_permiso,
            )

    def test_pos_muestra_aurora_en_lugar_de_atajos_para_ventas(self):
        self.usuario.perfil.inventario = False
        self.usuario.perfil.ventas = True
        self.usuario.perfil.save()
        respuesta = self.client.get(reverse("ventas:pos_nueva_venta"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'id="btn-abrir-aurora"')
        self.assertContains(respuesta, 'id="modal-aurora"')
        self.assertNotContains(respuesta, 'id="atajos-pos"')

    def test_modo_inventario_rechaza_monto_en_pesos_con_mensaje_claro(self):
        self.usuario.perfil.inventario = False
        self.usuario.perfil.ventas = True
        self.usuario.perfil.save()
        respuesta = self.enviar(modo="inventario", mensaje="Compra barquillo $800")
        self.assertContains(respuesta, "no montos en dinero ($)")
        self.assertNotContains(respuesta, "Productos disponibles")
        self.proponer.assert_not_called()

    def test_recibir_existencias_advierte_posible_duplicado_hoy(self):
        variante = self.preparar_inventario_inicial()
        MovimientoInventario.objects.create(
            sucursal=self.local, variante=variante,
            tipo=MovimientoInventario.TipoMovimiento.COMPRA,
            cantidad=Decimal("5.0000"), usuario=self.usuario,
            fecha_hora=timezone.now(),
        )
        self.proponer.return_value = SimpleNamespace(
            name="recibir_existencias",
            arguments='{"producto":"Helado","variante":"Sabor Centro","cantidad":"5"}',
        )
        propuesta = self.enviar(mensaje="Recibe 5 de Helado Sabor Centro")
        self.assertContains(propuesta, "Aviso de posible duplicado")
        self.assertContains(propuesta, "Posible duplicado")
        self.assertContains(propuesta, "Confirmar operación")

    def test_preparar_mercancia_bloquea_si_falta_insumo(self):
        corte = InventarioInicialAutorizado.objects.create(
            sucursal=self.local, usuario=self.usuario,
            estado=InventarioInicialAutorizado.Estado.AUTORIZADO,
            fecha_corte=timezone.now() - timezone.timedelta(minutes=5),
        )
        insumo_prod = Producto.objects.create(
            empresa=self.empresa, nombre="Copa fiesta vacia",
            tipo=Producto.TipoProducto.INSUMO, controlar_inventario=True,
        )
        insumo = VarianteProducto.objects.create(producto=insumo_prod, nombre="Estándar")
        InventarioInicialDetalle.objects.create(inventario=corte, variante=insumo, cantidad=Decimal("4"))
        terminado = VarianteProducto.objects.get(producto__empresa=self.empresa, producto__nombre="Helado")
        receta = Receta.objects.create(
            variante_vendida=terminado, momento_consumo=Receta.MomentoConsumo.PREPARACION, activa=True,
        )
        RecetaDetalle.objects.create(receta=receta, insumo=insumo, cantidad=Decimal("1.0000"))

        self.proponer.return_value = SimpleNamespace(
            name="preparar_mercancia",
            arguments='{"producto":"Helado","variante":"Sabor Centro","cantidad":"10"}',
        )
        respuesta = self.enviar(modo="inventario", mensaje="Prepara 10 de Helado Sabor Centro")
        self.assertContains(respuesta, "No hay suficiente existencia para preparar")
        self.assertContains(respuesta, "Copa fiesta vacia")
        self.assertContains(respuesta, "Registra primero la llegada de material")
        self.assertNotIn("confirmacion", respuesta.context)
        self.assertFalse(MovimientoInventario.objects.exists())

    def test_gasto_caja_chica_advierte_posible_duplicado_hoy(self):
        self.usuario.perfil.inventario = False
        self.usuario.perfil.ventas = True
        self.usuario.perfil.save()
        categoria = CategoriaGasto.objects.create(nombre="Hielo", empresa=self.empresa)
        CajaChica.objects.create(sucursal=self.local, saldo_actual=Decimal("200.00"))
        Gasto.objects.create(
            sucursal=self.local, categoria=categoria, descripcion="Bolsa hielo",
            monto=Decimal("50.00"), origen_fondos=Gasto.OrigenFondos.CAJA_CHICA,
            usuario=self.usuario, fecha=timezone.localdate(),
        )
        self.proponer.return_value = SimpleNamespace(
            name="registrar_gasto_caja_chica",
            arguments='{"categoria":"Hielo","descripcion":"Hielo","monto":"50.00"}',
        )
        propuesta = self.enviar(modo="caja_chica", mensaje="Gasto de caja chica $50 hielo")
        self.assertContains(propuesta, "Aviso de posible duplicado")
        self.assertContains(propuesta, "Posible duplicado")
        self.assertContains(propuesta, "Confirmar operación")

    def test_registrar_merma_en_aurora_solo_administracion(self):
        variante = self.preparar_inventario_inicial()
        # Con solo inventario (sin administración) debe bloquear merma
        respuesta = self.enviar(modo="inventario", mensaje="Registra merma de 2 Helado Sabor Centro por roto")
        self.assertContains(respuesta, "No tienes permiso para registrar merma")
        self.assertContains(respuesta, "Administración")
        self.proponer.assert_not_called()

        # Con administración sí permite con confirmación y descuenta existencia
        self.usuario.perfil.administracion = True
        self.usuario.perfil.save()
        self.token = self.client.get(self.url).context["token"]
        self.proponer.return_value = SimpleNamespace(
            name="registrar_merma",
            arguments='{"producto":"Helado","variante":"Sabor Centro","cantidad":"2","motivo":"roto"}',
        )
        propuesta = self.enviar(modo="inventario", mensaje="Registra merma de 2 Helado Sabor Centro por roto")
        self.assertContains(propuesta, "Registro de merma")
        self.assertContains(propuesta, "Saldo estimado tras merma")
        confirmada = self.enviar(token=propuesta.context["confirmacion"])
        self.assertContains(confirmada, "Merma registrada")
        self.assertEqual(
            existencias_actuales_por_variante(self.local)[variante.pk]["cantidad_teorica"],
            Decimal("8"),
        )
        self.assertTrue(
            MovimientoInventario.objects.get(variante=variante, tipo=MovimientoInventario.TipoMovimiento.MERMA)
            .observaciones.startswith("[AURORA]")
        )

    def test_registrar_cuenta_por_pagar_confirmacion_idempotencia_y_duplicado(self):
        self.usuario.perfil.finanzas = True
        self.usuario.perfil.save()
        proveedor = Proveedor.objects.create(propietario=self.empresa.propietario, nombre="Lácteos MX")
        categoria = CategoriaGasto.objects.create(nombre="Mercancía", empresa=self.empresa)
        self.proponer.return_value = SimpleNamespace(
            name="registrar_cuenta_por_pagar",
            arguments=json.dumps({
                "proveedor": "lácteos mx", "categoria": "mercancía",
                "descripcion": "Compra de crema", "monto_total": "1500.00",
                "fecha_vencimiento": "2027-01-15",
            }),
        )
        propuesta = self.enviar(
            modo="cuentas_por_pagar",
            mensaje="Cuenta por pagar a Lácteos MX por compra de crema $1500 vence 2027-01-15",
        )
        self.assertContains(propuesta, "Pendiente, sin pago")
        self.assertContains(propuesta, "Lácteos MX")
        self.assertContains(propuesta, "$1500.00")
        self.assertFalse(CuentaPorPagar.objects.exists())

        token = propuesta.context["confirmacion"]
        for _ in range(2):
            confirmada = self.enviar(token=token)
            self.assertContains(confirmada, "Cuenta por pagar registrada")
        cuenta = CuentaPorPagar.objects.get()
        self.assertEqual(cuenta.sucursal, self.local)
        self.assertEqual(cuenta.proveedor, proveedor)
        self.assertEqual(cuenta.categoria, categoria)
        self.assertEqual(cuenta.estatus, "pendiente")
        self.assertTrue(cuenta.observaciones.startswith("[AURORA]"))
        self.assertFalse(PagoCuentaPorPagar.objects.exists())
        self.assertFalse(Gasto.objects.exists())

        # Si intenta registrar la misma cuenta de nuevo, advierte posible duplicado
        self.token = self.client.get(self.url).context["token"]
        segunda = self.enviar(
            modo="cuentas_por_pagar",
            mensaje="Cuenta por pagar a Lácteos MX por compra de crema $1500 vence 2027-01-15",
        )
        self.assertContains(segunda, "Aviso de posible duplicado")

    def test_cuenta_por_pagar_exige_finanzas_y_aisla_proveedor(self):
        # Sin finanzas: bloqueado con mensaje claro y sin opción en el selector
        self.assertNotContains(self.client.get(self.url), "Cuentas por pagar")
        respuesta = self.enviar(mensaje="Registra una cuenta por pagar de 500 a Lácteos")
        self.assertContains(respuesta, "No tienes permiso para registrar cuentas por pagar")
        self.assertContains(respuesta, "Finanzas")
        self.proponer.assert_not_called()

        # Con finanzas: proveedor de otro propietario es rechazado
        self.usuario.perfil.finanzas = True
        self.usuario.perfil.save()
        otro_propietario = User.objects.create_user("ajeno")
        Proveedor.objects.create(propietario=otro_propietario, nombre="Proveedor Ajeno")
        CategoriaGasto.objects.create(nombre="Mercancía", empresa=self.empresa)
        self.token = self.client.get(self.url).context["token"]
        self.proponer.return_value = SimpleNamespace(
            name="registrar_cuenta_por_pagar",
            arguments=json.dumps({
                "proveedor": "Proveedor Ajeno", "categoria": "Mercancía",
                "descripcion": "Prueba", "monto_total": "500.00",
                "fecha_vencimiento": "2027-01-15",
            }),
        )
        rechazo = self.enviar(modo="cuentas_por_pagar", mensaje="Cuenta por pagar Proveedor Ajeno 500")
        self.assertContains(rechazo, "No hay proveedores activos")
        self.assertFalse(CuentaPorPagar.objects.exists())

    def test_cuenta_por_pagar_pide_fecha_vencimiento_faltante(self):
        self.usuario.perfil.finanzas = True
        self.usuario.perfil.save()
        Proveedor.objects.create(propietario=self.empresa.propietario, nombre="Lácteos MX")
        CategoriaGasto.objects.create(nombre="Mercancía", empresa=self.empresa)
        self.proponer.return_value = SimpleNamespace(
            name="registrar_cuenta_por_pagar",
            arguments=json.dumps({
                "proveedor": "Lácteos MX", "categoria": "Mercancía",
                "descripcion": "Crema", "monto_total": "500.00",
            }),
        )
        respuesta = self.enviar(modo="cuentas_por_pagar", mensaje="Cuenta por pagar Lácteos MX 500 crema")
        self.assertContains(respuesta, "Faltan datos: fecha_vencimiento")
        self.assertFalse(CuentaPorPagar.objects.exists())

    def test_listar_cuentas_por_pagar_solo_sucursal_activa(self):
        self.usuario.perfil.finanzas = True
        self.usuario.perfil.save()
        proveedor = Proveedor.objects.create(propietario=self.empresa.propietario, nombre="Lácteos MX")
        categoria = CategoriaGasto.objects.create(nombre="Mercancía", empresa=self.empresa)
        CuentaPorPagar.objects.create(
            sucursal=self.local, proveedor=proveedor, categoria=categoria,
            descripcion="Crema Centro", monto_total=Decimal("800.00"),
            fecha_vencimiento=timezone.localdate(),
        )
        CuentaPorPagar.objects.create(
            sucursal=self.otro, proveedor=proveedor, categoria=categoria,
            descripcion="Crema Norte", monto_total=Decimal("900.00"),
            fecha_vencimiento=timezone.localdate(),
        )
        self.proponer.return_value = SimpleNamespace(
            name="listar_cuentas_por_pagar", arguments='{"limite":10}',
        )
        respuesta = self.enviar(modo="cuentas_por_pagar", mensaje="Dime las 10 cuentas por pagar más recientes")
        self.assertContains(respuesta, "Crema Centro")
        self.assertContains(respuesta, "$800.00")
        self.assertNotContains(respuesta, "Crema Norte")

    def test_registrar_servicio_recurrente_con_confirmacion_y_duplicado(self):
        self.usuario.perfil.finanzas = True
        self.usuario.perfil.save()
        categoria = CategoriaGasto.objects.create(nombre="Telecomunicaciones", empresa=self.empresa)
        self.proponer.return_value = SimpleNamespace(
            name="registrar_servicio_recurrente",
            arguments=json.dumps({
                "nombre": "Internet", "categoria": "telecomunicaciones",
                "monto_estimado": "600.00", "dia_pago": 15,
                "intervalo_meses": 1, "proveedor": "Telmex",
            }),
        )
        propuesta = self.enviar(
            modo="servicios",
            mensaje="Servicio recurrente Internet, Telecomunicaciones, $600 mensual, día 15, proveedor Telmex",
        )
        self.assertContains(propuesta, "Alta de servicio recurrente")
        self.assertContains(propuesta, "Mensual")
        self.assertFalse(ServicioRecurrente.objects.exists())

        token = propuesta.context["confirmacion"]
        for _ in range(2):
            confirmada = self.enviar(token=token)
            self.assertContains(confirmada, "Servicio recurrente registrado")
        servicio = ServicioRecurrente.objects.get()
        self.assertEqual(servicio.sucursal, self.local)
        self.assertEqual(servicio.categoria, categoria)
        self.assertEqual(servicio.dia_pago, 15)
        self.assertTrue(servicio.observaciones.startswith("[AURORA]"))

        # Si intenta crear el mismo nombre activo, advierte posible duplicado
        self.token = self.client.get(self.url).context["token"]
        segunda = self.enviar(modo="servicios", mensaje="Servicio recurrente Internet $600 día 15")
        self.assertContains(segunda, "Aviso de posible duplicado")

    def test_servicio_recurrente_bimestral_exige_primer_vencimiento(self):
        self.usuario.perfil.finanzas = True
        self.usuario.perfil.save()
        CategoriaGasto.objects.create(nombre="Energía", empresa=self.empresa)
        self.proponer.return_value = SimpleNamespace(
            name="registrar_servicio_recurrente",
            arguments=json.dumps({
                "nombre": "Luz CFE", "categoria": "Energía",
                "monto_estimado": "1200.00", "dia_pago": 20, "intervalo_meses": 2,
            }),
        )
        respuesta = self.enviar(modo="servicios", mensaje="Servicio Luz CFE bimestral $1200 día 20")
        self.assertContains(respuesta, "primer pago")
        self.assertNotIn("confirmacion", respuesta.context)
        self.assertFalse(ServicioRecurrente.objects.exists())

    def test_cierre_caja_consulta_y_corte_con_confirmacion_e_idempotencia(self):
        self.usuario.perfil.inventario = False
        self.usuario.perfil.ventas = True
        self.usuario.perfil.save()
        Venta.objects.create(
            sucursal=self.local, usuario=self.usuario,
            estado=Venta.EstadoVenta.CONFIRMADA,
            total=Decimal("300.00"), efectivo=Decimal("200.00"), tarjeta=Decimal("100.00"),
            fecha_hora=timezone.now(),
        )
        # Consultar estado del cierre de caja
        self.proponer.return_value = SimpleNamespace(name="consultar_estado_cierre_caja", arguments="{}")
        estado = self.enviar(modo="cierre_caja", mensaje="¿Cómo va el cierre de caja?")
        self.assertContains(estado, "Ventas pendientes de corte: 1")
        self.assertContains(estado, "$300.00")
        self.assertContains(estado, "Efectivo: $200.00")

        # Registrar corte con confirmación e idempotencia (fondo de cambio por defecto = 1000.00)
        from apps.ventas.caja_config import FONDO_CAMBIO
        contado = Decimal("200.00") + FONDO_CAMBIO + Decimal("15.00")
        self.token = self.client.get(self.url).context["token"]
        self.proponer.return_value = SimpleNamespace(
            name="registrar_corte_caja",
            arguments=json.dumps({"efectivo_contado": str(contado)}),
        )
        propuesta = self.enviar(modo="cierre_caja", mensaje=f"Cierre de caja, conté ${contado}")
        self.assertContains(propuesta, "Corte de caja manual")
        self.assertContains(propuesta, "sobrante")
        self.assertContains(propuesta, "$15.00")
        self.assertFalse(CorteCaja.objects.exists())

        token = propuesta.context["confirmacion"]
        for _ in range(2):
            confirmada = self.enviar(token=token)
            self.assertContains(confirmada, "Corte de caja registrado")
        self.assertEqual(CorteCaja.objects.count(), 1)
        self.assertIsNotNone(Venta.objects.get().corte_caja_id)

        # Ya sin ventas pendientes, rechaza un nuevo corte antes de confirmar
        self.token = self.client.get(self.url).context["token"]
        vacia = self.enviar(modo="cierre_caja", mensaje="Cierre de caja, conté $1000")
        self.assertContains(vacia, "No hay ventas pendientes de corte")
        self.assertNotIn("confirmacion", vacia.context)

    def test_cierre_inventario_pendientes_lote_y_bloqueo_finalizado(self):
        variante = self.preparar_inventario_inicial()
        # Consultar pendientes
        self.proponer.return_value = SimpleNamespace(
            name="consultar_pendientes_cierre_inventario", arguments="{}",
        )
        pend = self.enviar(modo="cierre_inventario", mensaje="¿Qué falta por contar hoy?")
        self.assertContains(pend, "Contados hoy: 0 de 1")
        self.assertContains(pend, "Helado - Sabor Centro")

        # Registrar conteo en lote con tabla de diferencias y confirmación
        self.token = self.client.get(self.url).context["token"]
        self.proponer.return_value = SimpleNamespace(
            name="registrar_cierre_inventario_lote",
            arguments=json.dumps({"conteos": [
                {"producto": "Helado", "variante": "Sabor Centro", "cantidad_fisica": "8"},
            ]}),
        )
        propuesta = self.enviar(modo="cierre_inventario", mensaje="Helado Sabor Centro 8")
        self.assertContains(propuesta, "Resumen de cierre de inventario")
        self.assertContains(propuesta, "-2")
        self.assertFalse(InventarioDiario.objects.exists())

        confirmada = self.enviar(token=propuesta.context["confirmacion"])
        self.assertContains(confirmada, "Cierre de inventario registrado (1 variantes)")
        self.assertContains(confirmada, "Todas las variantes controladas de hoy quedaron contadas")
        registro = InventarioDiario.objects.get(sucursal=self.local, variante=variante)
        self.assertEqual(registro.cantidad, Decimal("8"))
        self.assertEqual(registro.usuario, self.usuario)

        # Si el cierre diario ya fue finalizado, rechaza nuevos conteos
        CierreDiario.objects.create(
            sucursal=self.local, fecha=timezone.localdate(),
            estado=CierreDiario.Estado.COMPLETADO, responsable=self.usuario,
        )
        self.token = self.client.get(self.url).context["token"]
        bloqueado = self.enviar(modo="cierre_inventario", mensaje="Helado Sabor Centro 9")
        self.assertContains(bloqueado, "ya fue finalizado")
        self.assertNotIn("confirmacion", bloqueado.context)

    def test_coincidencia_difusa_resuelve_plural_y_typo_copa_fiesta(self):
        corte = InventarioInicialAutorizado.objects.create(
            sucursal=self.local, usuario=self.usuario,
            estado=InventarioInicialAutorizado.Estado.AUTORIZADO,
            fecha_corte=timezone.now() - timezone.timedelta(minutes=5),
        )
        producto = Producto.objects.create(
            empresa=self.empresa, nombre="Copa fiesta", controlar_inventario=True,
        )
        variante = VarianteProducto.objects.create(producto=producto, nombre="Copa fiesta sencilla")
        InventarioInicialDetalle.objects.create(inventario=corte, variante=variante, cantidad=Decimal("7"))
        self.proponer.return_value = SimpleNamespace(
            name="consultar_existencias", arguments='{"producto":"copas fiesas"}',
        )
        respuesta = self.enviar(mensaje="¿Cuántas copas fiesas hay?")
        self.assertContains(respuesta, "Copa fiesta - Copa fiesta sencilla")
        self.assertContains(respuesta, "7")

    def test_crear_producto_pide_precio_faltante(self):
        self.usuario.perfil.administracion = True
        self.usuario.perfil.save()
        self.proponer.return_value = SimpleNamespace(
            name="crear_producto_con_existencias",
            arguments='{"producto":"Paleta","variante":"Fresa","unidad":"unidad","cantidad":"3"}',
        )
        self.assertContains(self.enviar(), "Faltan datos: precio_venta")
        self.assertFalse(Producto.objects.filter(nombre="Paleta").exists())

    def test_crear_producto_exige_inventario_inicial(self):
        self.usuario.perfil.administracion = True
        self.usuario.perfil.save()
        self.proponer.return_value = SimpleNamespace(
            name="crear_producto_con_existencias",
            arguments='{"producto":"Paleta","variante":"Fresa","unidad":"unidad","cantidad":"3","precio_venta":"29.50"}',
        )
        respuesta = self.enviar()
        self.assertContains(respuesta, "necesita un inventario inicial autorizado")
        self.assertNotIn("confirmacion", respuesta.context)
        self.assertFalse(Producto.objects.filter(nombre="Paleta").exists())

    def test_crear_producto_no_duplica_nombre(self):
        self.preparar_inventario_inicial()
        self.usuario.perfil.administracion = True
        self.usuario.perfil.save()
        self.proponer.return_value = SimpleNamespace(
            name="crear_producto_con_existencias",
            arguments='{"producto":"helado","variante":"Nueva","unidad":"unidad","cantidad":"3","precio_venta":"29.50"}',
        )
        respuesta = self.enviar()
        self.assertContains(respuesta, "Ya existe un producto")
        self.assertNotIn("confirmacion", respuesta.context)
        self.assertFalse(VarianteProducto.objects.filter(nombre="Nueva").exists())

    def test_rechaza_consulta_de_otra_empresa(self):
        self.proponer.return_value = SimpleNamespace(name="listar_productos", arguments='{}')
        respuesta = self.enviar(mensaje="¿Qué productos tiene la otra empresa?")
        self.assertContains(respuesta, "Solo puedo consultar u operar en la empresa y sucursal activas")
        self.assertNotContains(respuesta, "Productos disponibles")
        self.proponer.assert_not_called()

    def test_rechaza_consulta_de_otra_sucursal(self):
        sucursal_sur = Sucursal.objects.create(nombre="Sur", empresa=self.empresa)
        sucursal_sur.usuarios.add(self.usuario)
        self.proponer.return_value = SimpleNamespace(name="listar_productos", arguments='{}')
        for pregunta in (
            "¿Qué productos hay en otra sucursal?",
            "¿Qué productos hay en sucursal 3?",
            "¿Qué productos hay en la sucursal Sur?",
        ):
            self.token = self.client.get(self.url).context["token"]
            respuesta = self.enviar(mensaje=pregunta)
            self.assertContains(respuesta, "Solo puedo consultar u operar en la empresa y sucursal activas")
            self.assertNotContains(respuesta, "Productos disponibles")
        self.proponer.assert_not_called()

    def test_permite_consulta_en_sucursal_activa_con_frase_natural(self):
        self.proponer.return_value = SimpleNamespace(name="listar_productos", arguments='{}')
        respuesta = self.enviar(mensaje="¿Qué productos tengo disponibles en esta sucursal hoy?")
        self.assertContains(respuesta, "Productos disponibles (1-1 de 1) — Centro")

    def test_rechaza_establecer_inventario_inicial_como_recepcion(self):
        self.preparar_inventario_inicial()
        self.proponer.return_value = SimpleNamespace(
            name="recibir_existencias",
            arguments='{"producto":"Helado","variante":"Sabor Centro","cantidad":"30"}',
        )
        respuesta = self.enviar(mensaje="Pon como inventario inicial 30 unidades de Helado Sabor Centro")
        self.assertContains(respuesta, "no puede establecer ni autorizar inventario inicial")
        self.assertNotIn("confirmacion", respuesta.context)
        self.assertFalse(MovimientoInventario.objects.exists())

    def test_confirmacion_muestra_resumen_y_permite_cancelar_sin_guardar(self):
        variante = self.preparar_inventario_inicial()
        self.proponer.return_value = SimpleNamespace(
            name="recibir_existencias",
            arguments='{"producto":"Helado","variante":"Sabor Centro","cantidad":"2.5"}',
        )
        propuesta = self.enviar(mensaje="Recibe 2.5 de Helado Sabor Centro")
        self.assertContains(propuesta, "Resumen — Revisa antes de confirmar")
        self.assertContains(propuesta, "Saldo actual")
        self.assertContains(propuesta, "Saldo estimado al confirmar")
        self.assertContains(propuesta, "12.5")
        self.assertContains(propuesta, "Volver al chat")
        # Cancelar volviendo al chat no ejecuta movimientos
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertFalse(MovimientoInventario.objects.filter(variante=variante).exists())
        # Al confirmar con su token sí registra e informa saldo anterior y nuevo saldo
        confirmada = self.enviar(token=propuesta.context["confirmacion"])
        self.assertContains(confirmada, "Saldo anterior:")
        self.assertContains(confirmada, "Nuevo saldo:")
        self.assertEqual(MovimientoInventario.objects.filter(variante=variante).count(), 1)
        self.assertTrue(
            MovimientoInventario.objects.get(variante=variante).observaciones.startswith("[AURORA]")
        )

    def test_recibir_existencias_no_cruza_empresas(self):
        self.preparar_inventario_inicial()
        self.proponer.return_value = SimpleNamespace(
            name="recibir_existencias",
            arguments='{"producto":"Helado","variante":"Sabor Norte","cantidad":"2.5"}',
        )
        respuesta = self.enviar()
        self.assertContains(respuesta, "producto y variante únicos y activos")
        self.assertNotIn("confirmacion", respuesta.context)
        self.assertFalse(MovimientoInventario.objects.exists())

    def test_recibir_existencias_rechaza_unidad_distinta(self):
        self.preparar_inventario_inicial()
        self.proponer.return_value = SimpleNamespace(
            name="recibir_existencias",
            arguments='{"producto":"Helado","variante":"Sabor Centro","cantidad":"2.5","unidad":"l"}',
        )
        respuesta = self.enviar()
        self.assertContains(respuesta, "La unidad de inventario")
        self.assertNotIn("confirmacion", respuesta.context)
        self.assertFalse(MovimientoInventario.objects.exists())

    def test_id_no_admite_otro_mensaje(self):
        self.enviar()
        self.assertEqual(self.enviar(mensaje="Otro producto").status_code, 403)
        self.proponer.assert_called_once()

    def test_anonimo(self):
        self.client.logout()
        self.assertEqual(self.enviar().status_code, 302)
        self.proponer.assert_not_called()

    def test_sin_modulo(self):
        self.usuario.perfil.inventario = False
        self.usuario.perfil.save()
        self.assertEqual(self.enviar().status_code, 403)
        self.proponer.assert_not_called()

    def test_sin_acceso_a_sucursal(self):
        self.local.usuarios.remove(self.usuario)
        self.assertEqual(self.enviar().status_code, 302)
        self.proponer.assert_not_called()

    def test_formulario_de_otra_empresa(self):
        self.seleccionar(self.otro)
        self.assertEqual(self.enviar().status_code, 400)
        self.proponer.assert_not_called()

    def test_argumentos_estrictos(self):
        self.proponer.return_value.arguments = '{"producto":"Helado","empresa_id":2}'
        self.assertContains(self.enviar(), "Datos inválidos")

    def test_herramienta_desconocida(self):
        self.proponer.return_value.name = "ejecutar_sql"
        self.assertContains(self.enviar(), "No puedo realizar")
        self.assertEqual(OperacionAgente.objects.get().estado, "error")

    def test_error_proveedor(self):
        self.proponer.side_effect = OpenAIError("privado")
        respuesta = self.enviar()
        self.assertContains(respuesta, "no está disponible")
        self.assertNotContains(respuesta, "privado")

    def preparar_escritura(self, funcion):
        herramienta = Herramienta("Prueba", ConsultaExistencias, funcion, ("inventario",), escritura=True)
        self.enterContext(patch.dict(HERRAMIENTAS, prueba=herramienta))
        self.proponer.return_value.name = "prueba"
        respuesta = self.enviar(confirmar="1")
        self.assertContains(respuesta, "Confirmar operación")
        return respuesta.context["confirmacion"]

    def test_confirmar_una_sola_vez(self):
        ejecutar = Mock(return_value="Aplicada")
        token = self.preparar_escritura(ejecutar)
        ejecutar.assert_not_called()
        for _ in range(2):
            self.assertContains(self.enviar(token=token, producto="Otro"), "Aplicada")
        ejecutar.assert_called_once_with(self.usuario, self.local, ConsultaExistencias(producto="Helado"))
        self.assertIsNotNone(OperacionAgente.objects.get().confirmada)

    def test_revocacion_antes_de_confirmar(self):
        ejecutar = Mock()
        token = self.preparar_escritura(ejecutar)
        self.usuario.perfil.inventario = False
        self.usuario.perfil.save()
        self.assertEqual(self.enviar(token=token).status_code, 403)
        ejecutar.assert_not_called()

    def test_fallo_revierte_escritura(self):
        def fallar(usuario, sucursal, datos):
            Sucursal.objects.filter(pk=sucursal.pk).update(nombre="Cambio")
            raise ValueError("privado")

        token = self.preparar_escritura(fallar)
        self.assertContains(self.enviar(token=token), "No se pudo")
        self.local.refresh_from_db()
        self.assertEqual(self.local.nombre, "Centro")
        self.assertEqual(OperacionAgente.objects.get().estado, "error")


class ProveedorTests(SimpleTestCase):
    @patch.dict(os.environ, AGENTE_API_KEY="prueba", AGENTE_MODELO="gpt-6-luna")
    @patch("httpx.Client.send")
    def test_sdk_solo_envia_mensaje_y_herramientas(self, enviar):
        funcion = {"name": "consultar_existencias", "arguments": '{"producto":"Helado"}'}
        enviar.side_effect = lambda request, **kwargs: httpx.Response(200, request=request, json={
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": "1", "type": "function", "function": funcion}],
            }}],
        })
        llamada = proponer("¿Cuánto Helado queda?", HERRAMIENTAS)
        self.assertEqual(llamada.name, funcion["name"])
        payload = json.loads(enviar.call_args.args[0].content)
        self.assertEqual(payload["model"], "gpt-6-luna")
        self.assertEqual(payload["reasoning_effort"], "none")
        self.assertFalse(payload["store"])
        self.assertEqual(payload["messages"][-1]["content"], "¿Cuánto Helado queda?")
        esquema = next(
            herramienta["function"]["parameters"] for herramienta in payload["tools"]
            if herramienta["function"]["name"] == "consultar_existencias"
        )
        self.assertEqual(list(esquema["properties"]), ["producto"])
        self.assertFalse(esquema["additionalProperties"])
        proponer("Agrega 13 unidades", HERRAMIENTAS, {
            "producto": "Helado", "variante": "Sabor Centro", "unidad": "unidad",
        })
        seguimiento = json.loads(enviar.call_args.args[0].content)
        self.assertIn("Sabor Centro", seguimiento["messages"][1]["content"])
        self.assertEqual(seguimiento["messages"][-1]["content"], "Agrega 13 unidades")
