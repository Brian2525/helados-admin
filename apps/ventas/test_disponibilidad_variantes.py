import json
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.inventario.models import (
    InventarioDiario,
    InventarioInicialAutorizado,
    InventarioInicialDetalle,
    Producto,
    Receta,
    VarianteProducto,
)
from apps.inventario.services_alertas import obtener_alertas_inventario
from apps.inventario.services import existencia_teorica_diaria
from apps.sucursales.acceso import EMPRESA_ACTIVA
from apps.sucursales.models import Empresa, Sucursal
from apps.usuarios.models import EmpresaUsuario, PerfilUsuario
from apps.ventas.models import (
    VarianteSucursalDeshabilitada,
    Venta,
    VentaDetalle,
)


class DisponibilidadVariantesSucursalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_a = User.objects.create_user(username="admin_a", password="secret")
        cls.admin_b = User.objects.create_user(username="admin_b", password="secret")
        cls.operador_a = User.objects.create_user(username="operador_a", password="secret")
        cls.vendedor_solo = User.objects.create_user(username="vendedor_solo", password="secret")
        cls.multi_owner = User.objects.create_user(username="multi_owner", password="secret")
        cls.superuser = User.objects.create_superuser(username="super_disp", password="secret")

        PerfilUsuario.objects.filter(usuario=cls.operador_a).update(ventas=True, administracion=False)
        PerfilUsuario.objects.filter(usuario=cls.vendedor_solo).update(ventas=True, administracion=False)

        cls.empresa_a = Empresa.objects.create(nombre="Heladería A", propietario=cls.admin_a)
        cls.empresa_b = Empresa.objects.create(nombre="Heladería B", propietario=cls.admin_b)

        EmpresaUsuario.objects.create(
            empresa=cls.empresa_a,
            usuario=cls.operador_a,
            rol=EmpresaUsuario.Rol.OPERADOR,
        )
        EmpresaUsuario.objects.create(
            empresa=cls.empresa_a,
            usuario=cls.multi_owner,
            rol=EmpresaUsuario.Rol.ADMINISTRADOR,
        )
        EmpresaUsuario.objects.create(
            empresa=cls.empresa_b,
            usuario=cls.multi_owner,
            rol=EmpresaUsuario.Rol.ADMINISTRADOR,
        )

        cls.sucursal_a1 = Sucursal.objects.create(nombre="Sucursal A1", empresa=cls.empresa_a)
        cls.sucursal_a2 = Sucursal.objects.create(nombre="Sucursal A2", empresa=cls.empresa_a)
        cls.sucursal_b1 = Sucursal.objects.create(nombre="Sucursal B1", empresa=cls.empresa_b)

        cls.sucursal_a1.usuarios.add(cls.operador_a, cls.vendedor_solo)
        cls.sucursal_a2.usuarios.add(cls.operador_a)

        cls.helado = Producto.objects.create(nombre="Helado suave", empresa=cls.empresa_a, controlar_inventario=False)
        cls.vainilla = VarianteProducto.objects.create(
            producto=cls.helado, nombre="Vainilla", precio_venta=Decimal("20.00")
        )
        cls.chocolate = VarianteProducto.objects.create(
            producto=cls.helado, nombre="Chocolate", precio_venta=Decimal("22.00")
        )
        cls.combinado = VarianteProducto.objects.create(
            producto=cls.helado, nombre="Combinado", precio_venta=Decimal("24.00")
        )
        cls.inactiva_global = VarianteProducto.objects.create(
            producto=cls.helado, nombre="Menta", precio_venta=Decimal("25.00"), activo=False
        )

        cls.paleta = Producto.objects.create(nombre="Paleta", empresa=cls.empresa_a, controlar_inventario=False)
        cls.paleta_limon = VarianteProducto.objects.create(
            producto=cls.paleta, nombre="Limón", precio_venta=Decimal("15.00")
        )

        cls.url_admin = reverse("ventas:disponibilidad_variantes")
        cls.url_pos = reverse("ventas:pos_nueva_venta")
        cls.url_cobro = reverse("ventas:pos_cobro")
        cls.url_sync = reverse("ventas:pos_sincronizar")
        cls.url_promos = reverse("ventas:pos_calcular_promociones")

    def _iniciar_sesion(self, usuario, *, empresa=None, sucursal=None, establecer_empresa=False):
        self.client.force_login(usuario)
        sesion = self.client.session
        if establecer_empresa or empresa is not None:
            sesion[EMPRESA_ACTIVA] = empresa.pk if empresa is not None else None
        if sucursal is not None:
            sesion["sucursal_activa_id"] = sucursal.pk
        sesion.save()

    def _catalogo_pos(self, usuario, sucursal, *, empresa=None, offline_key=None):
        self._iniciar_sesion(usuario, empresa=empresa, sucursal=sucursal)
        url = self.url_pos if not offline_key else f"{self.url_pos}?offline={offline_key}"
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 200)
        return respuesta, respuesta.context["catalogo_pos"]

    def test_deshabilitar_chocolate_y_combinado_en_sucursal_sin_afectar_otras(self):
        self._iniciar_sesion(self.admin_a, empresa=self.empresa_a, sucursal=self.sucursal_a1)

        respuesta = self.client.post(
            self.url_admin,
            {
                "sucursal": self.sucursal_a1.pk,
                "variantes_mostradas": [
                    self.vainilla.pk,
                    self.chocolate.pk,
                    self.combinado.pk,
                    self.paleta_limon.pk,
                ],
                "variantes_habilitadas": [
                    self.vainilla.pk,
                    self.paleta_limon.pk,
                ],
            },
        )
        self.assertRedirects(
            respuesta,
            f"{self.url_admin}?sucursal={self.sucursal_a1.pk}",
            fetch_redirect_response=False,
        )

        # Solo se almacenan las 2 excepciones de sucursal_a1
        excepciones = set(
            VarianteSucursalDeshabilitada.objects.values_list("sucursal_id", "variante_id")
        )
        self.assertEqual(
            excepciones,
            {
                (self.sucursal_a1.pk, self.chocolate.pk),
                (self.sucursal_a1.pk, self.combinado.pk),
            },
        )

        # En Sucursal A1 solo aparece Vainilla para Helado suave
        resp_a1, cat_a1 = self._catalogo_pos(self.admin_a, self.sucursal_a1, empresa=self.empresa_a)
        variantes_a1 = [v["nombre"] for v in cat_a1[str(self.helado.pk)]["variantes"]]
        self.assertEqual(variantes_a1, ["Vainilla"])
        self.assertContains(
            resp_a1,
            '<div class="text-xs text-gray-500 mt-1">1 opción</div>',
            html=True,
        )

        # Otra sucursal de A comparte el catálogo; B no ve el producto de A.
        _, cat_a2 = self._catalogo_pos(self.admin_a, self.sucursal_a2, empresa=self.empresa_a)
        self.assertEqual(
            [v["nombre"] for v in cat_a2[str(self.helado.pk)]["variantes"]],
            ["Chocolate", "Combinado", "Vainilla"],
        )

        _, cat_b1 = self._catalogo_pos(self.admin_b, self.sucursal_b1, empresa=self.empresa_b)
        self.assertNotIn(str(self.helado.pk), cat_b1)

    def test_rehabilitar_variante_la_devuelve_al_pos_y_nuevas_variantes_quedan_habilitadas(self):
        VarianteSucursalDeshabilitada.objects.create(
            sucursal=self.sucursal_a1, variante=self.chocolate
        )
        VarianteSucursalDeshabilitada.objects.create(
            sucursal=self.sucursal_a1, variante=self.combinado
        )

        # Nueva variante activa creada posteriormente queda habilitada por defecto
        fresa = VarianteProducto.objects.create(
            producto=self.helado, nombre="Fresa", precio_venta=Decimal("21.00")
        )

        # Guardar formulario donde solo se mostraban las variantes anteriores NO deshabilita Fresa
        self._iniciar_sesion(self.admin_a, empresa=self.empresa_a)
        self.client.post(
            self.url_admin,
            {
                "sucursal": self.sucursal_a1.pk,
                "variantes_mostradas": [
                    self.vainilla.pk,
                    self.chocolate.pk,
                    self.combinado.pk,
                    self.paleta_limon.pk,
                ],
                "variantes_habilitadas": [
                    self.vainilla.pk,
                    self.chocolate.pk,  # Rehabilitada
                    self.paleta_limon.pk,
                ],
            },
        )

        self.assertFalse(
            VarianteSucursalDeshabilitada.objects.filter(
                sucursal=self.sucursal_a1, variante=self.chocolate
            ).exists()
        )
        self.assertFalse(
            VarianteSucursalDeshabilitada.objects.filter(
                sucursal=self.sucursal_a1, variante=fresa
            ).exists()
        )
        self.assertTrue(
            VarianteSucursalDeshabilitada.objects.filter(
                sucursal=self.sucursal_a1, variante=self.combinado
            ).exists()
        )

        _, cat_a1 = self._catalogo_pos(self.admin_a, self.sucursal_a1, empresa=self.empresa_a)
        self.assertEqual(
            [v["nombre"] for v in cat_a1[str(self.helado.pk)]["variantes"]],
            ["Chocolate", "Fresa", "Vainilla"],
        )

    def test_deshabilitar_todas_las_variantes_oculta_producto_y_respeta_inactividad_global(self):
        self._iniciar_sesion(self.admin_a, empresa=self.empresa_a)
        self.client.post(
            self.url_admin,
            {
                "sucursal": self.sucursal_a1.pk,
                "variantes_mostradas": [
                    self.vainilla.pk,
                    self.chocolate.pk,
                    self.combinado.pk,
                    self.paleta_limon.pk,
                ],
                "variantes_habilitadas": [self.paleta_limon.pk],
            },
        )

        resp_a1, cat_a1 = self._catalogo_pos(self.admin_a, self.sucursal_a1, empresa=self.empresa_a)
        self.assertNotIn(str(self.helado.pk), cat_a1)
        self.assertIn(str(self.paleta.pk), cat_a1)
        self.assertNotContains(resp_a1, "Helado suave")
        self.assertContains(resp_a1, "Paleta")

        # Sucursal A2 conserva Helado suave y nunca incluye la variante inactiva globalmente
        _, cat_a2 = self._catalogo_pos(self.admin_a, self.sucursal_a2, empresa=self.empresa_a)
        self.assertIn(str(self.helado.pk), cat_a2)
        ids_a2 = {v["id"] for v in cat_a2[str(self.helado.pk)]["variantes"]}
        self.assertNotIn(self.inactiva_global.pk, ids_a2)

        # La vista administrativa tampoco ofrece variantes inactivas globalmente
        vista_admin = self.client.get(f"{self.url_admin}?sucursal={self.sucursal_a1.pk}")
        self.assertNotContains(vista_admin, "Menta")
        self.assertContains(vista_admin, "Oculto en POS")

    def test_django_rechaza_ventas_en_linea_y_carritos_anteriores_de_variante_deshabilitada(self):
        # Venta histórica registrada antes de deshabilitar Chocolate
        venta_historica = Venta.objects.create(
            sucursal=self.sucursal_a1,
            usuario=self.operador_a,
            metodo_pago=Venta.MetodoPago.EFECTIVO,
            subtotal=Decimal("22.00"),
            total=Decimal("22.00"),
            efectivo=Decimal("22.00"),
            monto_recibido=Decimal("22.00"),
        )
        VentaDetalle.objects.create(
            venta=venta_historica,
            variante=self.chocolate,
            cantidad=Decimal("1"),
            precio_unitario=Decimal("22.00"),
        )

        # Cajero arma carrito en línea con Chocolate antes de que admin la deshabilite
        self._iniciar_sesion(self.operador_a, empresa=self.empresa_a, sucursal=self.sucursal_a1)
        items_chocolate = json.dumps([
            {"variante_id": self.chocolate.pk, "cantidad": "1", "modificadores_ids": []}
        ])
        resp_carrito = self.client.post(
            self.url_pos,
            {"sucursal_id": self.sucursal_a1.pk, "items_json": items_chocolate},
        )
        self.assertRedirects(resp_carrito, self.url_cobro, fetch_redirect_response=False)
        self.assertIn("pos_venta", self.client.session)

        # Administrador deshabilita Chocolate en Sucursal A1
        VarianteSucursalDeshabilitada.objects.create(
            sucursal=self.sucursal_a1, variante=self.chocolate
        )

        # 1. Intentar cobrar el carrito anterior en POSCobroView (GET y POST) es rechazado
        resp_cobro_post = self.client.post(
            self.url_cobro,
            {"forma_pago": "efectivo", "monto_recibido": "50.00"},
        )
        self.assertRedirects(resp_cobro_post, self.url_pos, fetch_redirect_response=False)
        self.assertNotIn("pos_venta", self.client.session)
        self.assertEqual(Venta.objects.count(), 1)  # Solo existe la venta histórica

        # 2. Cálculo AJAX y POST en POSNuevaVentaView rechazan Chocolate en A1
        resp_calc = self.client.post(
            self.url_pos,
            {
                "sucursal_id": self.sucursal_a1.pk,
                "items_json": items_chocolate,
                "accion": "calcular",
            },
        )
        self.assertEqual(resp_calc.status_code, 400)
        self.assertIn("error", resp_calc.json())

        resp_submit = self.client.post(
            self.url_pos,
            {"sucursal_id": self.sucursal_a1.pk, "items_json": items_chocolate},
        )
        self.assertRedirects(resp_submit, self.url_pos, fetch_redirect_response=False)
        self.assertNotIn("pos_venta", self.client.session)

        # 3. POSCalcularPromocionesView también rechaza Chocolate en A1
        resp_promos = self.client.post(
            self.url_promos,
            {f"cantidad_{self.chocolate.pk}": "1"},
        )
        self.assertEqual(resp_promos.status_code, 400)

        # 4. VentaCreateView manual también rechaza Chocolate en A1
        resp_manual = self.client.post(
            reverse("ventas:venta_create"),
            {
                "sucursal": self.sucursal_a1.pk,
                "fecha_hora": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
                "descuento": "0.00",
                "efectivo": "22.00",
                "tarjeta": "0.00",
                "observaciones": "",
                "detalles-TOTAL_FORMS": "1",
                "detalles-INITIAL_FORMS": "0",
                "detalles-MIN_NUM_FORMS": "1",
                "detalles-MAX_NUM_FORMS": "1000",
                "detalles-0-variante": self.chocolate.pk,
                "detalles-0-cantidad": "1",
                "detalles-0-precio_unitario": "22.00",
            },
        )
        self.assertEqual(resp_manual.status_code, 200)
        self.assertEqual(Venta.objects.count(), 1)

        # 5. En Sucursal A2 el mismo operador SÍ puede vender Chocolate
        self._iniciar_sesion(self.operador_a, empresa=self.empresa_a, sucursal=self.sucursal_a2)
        resp_a2 = self.client.post(
            self.url_pos,
            {
                "sucursal_id": self.sucursal_a2.pk,
                "items_json": items_chocolate,
                "accion": "calcular",
            },
        )
        self.assertEqual(resp_a2.status_code, 200)
        self.assertEqual(resp_a2.json()["total"], "22.00")

        # 6. La venta histórica en A1 permanece intacta
        venta_historica.refresh_from_db()
        self.assertEqual(venta_historica.detalles.count(), 1)
        self.assertEqual(venta_historica.detalles.get().variante_id, self.chocolate.pk)

    def test_catalogo_offline_se_actualiza_y_venta_pendiente_sincroniza_una_sola_vez(self):
        clave_a1 = f"{self.operador_a.pk}:{self.empresa_a.pk}:{self.sucursal_a1.pk}"

        # 1. Al descargar catálogo offline inicial, Chocolate está disponible en A1
        _, cat_inicial = self._catalogo_pos(
            self.operador_a, self.sucursal_a1, empresa=self.empresa_a, offline_key=clave_a1
        )
        ids_iniciales = {v["id"] for v in cat_inicial[str(self.helado.pk)]["variantes"]}
        self.assertIn(self.chocolate.pk, ids_iniciales)

        # 2. Dispositivo registra una venta offline con Chocolate mientras no hay internet
        venta_offline = {
            "uuid": str(uuid4()),
            "usuario_id": self.operador_a.pk,
            "sucursal_id": self.sucursal_a1.pk,
            "fecha_hora": (timezone.now() - timedelta(minutes=30)).isoformat(),
            "items": [
                {"variante_id": self.chocolate.pk, "cantidad": "2", "modificadores_ids": []}
            ],
            "subtotal": "44.00",
            "descuento": "0.00",
            "total": "44.00",
            "metodo_pago": "efectivo",
            "monto_recibido": "50.00",
        }

        # 3. Antes de reconectar, un administrador deshabilita Chocolate en Sucursal A1
        VarianteSucursalDeshabilitada.objects.create(
            sucursal=self.sucursal_a1, variante=self.chocolate
        )

        # 4. Al reconectar, el catálogo offline descargado ya refleja la nueva disponibilidad
        _, cat_actualizado = self._catalogo_pos(
            self.operador_a, self.sucursal_a1, empresa=self.empresa_a, offline_key=clave_a1
        )
        ids_actualizados = {v["id"] for v in cat_actualizado[str(self.helado.pk)]["variantes"]}
        self.assertNotIn(self.chocolate.pk, ids_actualizados)
        self.assertIn(self.vainilla.pk, ids_actualizados)

        # 5. La venta offline pendiente con Chocolate se sincroniza correctamente y sin duplicarse
        respuestas = [
            self.client.post(
                self.url_sync,
                data=json.dumps(venta_offline),
                content_type="application/json",
            )
            for _ in range(3)
        ]
        self.assertTrue(all(r.status_code == 200 for r in respuestas))
        self.assertEqual(len({r.json()["venta_id"] for r in respuestas}), 1)
        self.assertEqual(Venta.objects.filter(offline_uuid=venta_offline["uuid"]).count(), 1)
        venta = Venta.objects.get(offline_uuid=venta_offline["uuid"])
        self.assertEqual(venta.total, Decimal("44.00"))
        self.assertEqual(venta.detalles.get().variante_id, self.chocolate.pk)

    def test_sincronizacion_rechaza_variante_ajena_y_no_revela_uuid_de_otra_empresa(self):
        producto_b = Producto.objects.create(nombre="Producto B", empresa=self.empresa_b)
        variante_b = VarianteProducto.objects.create(
            producto=producto_b, nombre="Variante B", precio_venta=Decimal("20.00")
        )
        datos = {
            "uuid": str(uuid4()), "usuario_id": self.operador_a.pk,
            "sucursal_id": self.sucursal_a1.pk,
            "fecha_hora": (timezone.now() - timedelta(minutes=10)).isoformat(),
            "items": [{"variante_id": variante_b.pk, "cantidad": "1", "modificadores_ids": []}],
            "subtotal": "20.00", "descuento": "0.00", "total": "20.00",
            "metodo_pago": "efectivo", "monto_recibido": "20.00",
        }
        self._iniciar_sesion(self.operador_a, empresa=self.empresa_a, sucursal=self.sucursal_a1)
        respuesta = self.client.post(self.url_sync, data=json.dumps(datos), content_type="application/json")
        self.assertEqual(respuesta.status_code, 400)
        self.assertFalse(Venta.objects.filter(offline_uuid=datos["uuid"]).exists())

        datos["items"][0]["variante_id"] = self.vainilla.pk
        respuesta = self.client.post(self.url_sync, data=json.dumps(datos), content_type="application/json")
        self.assertEqual(respuesta.status_code, 200)

        self._iniciar_sesion(self.admin_b, empresa=self.empresa_b, sucursal=self.sucursal_b1)
        datos["usuario_id"] = self.admin_b.pk
        datos["sucursal_id"] = self.sucursal_b1.pk
        datos["items"][0]["variante_id"] = variante_b.pk
        respuesta = self.client.post(self.url_sync, data=json.dumps(datos), content_type="application/json")
        self.assertEqual(respuesta.status_code, 409)
        self.assertNotIn("venta_id", respuesta.json())
        self.assertEqual(Venta.objects.filter(offline_uuid=datos["uuid"]).count(), 1)

    def test_permisos_administrativos_y_aislamiento_entre_empresas(self):
        # Anónimo redirige a login
        self.assertEqual(self.client.get(self.url_admin).status_code, 302)

        # Operador y vendedor sin rol de administración reciben 403 en GET y POST
        for usuario in (self.operador_a, self.vendedor_solo):
            with self.subTest(usuario=usuario.username):
                self._iniciar_sesion(usuario, empresa=self.empresa_a, sucursal=self.sucursal_a1)
                self.assertEqual(self.client.get(self.url_admin).status_code, 403)
                self.assertEqual(
                    self.client.post(
                        self.url_admin,
                        {"sucursal": self.sucursal_a1.pk, "variantes_habilitadas": []},
                    ).status_code,
                    403,
                )

        # Usuario con perfil.administracion=True que solo es OPERADOR en Empresa A no puede gestionarla
        operador_con_perfil = User.objects.create_user(username="op_perfil_admin", password="secret")
        PerfilUsuario.objects.filter(usuario=operador_con_perfil).update(administracion=True)
        EmpresaUsuario.objects.create(
            empresa=self.empresa_a,
            usuario=operador_con_perfil,
            rol=EmpresaUsuario.Rol.OPERADOR,
        )
        self._iniciar_sesion(operador_con_perfil, empresa=self.empresa_a)
        self.assertEqual(self.client.get(self.url_admin).status_code, 403)

        # Admin de Empresa A no puede consultar ni modificar Sucursal B1 de Empresa B
        self._iniciar_sesion(self.admin_a, empresa=self.empresa_a, sucursal=self.sucursal_a2)
        resp_default = self.client.get(self.url_admin)
        self.assertEqual(resp_default.status_code, 200)
        # Respeta sucursal activa como selección inicial
        self.assertEqual(resp_default.context["sucursal_seleccionada"], self.sucursal_a2)
        self.assertNotContains(resp_default, "Sucursal B1")

        self.assertEqual(
            self.client.get(f"{self.url_admin}?sucursal={self.sucursal_b1.pk}").status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                self.url_admin,
                {
                    "sucursal": self.sucursal_b1.pk,
                    "variantes_mostradas": [self.chocolate.pk],
                    "variantes_habilitadas": [],
                },
            ).status_code,
            404,
        )
        self.assertFalse(
            VarianteSucursalDeshabilitada.objects.filter(sucursal=self.sucursal_b1).exists()
        )

        # Administrador de ambas empresas respeta empresa_activa_id en sesión
        self._iniciar_sesion(self.multi_owner, empresa=self.empresa_a)
        resp_multi = self.client.get(self.url_admin)
        self.assertEqual(resp_multi.status_code, 200)
        self.assertContains(resp_multi, "Sucursal A1")
        self.assertNotContains(resp_multi, "Sucursal B1")
        self.assertEqual(
            self.client.post(
                self.url_admin,
                {
                    "sucursal": self.sucursal_b1.pk,
                    "variantes_mostradas": [self.chocolate.pk],
                    "variantes_habilitadas": [],
                },
            ).status_code,
            404,
        )

        # Superusuario puede acceder y guardar
        self._iniciar_sesion(self.superuser)
        resp_super = self.client.get(f"{self.url_admin}?sucursal={self.sucursal_b1.pk}")
        self.assertEqual(resp_super.status_code, 200)
        self.assertEqual(resp_super.context["sucursal_seleccionada"], self.sucursal_b1)

    def test_variante_excluida_se_oculta_en_inventario_y_cierre_diario_de_esa_sucursal(self):
        base = Producto.objects.create(
            nombre="Helado base (Bolsas de helado)",
            empresa=self.empresa_a,
            tipo=Producto.TipoProducto.INSUMO,
            registrar_venta_diaria=False,
            controlar_inventario=True,
        )
        bolsa_vainilla = VarianteProducto.objects.create(
            producto=base, nombre="Bolsa helado de vainilla", precio_venta=Decimal("0.00")
        )
        bolsa_chocolate = VarianteProducto.objects.create(
            producto=base, nombre="Bolsa helado de chocolate", precio_venta=Decimal("0.00")
        )
        Receta.objects.create(
            variante_vendida=bolsa_vainilla,
            momento_consumo=Receta.MomentoConsumo.PREPARACION,
            activa=True,
        )
        Receta.objects.create(
            variante_vendida=bolsa_chocolate,
            momento_consumo=Receta.MomentoConsumo.PREPARACION,
            activa=True,
        )

        # La pantalla administrativa también permite deshabilitar insumos de inventario
        self._iniciar_sesion(self.admin_a, empresa=self.empresa_a, sucursal=self.sucursal_a1)
        resp_admin = self.client.get(f"{self.url_admin}?sucursal={self.sucursal_a1.pk}")
        self.assertContains(resp_admin, "Bolsa helado de chocolate")
        self.assertContains(resp_admin, "Bolsa helado de vainilla")

        self.client.post(
            self.url_admin,
            {
                "sucursal": self.sucursal_a1.pk,
                "variantes_mostradas": [bolsa_vainilla.pk, bolsa_chocolate.pk],
                "variantes_habilitadas": [bolsa_vainilla.pk],
            },
        )
        self.assertTrue(
            VarianteSucursalDeshabilitada.objects.filter(
                sucursal=self.sucursal_a1, variante=bolsa_chocolate
            ).exists()
        )

        # En Sucursal A1 desaparece de todas las pantallas operativas de inventario
        self._iniciar_sesion(self.superuser, empresa=self.empresa_a, sucursal=self.sucursal_a1)
        for url in (
            reverse("inventario:revisar_inventario"),
            reverse("inventario:cierre_inventario"),
            reverse("inventario:recepcion_list"),
            reverse("inventario:merma_list"),
            reverse("inventario:preparacion_list"),
            reverse("inventario:pos_movimiento_create"),
            reverse("inventario:pos_inventario_inicial"),
            f"{reverse('inventario:inventario_diario')}?sucursal={self.sucursal_a1.pk}",
        ):
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200)
                self.assertNotContains(resp, "Bolsa helado de chocolate")
                self.assertContains(resp, "Bolsa helado de vainilla")

        # Acceso directo por URL a recepción, merma y preparación de la variante excluida devuelve 404
        for nombre in (
            "inventario:recepcion_create",
            "inventario:merma_create",
            "inventario:preparacion_create",
        ):
            with self.subTest(bloqueo=nombre):
                self.assertEqual(
                    self.client.get(reverse(nombre, args=[bolsa_chocolate.pk])).status_code,
                    404,
                )

        # Cierre diario y alertas no exigen conteo de la variante excluida en A1
        ayer = timezone.localdate() - timedelta(days=1)
        corte = InventarioInicialAutorizado.objects.create(
            sucursal=self.sucursal_a1,
            usuario=self.superuser,
            estado=InventarioInicialAutorizado.Estado.AUTORIZADO,
            fecha_corte=timezone.now() - timedelta(days=2),
        )
        InventarioInicialDetalle.objects.create(
            inventario=corte, variante=bolsa_vainilla, cantidad=Decimal("10")
        )
        InventarioDiario.objects.create(
            sucursal=self.sucursal_a1,
            fecha=ayer,
            variante=bolsa_vainilla,
            cantidad=Decimal("10"),
            cantidad_teorica=Decimal("10"),
        )
        alertas = obtener_alertas_inventario(
            fecha=ayer,
            sucursales=Sucursal.objects.filter(pk=self.sucursal_a1.pk),
        )
        self.assertEqual(alertas["resumen"]["sin_conteo"], 0)

        InventarioDiario.objects.create(
            sucursal=self.sucursal_a1,
            fecha=timezone.localdate(),
            variante=bolsa_vainilla,
            cantidad=Decimal("10"),
            cantidad_teorica=Decimal("10"),
        )
        resp_cierre = self.client.get(reverse("ventas:cierre_diario_flow"))
        self.assertEqual(resp_cierre.status_code, 200)
        self.assertTrue(resp_cierre.context["inventario_completado"])

        # En Sucursal A2 la variante sigue apareciendo normalmente en inventario
        self._iniciar_sesion(self.superuser, empresa=self.empresa_a, sucursal=self.sucursal_a2)
        resp_a2 = self.client.get(reverse("inventario:revisar_inventario"))
        self.assertContains(resp_a2, "Bolsa helado de chocolate")
        self.assertContains(resp_a2, "Bolsa helado de vainilla")

