from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Permission, User
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.nomina.forms import EmpleadoForm
from apps.nomina.models import Empleado
from apps.sucursales.acceso import empresa_activa
from apps.sucursales.models import Sucursal

from .acceso import empresas_gestionables, puede_editar_perfil_global
from .forms import CuentaUsuarioForm, PERMISOS_MODULO, PERMISOS_OPERACION
from .models import EmpresaUsuario, PerfilUsuario


def _empresas_del_administrador(request):
    empresas = empresas_gestionables(request.user)
    if not empresas.exists():
        raise PermissionDenied
    return empresas


def _id_valido(valor):
    return (
        valor is not None and str(valor).isascii() and str(valor).isdecimal()
        and len(str(valor)) <= 19 and int(valor) <= 9223372036854775807
    )


@login_required
def lista_usuarios(request):
    empresas = _empresas_del_administrador(request)
    empresa_id = request.GET.get("empresa")
    if empresa_id:
        if not _id_valido(empresa_id):
            raise Http404
        empresa = get_object_or_404(empresas, pk=empresa_id)
    else:
        activa = empresa_activa(request)
        empresa = empresas.filter(pk=getattr(activa, "pk", None)).first() or empresas.order_by("nombre", "pk").first()
    usuarios = list(User.objects.filter(
        Q(membresias_empresa__empresa=empresa)
        | Q(sucursales_asignadas__empresa=empresa)
        | Q(empresas_propias=empresa)
    ).distinct().order_by("username"))
    sucursales = list(Sucursal.objects.filter(empresa=empresa).order_by("nombre").prefetch_related("usuarios"))
    asignaciones = {
        sucursal.pk: {asignado.pk for asignado in sucursal.usuarios.all()}
        for sucursal in sucursales
    }
    administradores = set(EmpresaUsuario.objects.filter(
        empresa=empresa, rol=EmpresaUsuario.Rol.ADMINISTRADOR,
    ).values_list("usuario_id", flat=True))
    for usuario in usuarios:
        usuario.acceso_total_sucursales = (
            usuario.is_superuser or usuario.pk == empresa.propietario_id
            or usuario.pk in administradores
        )
        usuario.sucursales_visibles = (
            sucursales if usuario.acceso_total_sucursales else
            [sucursal for sucursal in sucursales if usuario.pk in asignaciones[sucursal.pk]]
        )
    return render(request, "usuarios/lista.html", {
        "empresas": empresas, "empresa_seleccionada": empresa, "usuarios": usuarios,
    })


def _guardar_cuenta(form, empleado_form, usuario_anterior=None):
    with transaction.atomic():
        usuario = form.save(commit=False)
        if form.cleaned_data["password1"]:
            usuario.set_password(form.cleaned_data["password1"])
        usuario.save()
        perfil, _ = PerfilUsuario.objects.get_or_create(usuario=usuario)
        for permiso in PERMISOS_MODULO:
            setattr(perfil, permiso, form.cleaned_data[permiso])
        perfil.save()
        for nombre, (aplicacion, codigo, _) in PERMISOS_OPERACION.items():
            permiso = Permission.objects.get(content_type__app_label=aplicacion, codename=codigo)
            if form.cleaned_data[nombre]:
                usuario.user_permissions.add(permiso)
            else:
                usuario.user_permissions.remove(permiso)

        empresa = form.cleaned_data["empresa"]
        EmpresaUsuario.objects.update_or_create(
            empresa=empresa, usuario=usuario,
            defaults={"rol": form.cleaned_data["rol"]},
        )
        asignadas = Sucursal.objects.filter(empresa=empresa, usuarios=usuario)
        usuario.sucursales_asignadas.remove(*asignadas)
        usuario.sucursales_asignadas.add(*form.cleaned_data["sucursales"])

        actual = getattr(usuario_anterior, "empleado", None) if usuario_anterior else None
        opcion = form.cleaned_data["empleado_opcion"]
        seleccionado = form.cleaned_data.get("empleado_existente") if opcion == "existente" else None
        if actual and (opcion != "existente" or actual.pk != seleccionado.pk):
            actual.usuario = None
            actual.save(update_fields=["usuario", "updated_at"])
        if opcion == "nuevo":
            empleado = empleado_form.save(commit=False)
            empleado.usuario = usuario
            empleado.save()
        elif seleccionado:
            asignados = Empleado.objects.filter(pk=seleccionado.pk).filter(
                Q(usuario__isnull=True) | Q(usuario=usuario)
            ).update(usuario=usuario, updated_at=timezone.now())
            if not asignados:
                raise PermissionDenied("El empleado ya está vinculado con otra cuenta.")
    return usuario


