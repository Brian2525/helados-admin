"""Consulta enfocada de consumo y cobertura para un insumo por sucursal."""

from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import DecimalField, F, Q, Sum
from django.db.models.functions import TruncWeek
from django.utils import timezone

from apps.inventario.models import (
    InventarioInicialAutorizado, InventarioInicialDetalle, MovimientoInventario, Receta,
)
from apps.ventas.models import Venta, VentaDetalle, VentaDetalleModificador


CERO = Decimal("0.0000")


def _consumo_ventas_por_semana(sucursal, variante, corte, instante):
    """Agrupa únicamente el insumo solicitado, conservando recetas y modificadores."""
    filtro_venta = {
        "venta__sucursal": sucursal,
        "venta__estado": Venta.EstadoVenta.CONFIRMADA,
        "venta__fecha_hora__gt": corte,
        "venta__fecha_hora__lt": instante,
    }
    consumos = defaultdict(lambda: CERO)

    recetas = (VentaDetalle.objects.filter(
        **filtro_venta,
        variante__receta__activa=True,
        variante__receta__momento_consumo=Receta.MomentoConsumo.VENTA,
        variante__receta__detalles__insumo=variante,
    ).annotate(semana=TruncWeek("venta__fecha_hora")).values("semana").annotate(
        total=Sum(
            F("cantidad") * F("variante__receta__detalles__cantidad"),
            output_field=DecimalField(max_digits=28, decimal_places=8),
        ),
    ))
    for fila in recetas:
        consumos[fila["semana"].date()] += fila["total"] or CERO

    directos = (VentaDetalle.objects.filter(**filtro_venta, variante=variante)
        .filter(
            Q(variante__receta__activa=True, variante__receta__momento_consumo=Receta.MomentoConsumo.PREPARACION)
            | Q(variante__receta__isnull=True, variante__producto__controlar_inventario=True)
        ).annotate(semana=TruncWeek("venta__fecha_hora")).values("semana").annotate(total=Sum("cantidad")))
    for fila in directos:
        consumos[fila["semana"].date()] += fila["total"] or CERO

    modificadores = (VentaDetalleModificador.objects.filter(
        insumo=variante,
        venta_detalle__venta__sucursal=sucursal,
        venta_detalle__venta__estado=Venta.EstadoVenta.CONFIRMADA,
        venta_detalle__venta__fecha_hora__gt=corte,
        venta_detalle__venta__fecha_hora__lt=instante,
    ).annotate(semana=TruncWeek("venta_detalle__venta__fecha_hora")).values("semana")
        .annotate(total=Sum("cantidad_consumida")))
    for fila in modificadores:
        consumos[fila["semana"].date()] += fila["total"] or CERO
    return consumos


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

    if not variante.activo or not variante.producto.activo or not variante.producto.controlar_inventario:
        resultado["motivo_revision"] = "Verificar insumo: no está activo o no controla inventario."
        return resultado

    corte = (InventarioInicialAutorizado.objects.filter(
        sucursal=sucursal,
        estado=InventarioInicialAutorizado.Estado.AUTORIZADO,
        fecha_corte__lt=instante,
    ).order_by("-fecha_corte", "-id").first())
    if corte is None:
        resultado["motivo_revision"] = "Verificar existencias: falta un corte autorizado para el insumo."
        return resultado
    inicial = (InventarioInicialDetalle.objects.filter(inventario=corte, variante=variante)
        .values_list("cantidad", flat=True).first())
    if inicial is None:
        resultado["motivo_revision"] = "Verificar existencias: falta el insumo en el corte autorizado."
        return resultado

    inicio_historial = timezone.make_aware(datetime.combine(primer_lunes, time.min))
    if corte.fecha_corte > inicio_historial:
        resultado["motivo_revision"] = "Historial insuficiente: el corte es posterior al inicio de las cuatro semanas."
        return resultado

    consumos_ventas = _consumo_ventas_por_semana(sucursal, variante, corte.fecha_corte, instante)
    ventas_totales = sum(consumos_ventas.values(), CERO)
    preparaciones = defaultdict(lambda: CERO)
    movimientos_netos = CERO
    movimientos = (MovimientoInventario.objects.filter(
        sucursal=sucursal,
        variante=variante,
        fecha_hora__gt=corte.fecha_corte,
        fecha_hora__lt=instante,
    ).exclude(tipo__in=[
        MovimientoInventario.TipoMovimiento.VENTA,
        MovimientoInventario.TipoMovimiento.INVENTARIO_INICIAL,
    ]).annotate(semana=TruncWeek("fecha_hora")).values("semana", "tipo")
        .annotate(total=Sum("cantidad")))
    for fila in movimientos:
        cantidad = fila["total"] or CERO
        tipo = fila["tipo"]
        if tipo in MovimientoInventario.TIPOS_ENTRADA:
            movimientos_netos += cantidad
        elif tipo in MovimientoInventario.TIPOS_SALIDA:
            movimientos_netos -= cantidad
        if tipo == MovimientoInventario.TipoMovimiento.PRODUCCION_SALIDA:
            preparaciones[fila["semana"].date()] += cantidad

    existencia = inicial + movimientos_netos - ventas_totales
    if existencia < 0:
        resultado["motivo_revision"] = "Verificar existencias: el saldo no es confiable."
        return resultado
    resultado["existencia_disponible"] = existencia

    actividad = set(Venta.objects.filter(
        sucursal=sucursal,
        estado=Venta.EstadoVenta.CONFIRMADA,
        fecha_hora__gte=inicio_historial,
        fecha_hora__lt=timezone.make_aware(datetime.combine(lunes_actual, time.min)),
    ).annotate(semana=TruncWeek("fecha_hora")).values_list("semana", flat=True).distinct())
    semanas_activas = {semana.date() for semana in actividad}

    total = CERO
    for indice in range(4):
        inicio = primer_lunes + timedelta(weeks=indice)
        fin = inicio + timedelta(days=6)
        if inicio not in semanas_activas:
            resultado["motivo_revision"] = "Historial insuficiente: hay una semana completa sin ventas confirmadas."
            return resultado
        consumo = consumos_ventas[inicio] + preparaciones[inicio]
        resultado["semanas"].append({"inicio": inicio, "fin": fin, "consumo": consumo})
        total += consumo

    if total <= 0:
        resultado["motivo_revision"] = "Historial insuficiente: no hay consumo de este insumo en cuatro semanas."
        return resultado

    promedio = total / Decimal("28")
    resultado["promedio_diario"] = promedio
    resultado["dias_cobertura"] = existencia / promedio
    return resultado