<<<<<<< HEAD
    def test_reportes_de_inventario_no_incluyen_catalogo_de_otra_empresa(self):
        producto_a = Producto.objects.create(
            nombre="Insumo A", empresa=self.empresa_a, tipo="insumo", controlar_inventario=True,
        )
        variante_a = VarianteProducto.objects.create(producto=producto_a, nombre="A")
        producto_b = Producto.objects.create(
            nombre="Insumo B", empresa=self.empresa_b, tipo="insumo", controlar_inventario=True,
        )
        variante_b = VarianteProducto.objects.create(producto=producto_b, nombre="B")

        existencias = existencia_teorica_diaria(self.sucursal_a1, timezone.localdate())
        self.assertEqual({fila["variante"].pk for fila in existencias}, {variante_a.pk})

        ayer = timezone.localdate() - timedelta(days=1)
        corte = InventarioInicialAutorizado.objects.create(
            sucursal=self.sucursal_a1,
            usuario=self.admin_a,
            estado=InventarioInicialAutorizado.Estado.AUTORIZADO,
            fecha_corte=timezone.now() - timedelta(days=2),
        )
        InventarioInicialDetalle.objects.create(inventario=corte, variante=variante_a, cantidad=Decimal("5"))
        InventarioDiario.objects.create(
            sucursal=self.sucursal_a1, fecha=ayer, variante=variante_a,
            cantidad=Decimal("5"), cantidad_teorica=Decimal("5"),
        )
        alertas = obtener_alertas_inventario(
            fecha=ayer,
            sucursales=Sucursal.objects.filter(pk=self.sucursal_a1.pk),
        )
        self.assertEqual(alertas["resumen"]["sin_conteo"], 0)
        self.assertNotIn(variante_b.pk, {
            alerta["variante"].pk for alerta in alertas["alertas"] if alerta["variante"]
        })