@login_required
def formulario_usuario(request, pk=None, empresa_id=None):
    empresas = _empresas_del_administrador(request)
    if pk is None and request.method == "GET":
        seleccionada = request.GET.get("empresa")
        if not (_id_valido(seleccionada) and empresas.filter(pk=seleccionada).exists()):
            return render(request, "usuarios/seleccionar_empresa.html", {"empresas": empresas})
    usuario = None
    empresa = None
    if pk is not None:
        empresa = get_object_or_404(empresas, pk=empresa_id)
        usuario = get_object_or_404(
            User.objects.filter(
                Q(membresias_empresa__empresa=empresa)
                | Q(sucursales_asignadas__empresa=empresa)
                | Q(empresas_propias=empresa)
            ).distinct(), pk=pk,
        )
        if (usuario.is_superuser or usuario.is_staff) and not request.user.is_superuser:
            raise PermissionDenied
        if not puede_editar_perfil_global(request.user, usuario):
            raise PermissionDenied
        empleado_actual = getattr(usuario, "empleado", None)
        if empleado_actual and empleado_actual.sucursal.empresa_id != empresa.pk:
            raise PermissionDenied

    if request.method == "POST":
        form = CuentaUsuarioForm(
            request.POST, empresas=empresas.filter(pk=empresa.pk) if empresa else empresas,
            instance=usuario,
        )
    else:
        inicial = {}
        if empresa:
            membresia = EmpresaUsuario.objects.filter(empresa=empresa, usuario=usuario).first()
            inicial = {
                "empresa": empresa.pk,
                "rol": membresia.rol if membresia else (
                    EmpresaUsuario.Rol.ADMINISTRADOR if empresa.propietario_id == usuario.pk
                    else EmpresaUsuario.Rol.OPERADOR
                ),
                "sucursales": list(usuario.sucursales_asignadas.filter(empresa=empresa).values_list("pk", flat=True)),
                "empleado_opcion": "existente" if hasattr(usuario, "empleado") else "ninguno",
                "empleado_existente": getattr(getattr(usuario, "empleado", None), "pk", None),
            }
        else:
            inicial["empresa"] = seleccionada
        form = CuentaUsuarioForm(
            empresas=empresas.filter(pk=empresa.pk) if empresa else empresas,
            instance=usuario, initial=inicial,
        )

    empresa_solicitada = form.data.get("empresa") if form.is_bound else form.initial.get("empresa")
    empresa_formulario = (
        form.fields["empresa"].queryset.filter(pk=empresa_solicitada).first()
        if _id_valido(empresa_solicitada) else None
    )
    empleado_form = EmpleadoForm(
        request.POST if request.method == "POST" else None, prefix="laboral",
    )
    empleado_form.fields["sucursal"].queryset = Sucursal.objects.filter(empresa=empresa_formulario)

    if request.method == "POST":
        empleado_valido = True
        empleado_form_con_errores = False
        if request.POST.get("empleado_opcion") == "nuevo":
            empleado_valido = empleado_form.is_valid()
            empleado_form_con_errores = not empleado_valido
        if form.is_valid() and empleado_valido:
            if usuario and form.cleaned_data["empresa"] != empresa:
                form.add_error("empresa", "No se puede trasladar esta asignación a otra empresa.")
            else:
                guardado = _guardar_cuenta(form, empleado_form, usuario)
                messages.success(
                    request,
                    "Cambios del usuario guardados." if usuario else "Usuario creado correctamente.",
                )
                return redirect(reverse("usuarios:editar", args=[empresa_formulario.pk, guardado.pk]))
    else:
        empleado_form_con_errores = False

    return render(request, "usuarios/formulario.html", {
        "form": form, "empleado_form": empleado_form, "usuario_editado": usuario,
        "empresa_seleccionada": empresa_formulario,
        "acceso_total_sucursales": bool(usuario and empresa_formulario and (
            usuario.is_superuser or usuario.pk == empresa_formulario.propietario_id
            or EmpresaUsuario.objects.filter(
                empresa=empresa_formulario, usuario=usuario,
                rol=EmpresaUsuario.Rol.ADMINISTRADOR,
            ).exists()
        )),
        "permisos_modulo": [(permiso, form[permiso]) for permiso in PERMISOS_MODULO],
        "permisos_operacion": [form[nombre] for nombre in PERMISOS_OPERACION],
        "empleado_form_con_errores": empleado_form_con_errores,
    })
