

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.core.permissions import tiene_permiso_operacion
from apps.ventas.models import SolicitudAnulacionVenta, Venta


def usuario_puede_anular(usuario, sucursal=None):
    if not usuario.is_authenticated or not usuario.is_active:
        return False

    if usuario.is_superuser:
        return True

    if tiene_permiso_operacion(usuario, sucursal=sucursal, modulos=("administracion",)):
        return True

    return (
        usuario.groups.filter(name="Supervisor").exists()
        and usuario.has_perm("ventas.change_venta")
    )


@transaction.atomic
def anular_venta(
    *,
    venta_id,
    usuario,
    motivo,
    sucursales_autorizadas,
):
    venta = get_object_or_404(
        Venta.objects.select_for_update().select_related("sucursal").filter(
            sucursal__in=sucursales_autorizadas
        ),
        pk=venta_id,
    )

    if not usuario_puede_anular(usuario, sucursal=venta.sucursal):
        raise PermissionDenied(
            "No tienes permiso para anular ventas."
        )

    if venta.estado == Venta.EstadoVenta.ANULADA:
        raise ValidationError(
            "La venta ya se encuentra anulada."
        )

    if venta.estado != Venta.EstadoVenta.CONFIRMADA:
        raise ValidationError(
            "La venta no está confirmada."
        )

    motivo = (motivo or "").strip()

    if not motivo:
        raise ValidationError(
            "Es obligatorio indicar el motivo."
        )

    if len(motivo) > 1000:
        raise ValidationError(
            "El motivo no puede superar 1000 caracteres."
        )

    ahora = timezone.now()
    venta.estado = Venta.EstadoVenta.ANULADA
    venta.anulada_por = usuario
    venta.anulada_at = ahora
    venta.motivo_anulacion = motivo

    venta.save(update_fields=[
        "estado",
        "anulada_por",
        "anulada_at",
        "motivo_anulacion",
        "updated_at",
    ])

    SolicitudAnulacionVenta.objects.filter(
        venta=venta,
        estado=SolicitudAnulacionVenta.Estado.PENDIENTE,
    ).update(
        estado=SolicitudAnulacionVenta.Estado.APROBADA,
        revisada_por=usuario,
        revisada_at=ahora,
        updated_at=ahora,
    )

    return venta


@transaction.atomic
def solicitar_anulacion_venta(
    *,
    venta_id,
    usuario,
    motivo,
    sucursales_autorizadas,
):
    venta = get_object_or_404(
        Venta.objects.select_for_update().filter(
            sucursal__in=sucursales_autorizadas
        ),
        pk=venta_id,
    )

    if venta.estado == Venta.EstadoVenta.ANULADA:
        raise ValidationError("La venta ya se encuentra anulada.")

    if venta.estado != Venta.EstadoVenta.CONFIRMADA:
        raise ValidationError("La venta no está confirmada.")

    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError("Es obligatorio indicar el motivo.")
    if len(motivo) > 1000:
        raise ValidationError("El motivo no puede superar 1000 caracteres.")

    if SolicitudAnulacionVenta.objects.filter(
        venta=venta,
        estado=SolicitudAnulacionVenta.Estado.PENDIENTE,
    ).exists():
        raise ValidationError("Ya existe una solicitud pendiente para esta venta.")

    try:
        return SolicitudAnulacionVenta.objects.create(
            venta=venta,
            sucursal=venta.sucursal,
            solicitada_por=usuario,
            motivo=motivo,
            estado=SolicitudAnulacionVenta.Estado.PENDIENTE,
        )
    except IntegrityError as exc:
        raise ValidationError("Ya existe una solicitud pendiente para esta venta.") from exc


@transaction.atomic
def resolver_solicitud_anulacion(
    *,
    solicitud_id,
    usuario,
    aprobar,
    observacion="",
    sucursales_autorizadas,
):
    solicitud = get_object_or_404(
        SolicitudAnulacionVenta.objects.select_for_update()
        .select_related("venta", "sucursal")
        .filter(sucursal__in=sucursales_autorizadas),
        pk=solicitud_id,
    )

    if not usuario_puede_anular(usuario, sucursal=solicitud.sucursal):
        raise PermissionDenied("No tienes permiso para resolver solicitudes de anulación.")

    if solicitud.estado != SolicitudAnulacionVenta.Estado.PENDIENTE:
        raise ValidationError("Esta solicitud ya fue atendida.")

    observacion = (observacion or "").strip()
    if len(observacion) > 1000:
        raise ValidationError("La observación no puede superar 1000 caracteres.")

    ahora = timezone.now()
    if aprobar:
        anular_venta(
            venta_id=solicitud.venta_id,
            usuario=usuario,
            motivo=solicitud.motivo,
            sucursales_autorizadas=sucursales_autorizadas,
        )
        solicitud.estado = SolicitudAnulacionVenta.Estado.APROBADA
    else:
        solicitud.estado = SolicitudAnulacionVenta.Estado.RECHAZADA

    solicitud.revisada_por = usuario
    solicitud.revisada_at = ahora
    solicitud.observacion_revision = observacion
    solicitud.save(update_fields=[
        "estado",
        "revisada_por",
        "revisada_at",
        "observacion_revision",
        "updated_at",
    ])
    return solicitud
