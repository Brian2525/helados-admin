import json
import os
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from openai import OpenAIError

from apps.core.agente.herramientas import ConsultaExistencias, HERRAMIENTAS, Herramienta
from apps.core.agente.services import proponer
from apps.core.models import OperacionAgente
from apps.inventario.models import Producto, VarianteProducto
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
    @patch.dict(os.environ, AGENTE_API_KEY="prueba", AGENTE_MODELO="modelo-prueba")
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
        self.assertEqual(payload["model"], "modelo-prueba")
        self.assertFalse(payload["store"])
        self.assertEqual(payload["messages"][-1]["content"], "¿Cuánto Helado queda?")
        esquema = payload["tools"][0]["function"]["parameters"]
        self.assertEqual(list(esquema["properties"]), ["producto"])
        self.assertFalse(esquema["additionalProperties"])
