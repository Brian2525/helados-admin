from django.db.models import Q

from apps.usuarios.models import EmpresaUsuario

from .models import Empresa, Sucursal


EMPRESA_ACTIVA = "empresa_activa_id"


def empresas_del_usuario(usuario):
    if usuario.is_superuser:
        return Empresa.objects.all()
    return Empresa.objects.filter(
        Q(propietario=usuario)
        | Q(membresias__usuario=usuario)
        | Q(sucursales__usuarios=usuario)
    ).distinct()


def empresas_administrables(usuario):
    if usuario.is_superuser:
        return Empresa.objects.all()
    return Empresa.objects.filter(
        Q(propietario=usuario)
        | Q(membresias__usuario=usuario, membresias__rol=EmpresaUsuario.Rol.ADMINISTRADOR)
    ).distinct()


def empresa_activa(request):
    if not hasattr(request, "_empresa_activa"):
        if not getattr(request.user, "is_authenticated", False):
            request._empresa_activa = None
        elif EMPRESA_ACTIVA in request.session:
            empresa_id = request.session.get(EMPRESA_ACTIVA)
            request._empresa_activa = (
                empresas_del_usuario(request.user).filter(pk=empresa_id).first()
                if empresa_id else None
            )
        else:
            empresas = list(empresas_del_usuario(request.user).order_by("pk")[:2])
            tiene_sin_empresa = sucursales_del_usuario(request.user).filter(empresa__isnull=True).exists()
            request._empresa_activa = empresas[0] if len(empresas) == 1 and not tiene_sin_empresa else None
    return request._empresa_activa


def sucursales_del_usuario(usuario):
    if usuario.is_superuser:
        return Sucursal.objects.all()
    return Sucursal.objects.filter(
        Q(empresa__in=empresas_administrables(usuario))
        | Q(empresa__isnull=True, propietario=usuario)
        | Q(usuarios=usuario)
    ).distinct()


def sucursales_en_contexto(request):
    sucursales = sucursales_del_usuario(request.user)
    if EMPRESA_ACTIVA in request.session:
        empresa = empresa_activa(request)
        if empresa is None and request.session[EMPRESA_ACTIVA] is not None:
            return sucursales.none()
        sucursales = sucursales.filter(empresa=empresa)
    return sucursales


def sucursales_operativas(queryset):
    return queryset.filter(tipo=Sucursal.Tipo.OPERATIVA)


def sucursales_operativas_en_contexto(request):
    return sucursales_operativas(sucursales_en_contexto(request))
