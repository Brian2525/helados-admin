"""Consulta de consumo y cobertura para una variante de insumo por sucursal."""

from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from apps.inventario.models import InventarioInicialAutorizado, MovimientoInventario
from apps.inventario.services import consumo_teorico_periodo, existencias_actuales_por_variante
from apps.ventas.models import Venta


def cobertura_semanal_insumo(sucursal, variante, *, instante=None):
    """Cuatro semanas lunes-domingo anteriores a la actual; no modifica datos."""
    instante = instante or timezone.now()
    hoy = timezone.localdate(instante)
    lunes_actual = hoy - timedelta(days=hoy.weekday())
    primer_lunes = lunes_actual - timedelta(weeks=4)
    resultado = {
        "sucursal": sucursal,
        "variante": variante,
        "semanas": [],
        "promedio_diario": None,
        "existencia_disponible": None,
        "dias_cobertura": None,
        "motivo_revision": None,
    }

    corte = (InventarioInicialAutorizado.objects.filter(
        sucursal=sucursal,
        estado=InventarioInicialAutorizado.Estado.AUTORIZADO,
        fecha_corte__lt=instante,
        detalles__variante=variante,
    ).order_by("-fecha_corte", "-id").first())
    if corte is None:
        resultado["motivo_revision"] = "Verificar existencias: falta un corte autorizado para el insumo."
        return resultado

    saldo = existencias_actuales_por_variante(sucursal, instante=instante).get(variante.pk, {})
    existencia = saldo.get("cantidad_teorica")
    if existencia is None or existencia < 0:
        resultado["motivo_revision"] = "Verificar existencias: el saldo no es confiable."
        return resultado
    resultado["existencia_disponible"] = existencia

    inicio_historial = timezone.make_aware(datetime.combine(primer_lunes, time.min))
    if corte.fecha_corte > inicio_historial:
        resultado["motivo_revision"] = "Historial insuficiente: el corte es posterior al inicio de las cuatro semanas."
        return resultado

    total = Decimal("0")
    for indice in range(4):
        inicio = primer_lunes + timedelta(weeks=indice)
        fin = inicio + timedelta(days=6)
        if not Venta.objects.filter(
            sucursal=sucursal,
            estado=Venta.EstadoVenta.CONFIRMADA,
            fecha_hora__date__range=(inicio, fin),
        ).exists():
            resultado["motivo_revision"] = "Historial insuficiente: hay una semana completa sin ventas confirmadas."
            return resultado

        ventas = sum(
            (item["cantidad"] for item in consumo_teorico_periodo(sucursal, inicio, fin)
             if item["variante"].pk == variante.pk),
            Decimal("0"),
        )
        preparacion = (MovimientoInventario.objects.filter(
            sucursal=sucursal,
            variante=variante,
            tipo=MovimientoInventario.TipoMovimiento.PRODUCCION_SALIDA,
            fecha_hora__date__range=(inicio, fin),
        ).aggregate(total=Sum("cantidad"))["total"] or Decimal("0"))
        consumo = ventas + preparacion
        resultado["semanas"].append({"inicio": inicio, "fin": fin, "consumo": consumo})
        total += consumo

    if total <= 0:
        resultado["motivo_revision"] = "Historial insuficiente: no hay consumo de este insumo en cuatro semanas."
        return resultado

    promedio = total / Decimal("28")
    resultado["promedio_diario"] = promedio
    resultado["dias_cobertura"] = existencia / promedio
    return resultado
