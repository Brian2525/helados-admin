from apps.sucursales.acceso import empresas_administrables, empresas_del_usuario
from apps.sucursales.models import Empresa

from .models import EmpresaUsuario


def empresas_gestionables(usuario):
    """Empresas cuyos usuarios puede administrar esta cuenta."""
    if not usuario.is_authenticated or not usuario.is_active:
        return Empresa.objects.none()
    if usuario.is_superuser:
        return Empresa.objects.all()
    perfil = getattr(usuario, "perfil", None)
    if getattr(perfil, "administracion", False):
        return empresas_administrables(usuario)
    return Empresa.objects.filter(
        membresias__usuario=usuario,
        membresias__rol=EmpresaUsuario.Rol.ADMINISTRADOR,
    ).distinct()


def puede_editar_perfil_global(administrador, usuario):
    """Evita que un administrador cambie permisos globales de otra empresa."""
    if administrador.is_superuser:
        return True
    gestionables = empresas_gestionables(administrador)
    return not empresas_del_usuario(usuario).exclude(
        pk__in=gestionables.values("pk")
    ).exists()
