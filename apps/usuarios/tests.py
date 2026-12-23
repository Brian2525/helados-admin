from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from apps.nomina.models import Empleado, Nomina
from apps.sucursales.models import Empresa, Sucursal

from .models import EmpresaUsuario, PerfilUsuario


class AdministracionUsuariosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.administrador = User.objects.create_user("admin_usuarios")
        cls.administrador.perfil.administracion = True
        cls.administrador.perfil.save(update_fields=["administracion"])
        cls.otro_admin = User.objects.create_user("otro_admin_usuarios")
        cls.operador = User.objects.create_user("operador_usuarios")
        cls.empresa = Empresa.objects.create(nombre="Empresa cuentas", propietario=cls.administrador)
        cls.otra_empresa = Empresa.objects.create(nombre="Otra empresa cuentas", propietario=cls.otro_admin)
        cls.sucursal = Sucursal.objects.create(nombre="Sucursal laboral", empresa=cls.empresa)
        cls.otra_sucursal = Sucursal.objects.create(nombre="Sucursal operativa", empresa=cls.empresa)
        cls.ajena = Sucursal.objects.create(nombre="Sucursal ajena", empresa=cls.otra_empresa)
        cls.empleado = Empleado.objects.create(
            nombre="Empleado existente", sucursal=cls.sucursal, puesto="Cajero",
            fecha_ingreso=date(2026, 1, 1), salario_periodo=Decimal("100.00"),
        )
        cls.empleado_ajeno = Empleado.objects.create(
            nombre="Empleado ajeno", sucursal=cls.ajena, puesto="Cajero",
            fecha_ingreso=date(2026, 1, 1), salario_periodo=Decimal("100.00"),
        )
        EmpresaUsuario.objects.create(empresa=cls.empresa, usuario=cls.operador, rol=EmpresaUsuario.Rol.OPERADOR)

    def entrar(self, usuario=None):
        self.client.force_login(usuario or self.administrador)
        sesion = self.client.session
        sesion["empresa_activa_id"] = self.empresa.pk
        sesion.save()

    def datos(self, **cambios):
        datos = {
            "username": "cuenta_nueva", "first_name": "Ana", "last_name": "Prueba",
            "email": "ana@example.com", "is_active": "on",
            "empresa": str(self.empresa.pk), "rol": EmpresaUsuario.Rol.OPERADOR,
            "sucursales": [str(self.otra_sucursal.pk)],
            "password1": "Clave-segura-4567", "password2": "Clave-segura-4567",
            "ventas": "on", "empleado_opcion": "ninguno",
        }
        datos.update(cambios)
        return datos

    def test_cuenta_sin_empleado_y_sucursales_autorizadas(self):
        self.entrar()
        respuesta = self.client.post(reverse("usuarios:nuevo"), self.datos(
            reponer_caja_chica="on", recuento_inventario="on",
        ))
        self.assertEqual(respuesta.status_code, 302, getattr(respuesta, "context", None))
        usuario = User.objects.get(username="cuenta_nueva")
        self.assertTrue(usuario.check_password("Clave-segura-4567"))
        self.assertFalse(usuario.is_staff)
        self.assertTrue(usuario.perfil.ventas)
        self.assertFalse(usuario.perfil.finanzas)
        self.assertTrue(usuario.has_perm("gastos.puede_reponer_caja_chica"))
        self.assertTrue(usuario.has_perm("inventario.realizar_recuento_inventario"))
        self.assertEqual(usuario.membresias_empresa.get(empresa=self.empresa).rol, EmpresaUsuario.Rol.OPERADOR)
        self.assertEqual(list(usuario.sucursales_asignadas.all()), [self.otra_sucursal])
        self.assertFalse(Empleado.objects.filter(usuario=usuario).exists())

    def test_selecciona_empresa_antes_de_capturar_usuario(self):
        self.entrar()
        seleccion = self.client.get(reverse("usuarios:nuevo"))
        self.assertContains(seleccion, "Primero selecciona la empresa")
        self.assertNotContains(seleccion, 'name="username"')
        captura = self.client.get(reverse("usuarios:nuevo") + f"?empresa={self.empresa.pk}")
        self.assertContains(captura, 'name="username"')
        self.assertContains(captura, f'name="empresa" value="{self.empresa.pk}"')
        self.assertNotContains(captura, 'empresa.addEventListener("change"')

    def test_lista_distingue_acceso_total_de_casillas_directas(self):
        administrador = User.objects.create_user("admin_legacy")
        EmpresaUsuario.objects.create(
            empresa=self.empresa, usuario=administrador, rol=EmpresaUsuario.Rol.ADMINISTRADOR,
        )
        operador = User.objects.create_user("operador_directo")
        EmpresaUsuario.objects.create(
            empresa=self.empresa, usuario=operador, rol=EmpresaUsuario.Rol.OPERADOR,
        )
        operador.sucursales_asignadas.add(self.sucursal)
        self.entrar()
        respuesta = self.client.get(reverse("usuarios:lista"), {"empresa": self.empresa.pk})
        filas = {usuario.username: usuario for usuario in respuesta.context["usuarios"]}
        self.assertTrue(filas["admin_legacy"].acceso_total_sucursales)
        self.assertEqual(len(filas["admin_legacy"].sucursales_visibles), 2)
        self.assertFalse(filas["operador_directo"].acceso_total_sucursales)
        self.assertEqual(filas["operador_directo"].sucursales_visibles, [self.sucursal])
        edicion = self.client.get(reverse("usuarios:editar", args=[self.empresa.pk, administrador.pk]))
        self.assertContains(edicion, "Las casillas solo muestran asignaciones directas")

    def test_vincula_empleado_existente_sin_duplicarlo(self):
        self.entrar()
        inicial = Empleado.objects.count()
        respuesta = self.client.post(reverse("usuarios:nuevo"), self.datos(
            empleado_opcion="existente", empleado_existente=str(self.empleado.pk),
        ))
        self.assertEqual(respuesta.status_code, 302)
        self.empleado.refresh_from_db()
        self.assertEqual(self.empleado.usuario.username, "cuenta_nueva")
        self.assertEqual(Empleado.objects.count(), inicial)
        self.assertEqual(self.empleado.sucursal, self.sucursal)

    def test_empleado_vinculado_no_puede_asignarse_a_otra_cuenta(self):
        anterior = User.objects.create_user("cuenta_anterior")
        self.empleado.usuario = anterior
        self.empleado.save(update_fields=["usuario"])
        self.entrar()
        respuesta = self.client.post(reverse("usuarios:nuevo"), self.datos(
            empleado_opcion="existente", empleado_existente=str(self.empleado.pk),
        ))
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(User.objects.filter(username="cuenta_nueva").exists())
        self.empleado.refresh_from_db()
        self.assertEqual(self.empleado.usuario, anterior)

    def test_crea_empleado_en_misma_captura_con_sucursal_laboral_distinta(self):
        self.entrar()
        respuesta = self.client.post(reverse("usuarios:nuevo"), self.datos(
            empleado_opcion="nuevo", **{
                "laboral-nombre": "Empleado nuevo", "laboral-sucursal": str(self.sucursal.pk),
                "laboral-puesto": "Vendedor", "laboral-fecha_ingreso": "2026-01-01",
                "laboral-tipo_nomina": "SEMANA", "laboral-salario_periodo": "120.00",
                "laboral-activo": "on",
            }
        ))
        self.assertEqual(respuesta.status_code, 302, getattr(respuesta, "context", None))
        usuario = User.objects.get(username="cuenta_nueva")
        self.assertEqual(usuario.empleado.sucursal, self.sucursal)
        self.assertEqual(list(usuario.sucursales_asignadas.all()), [self.otra_sucursal])

    def test_rechaza_empresa_sucursal_y_empleado_ajenos_sin_escrituras(self):
        self.entrar()
        inicial = (User.objects.count(), Empleado.objects.count(), EmpresaUsuario.objects.count())
        for datos in (
            self.datos(empresa=str(self.otra_empresa.pk)),
            self.datos(sucursales=[str(self.ajena.pk)]),
            self.datos(empleado_opcion="existente", empleado_existente=str(self.empleado_ajeno.pk)),
            self.datos(empleado_opcion="nuevo", **{
                "laboral-nombre": "Ajeno", "laboral-sucursal": str(self.ajena.pk),
                "laboral-puesto": "Vendedor", "laboral-fecha_ingreso": "2026-01-01",
                "laboral-salario_periodo": "120.00", "laboral-tipo_nomina": "SEMANA",
            }),
        ):
            respuesta = self.client.post(reverse("usuarios:nuevo"), datos)
            self.assertEqual(respuesta.status_code, 200)
            self.assertEqual((User.objects.count(), Empleado.objects.count(), EmpresaUsuario.objects.count()), inicial)
        self.assertEqual(self.client.get(reverse("usuarios:nuevo") + "?empresa=abc").status_code, 200)
        self.assertEqual(self.client.post(reverse("usuarios:nuevo"), self.datos(empresa="abc")).status_code, 200)
        self.assertFalse(User.objects.filter(username="cuenta_nueva").exists())

    def test_operador_no_administra_usuarios(self):
        self.entrar(self.operador)
        self.assertEqual(self.client.get(reverse("usuarios:lista")).status_code, 403)
        self.assertEqual(self.client.post(reverse("usuarios:nuevo"), self.datos()).status_code, 403)
        self.assertEqual(self.client.get(reverse("nomina:empleado_create")).status_code, 403)
        self.assertFalse(User.objects.filter(username="cuenta_nueva").exists())

    def test_empleado_sin_cuenta_sigue_disponible(self):
        self.entrar()
        respuesta = self.client.post(reverse("nomina:empleado_create"), {
            "nombre": "Solo nómina", "sucursal": str(self.sucursal.pk),
            "puesto": "Cajero", "fecha_ingreso": "2026-01-01",
            "tipo_nomina": "SEMANA", "salario_periodo": "100.00", "activo": "on",
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertIsNone(Empleado.objects.get(nombre="Solo nómina").usuario)

    def test_admin_de_empresa_puede_crear_solo_en_su_empresa(self):
        gestor = User.objects.create_user("gestor_usuarios")
        EmpresaUsuario.objects.create(empresa=self.empresa, usuario=gestor, rol=EmpresaUsuario.Rol.ADMINISTRADOR)
        self.entrar(gestor)
        self.assertEqual(self.client.get(reverse("usuarios:nuevo")).status_code, 200)
        self.assertEqual(self.client.post(reverse("usuarios:nuevo"), self.datos(
            empresa=str(self.otra_empresa.pk),
        )).status_code, 200)
        self.assertFalse(User.objects.filter(username="cuenta_nueva").exists())
        self.assertEqual(self.client.post(reverse("usuarios:nuevo"), self.datos()).status_code, 302)
        self.assertTrue(User.objects.filter(username="cuenta_nueva").exists())

    def test_edicion_multempresa_no_cambia_permisos_globales(self):
        objetivo = User.objects.create_user("multiempresa_usuarios")
        EmpresaUsuario.objects.create(empresa=self.empresa, usuario=objetivo, rol=EmpresaUsuario.Rol.OPERADOR)
        EmpresaUsuario.objects.create(empresa=self.otra_empresa, usuario=objetivo, rol=EmpresaUsuario.Rol.OPERADOR)
        self.entrar()
        url = reverse("usuarios:editar", args=[self.empresa.pk, objetivo.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, self.datos(username=objetivo.username)).status_code, 403)
        self.assertFalse(objetivo.perfil.ventas)

    def test_edicion_confirma_guardado_y_muestra_errores(self):
        usuario = User.objects.create_user("cuenta_editable")
        EmpresaUsuario.objects.create(empresa=self.empresa, usuario=usuario, rol=EmpresaUsuario.Rol.OPERADOR)
        self.entrar()
        url = reverse("usuarios:editar", args=[self.empresa.pk, usuario.pk])
        datos = self.datos(
            username=usuario.username, first_name="Nombre guardado",
            password1="", password2="", empleado_opcion="ninguno",
        )
        respuesta = self.client.post(url, datos, follow=True)
        self.assertContains(respuesta, "Cambios del usuario guardados.")
        usuario.refresh_from_db()
        self.assertEqual(usuario.first_name, "Nombre guardado")

        respuesta = self.client.post(url, {**datos, "username": self.administrador.username})
        self.assertContains(respuesta, "No se guardaron los cambios")
        self.assertContains(respuesta, 'role="alert"')
        usuario.refresh_from_db()
        self.assertEqual(usuario.username, "cuenta_editable")

        respuesta = self.client.post(url, {**datos, "empleado_opcion": "nuevo"})
        self.assertContains(respuesta, "No se guardaron los cambios")
        self.assertContains(respuesta, "Este campo es obligatorio")

    def test_edicion_muestra_sucursales_como_casillas(self):
        usuario = User.objects.create_user("cuenta_sucursales")
        EmpresaUsuario.objects.create(empresa=self.empresa, usuario=usuario, rol=EmpresaUsuario.Rol.OPERADOR)
        usuario.sucursales_asignadas.add(self.sucursal)
        self.entrar()
        respuesta = self.client.get(reverse("usuarios:editar", args=[self.empresa.pk, usuario.pk]))
        self.assertContains(respuesta, f'type="checkbox" name="sucursales" value="{self.sucursal.pk}"')
        self.assertContains(respuesta, f'type="checkbox" name="sucursales" value="{self.otra_sucursal.pk}"')
        self.assertIn(self.sucursal.pk, respuesta.context["form"]["sucursales"].value())

    def test_desactivar_cuenta_conserva_empleado_y_nomina(self):
        usuario = User.objects.create_user("empleado_con_cuenta")
        EmpresaUsuario.objects.create(empresa=self.empresa, usuario=usuario, rol=EmpresaUsuario.Rol.OPERADOR)
        self.empleado.usuario = usuario
        self.empleado.save(update_fields=["usuario"])
        nomina = Nomina.objects.create(
            empleado=self.empleado, fecha_inicio=date(2026, 1, 1), fecha_fin=date(2026, 1, 7),
            fecha_vencimiento=date(2026, 1, 8), monto=Decimal("100.00"),
        )
        self.entrar()
        url = reverse("usuarios:editar", args=[self.empresa.pk, usuario.pk])
        datos = self.datos(username=usuario.username, password1="", password2="",
                           is_active="", empleado_opcion="existente", empleado_existente=str(self.empleado.pk))
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        usuario.refresh_from_db()
        self.empleado.refresh_from_db()
        self.assertFalse(usuario.is_active)
        self.assertEqual(self.empleado.usuario, usuario)
        self.assertEqual(Nomina.objects.get(pk=nomina.pk).monto, Decimal("100.00"))

    def test_desvincular_conserva_empleado_y_su_historial(self):
        usuario = User.objects.create_user("cuenta_desvincular")
        EmpresaUsuario.objects.create(empresa=self.empresa, usuario=usuario, rol=EmpresaUsuario.Rol.OPERADOR)
        self.empleado.usuario = usuario
        self.empleado.save(update_fields=["usuario"])
        nomina = Nomina.objects.create(
            empleado=self.empleado, fecha_inicio=date(2026, 1, 1), fecha_fin=date(2026, 1, 7),
            fecha_vencimiento=date(2026, 1, 8), monto=Decimal("100.00"),
        )
        self.entrar()
        url = reverse("usuarios:editar", args=[self.empresa.pk, usuario.pk])
        self.assertEqual(self.client.post(url, self.datos(
            username=usuario.username, password1="", password2="", empleado_opcion="ninguno",
        )).status_code, 302)
        self.empleado.refresh_from_db()
        self.assertIsNone(self.empleado.usuario)
        self.assertEqual(Nomina.objects.get(pk=nomina.pk).empleado, self.empleado)