=======
    def test_sucursal_administrativa_bloqueada_en_variantes_y_pos(self):
        sucursal_admin = Sucursal.objects.create(
            nombre="Oficina Administrativa",
            empresa=self.empresa_a,
            propietario=self.admin_a,
            tipo=Sucursal.Tipo.ADMINISTRATIVA,
            activa=True,
        )
        sucursal_admin.usuarios.add(self.vendedor_solo)

        # 1. En el listado de sucursales no muestra el enlace "Variantes POS" para la administrativa
        PerfilUsuario.objects.filter(usuario=self.admin_a).update(administracion=True)
        self._iniciar_sesion(self.admin_a, empresa=self.empresa_a)
        resp_lista = self.client.get(reverse("sucursales:list"))
        self.assertEqual(resp_lista.status_code, 200)
        self.assertContains(resp_lista, "Oficina Administrativa")
        self.assertContains(
            resp_lista,
            f"{self.url_admin}?sucursal={self.sucursal_a1.pk}",
        )
        self.assertNotContains(
            resp_lista,
            f"{self.url_admin}?sucursal={sucursal_admin.pk}",
        )

        # 2. En Variantes por sucursal no aparece en el selector y rechaza GET/POST con 404
        resp_var = self.client.get(self.url_admin)
        self.assertEqual(resp_var.status_code, 200)
        self.assertNotContains(resp_var, "Oficina Administrativa")
        self.assertEqual(
            self.client.get(f"{self.url_admin}?sucursal={sucursal_admin.pk}").status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                self.url_admin,
                {"sucursal": sucursal_admin.pk, "variantes_habilitadas": []},
            ).status_code,
            404,
        )

        # 3. En seleccionar sucursal del POS no aparece y POST no la activa en sesión
        self._iniciar_sesion(self.vendedor_solo, empresa=self.empresa_a)
        url_sel = reverse("sucursales:seleccionar_sucursal")
        resp_sel = self.client.get(url_sel)
        self.assertEqual(resp_sel.status_code, 200)
        self.assertNotContains(resp_sel, "Oficina Administrativa")
        self.assertContains(resp_sel, self.sucursal_a1.nombre)

        resp_post_sel = self.client.post(url_sel, {"sucursal": sucursal_admin.pk})
        self.assertRedirects(resp_post_sel, url_sel, fetch_redirect_response=False)
        self.assertNotIn("sucursal_activa_id", self.client.session)

        # 4. Si una sesión tuviera la sucursal administrativa guardada, el POS la invalida y redirige
        self._iniciar_sesion(self.vendedor_solo, empresa=self.empresa_a, sucursal=sucursal_admin)
        resp_pos = self.client.get(reverse("ventas:pos_nueva_venta"))
        self.assertRedirects(resp_pos, url_sel, fetch_redirect_response=False)
        self.assertNotIn("sucursal_activa_id", self.client.session)
>>>>>>> 9d565791f02b66d85ba9f6f54918981a3a63d7ed
