# apps/reportes/services/permisos.py

from dataclasses import dataclass

from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q, QuerySet

from apps.sucursales.models import Sucursal


@dataclass(frozen=True)
class AlcanceReporteMensual:
    propietario: User
    sucursal: Sucursal | None
    consolidado: bool
    sucursales_qs: QuerySet
    sucursales_ids: list[int]


def get_sucursales_usuario(usuario) -> QuerySet:
    if usuario.is_superuser:
        return Sucursal.objects.filter(propietario=usuario)

    return (
        Sucursal.objects.filter(
            Q(propietario=usuario) |
            Q(usuarios=usuario)
        )
        .distinct()
    )


def usuario_tiene_acceso_a_sucursal(usuario, sucursal: Sucursal) -> bool:
    if usuario.is_superuser:
        return sucursal.propietario_id == usuario.id

    if sucursal.propietario_id == usuario.id:
        return True

    return sucursal.usuarios.filter(id=usuario.id).exists()


def resolver_alcance_reporte(
    *,
    usuario,
    sucursal_id: int | None = None,
    propietario_id: int | None = None,
) -> AlcanceReporteMensual:
    """
    La cuenta superusuario solo accede a sus propias sucursales y reportes.
    Otros usuarios conservan acceso a sucursales asignadas; el consolidado
    reúne únicamente sucursales de las que el usuario es propietario.
    """
    if propietario_id is not None and propietario_id != usuario.id:
        raise PermissionDenied("No puedes consultar reportes de otro propietario.")

    if sucursal_id:
        try:
            sucursal = Sucursal.objects.select_related("propietario").get(pk=sucursal_id)
        except Sucursal.DoesNotExist:
            raise ValidationError({"sucursal": "La sucursal seleccionada no existe."})

        if not usuario_tiene_acceso_a_sucursal(usuario, sucursal):
            raise PermissionDenied("No tienes acceso a esa sucursal.")

        if sucursal.propietario_id is None:
            raise ValidationError(
                {"sucursal": "La sucursal seleccionada no tiene propietario asignado."}
            )

        sucursales_qs = Sucursal.objects.filter(pk=sucursal.pk)

        return AlcanceReporteMensual(
            propietario=sucursal.propietario,
            sucursal=sucursal,
            consolidado=False,
            sucursales_qs=sucursales_qs,
            sucursales_ids=[sucursal.id],
        )

    # Consolidado solo de sucursales propias.
    sucursales_propias = Sucursal.objects.filter(propietario=usuario)

    if not sucursales_propias.exists():
        raise PermissionDenied(
            "No puedes generar un consolidado porque no eres propietario de sucursales."
        )

    return AlcanceReporteMensual(
        propietario=usuario,
        sucursal=None,
        consolidado=True,
        sucursales_qs=sucursales_propias,
        sucursales_ids=list(sucursales_propias.values_list("id", flat=True)),
    )
