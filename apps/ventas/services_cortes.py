"""Cortes parciales; no modifica ventas ni cierres anteriores a la transición."""

from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.sucursales.models import Sucursal
from apps.sucursales.acceso import empresas_administrables
from .caja_config import CAJA_CORTES_DESDE, FONDO_CAMBIO
from .models import CorteCaja, Venta, VentaDiaria


def ventas_pendientes_corte(*, sucursal, fecha, fecha_transicion):
    """La fecha de transición explícita impide capturar históricos sin vínculo."""
    if fecha_transicion is None or fecha < fecha_transicion:
        raise ValidationError("La fecha está fuera de la transición de cortes.")
    return Venta.objects.filter(
        sucursal=sucursal, fecha_hora__date=fecha,
        estado=Venta.EstadoVenta.CONFIRMADA, corte_caja__isnull=True,
    )


def fecha_transicion_cortes():
    return getattr(settings, "CAJA_CORTES_DESDE", CAJA_CORTES_DESDE)


def resumen_pendiente_corte(*, sucursal, fecha):
    ventas = ventas_pendientes_corte(
        sucursal=sucursal, fecha=fecha, fecha_transicion=fecha_transicion_cortes(),
    )
    totales = ventas.aggregate(
        efectivo=Sum("efectivo"), tarjeta=Sum("tarjeta"), total=Sum("total"),
    )
    efectivo = totales["efectivo"] or Decimal("0.00")
    tarjeta = totales["tarjeta"] or Decimal("0.00")
    total = totales["total"] or Decimal("0.00")
    return {
        "numero_ventas": ventas.count(), "efectivo": efectivo,
        "tarjeta": tarjeta, "otro": total - efectivo - tarjeta, "total": total,
        "efectivo_esperado": efectivo + FONDO_CAMBIO,
        "fondo_cambio": FONDO_CAMBIO,
    }


@transaction.atomic
def generar_corte_caja(*, sucursal, usuario, fecha, fecha_transicion,
                       tipo=CorteCaja.Tipo.MANUAL, efectivo_contado=None):
    """Devuelve None cuando no quedan ventas; serializa cortes de una sucursal."""
    if tipo not in CorteCaja.Tipo.values:
        raise ValidationError("Tipo de corte inválido.")
    if tipo == CorteCaja.Tipo.MANUAL and fecha != timezone.localdate():
        raise ValidationError("El corte manual solo admite la fecha actual.")
    if tipo == CorteCaja.Tipo.AUTOMATICO and efectivo_contado is not None:
        raise ValidationError("Un corte automático requiere verificación posterior.")
    if efectivo_contado is not None and efectivo_contado < Decimal("0.00"):
        raise ValidationError("El efectivo contado no puede ser negativo.")

    Sucursal.objects.select_for_update().get(pk=sucursal.pk)
    ventas = list(ventas_pendientes_corte(
        sucursal=sucursal, fecha=fecha, fecha_transicion=fecha_transicion,
    ).select_for_update().order_by("pk"))
    if not ventas:
        return None

    if (VentaDiaria.objects.filter(sucursal=sucursal, fecha=fecha).exists()
            and not CorteCaja.objects.filter(sucursal=sucursal, fecha=fecha).exists()):
        raise ValidationError("Existe un consolidado histórico; no se puede iniciar cortes en esa fecha.")

    efectivo = sum((v.efectivo for v in ventas), Decimal("0.00"))
    tarjeta = sum((v.tarjeta for v in ventas), Decimal("0.00"))
    otro = sum((v.total - v.efectivo - v.tarjeta for v in ventas), Decimal("0.00"))
    corte = CorteCaja.objects.create(
        sucursal=sucursal, responsable=usuario, fecha=fecha, tipo=tipo,
        verificado=tipo == CorteCaja.Tipo.MANUAL and efectivo_contado is not None,
        fondo_cambio=FONDO_CAMBIO, efectivo=efectivo,
        tarjeta=tarjeta, otro=otro, efectivo_contado=efectivo_contado,
    )
    actualizadas = Venta.objects.filter(
        pk__in=[v.pk for v in ventas], corte_caja__isnull=True,
        estado=Venta.EstadoVenta.CONFIRMADA,
    ).update(corte_caja=corte)
    if actualizadas != len(ventas):
        raise ValidationError("Las ventas pendientes cambiaron durante el corte.")

    totales = CorteCaja.objects.filter(sucursal=sucursal, fecha=fecha).aggregate(
        efectivo=Sum("efectivo"), tarjeta=Sum("tarjeta"), otro=Sum("otro"),
    )
    diario, _ = VentaDiaria.objects.select_for_update().get_or_create(
        sucursal=sucursal, fecha=fecha,
        defaults={"usuario": usuario, "tipo_registro": (
            VentaDiaria.TipoRegistro.AUTOMATICO if tipo == CorteCaja.Tipo.AUTOMATICO
            else VentaDiaria.TipoRegistro.MANUAL
        )},
    )
    diario.efectivo = totales["efectivo"] or Decimal("0.00")
    diario.tarjeta = totales["tarjeta"] or Decimal("0.00")
    diario.otro = totales["otro"] or Decimal("0.00")
    diario.save(update_fields=["efectivo", "tarjeta", "otro", "updated_at"])
    return corte


def anulaciones_posteriores_corte(*, corte):
    """Señala anulaciones posteriores sin alterar importes históricos."""
    return corte.ventas.filter(
        estado=Venta.EstadoVenta.ANULADA, anulada_at__gt=corte.creado_en,
    )


@transaction.atomic
def verificar_corte_automatico(*, corte_id, usuario, efectivo_contado, observacion):
    """Verifica una sola vez sin tocar ventas ni importes originales."""
    corte = CorteCaja.objects.select_for_update().select_related("sucursal").get(pk=corte_id)
    if not usuario_puede_verificar_corte(usuario=usuario, sucursal=corte.sucursal):
        raise PermissionDenied("No puedes verificar cortes de esta sucursal.")
    if corte.tipo != CorteCaja.Tipo.AUTOMATICO or corte.verificado:
        raise ValidationError("Este corte no admite otra verificación.")
    if efectivo_contado is None or efectivo_contado < Decimal("0.00"):
        raise ValidationError("Ingresa un efectivo contado válido.")
    corte.efectivo_contado = efectivo_contado
    corte.observacion_verificacion = observacion.strip()
    corte.verificado = True
    corte.verificado_por = usuario
    corte.verificado_en = timezone.now()
    corte.save(update_fields=[
        "efectivo_contado", "observacion_verificacion", "verificado",
        "verificado_por", "verificado_en",
    ])
    return corte


def usuario_puede_verificar_corte(*, usuario, sucursal):
    return usuario.is_authenticated and (usuario.is_superuser or (
        sucursal.empresa_id is not None
        and empresas_administrables(usuario).filter(pk=sucursal.empresa_id).exists()
    ) or (sucursal.empresa_id is None and sucursal.propietario_id == usuario.pk))
