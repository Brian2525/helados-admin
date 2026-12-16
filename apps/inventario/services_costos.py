"""Costos de referencia vigentes y estimación de recetas por unidad."""

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

from apps.inventario.models import CostoReferenciaHistorico, Receta


def costos_referencia_para_mes(variantes, fecha):
    variantes = list(variantes)
    historicos = defaultdict(list)
    for fila in CostoReferenciaHistorico.objects.filter(
        variante_id__in=[variante.pk for variante in variantes],
    ).order_by("-vigente_desde"):
        historicos[fila.variante_id].append(fila)

    resultado = {}
    for variante in variantes:
        filas = historicos.get(variante.pk)
        if not filas:
            resultado[variante.pk] = (variante.costo_unitario_referencia, None)
            continue
        vigente = next((fila for fila in filas if fila.vigente_desde <= fecha), None)
        resultado[variante.pk] = (
            (vigente.costo_unitario, vigente.vigente_desde) if vigente else (None, None)
        )
    return resultado


def costos_recetas_estimados(variantes, fecha):
    variantes = list(variantes)
    recetas = list(Receta.objects.filter(
        variante_vendida__in=variantes, activa=True,
    ).select_related("variante_vendida", "variante_vendida__producto").prefetch_related(
        "detalles__insumo__producto",
    ))
    insumos = {
        detalle.insumo_id: detalle.insumo
        for receta in recetas for detalle in receta.detalles.all()
    }
    costos = costos_referencia_para_mes(insumos.values(), fecha)
    resultado = {}
    for receta in recetas:
        costo_conocido = Decimal("0")
        detalles_receta = list(receta.detalles.all())
        parcial = not detalles_receta
        detalles = []
        for detalle in detalles_receta:
            costo, vigencia = costos[detalle.insumo_id]
            importe = detalle.cantidad * costo if costo is not None else None
            if importe is None:
                parcial = True
            else:
                costo_conocido += importe
            detalles.append({
                "insumo_id": detalle.insumo_id,
                "insumo": str(detalle.insumo),
                "cantidad": format(detalle.cantidad, "f"),
                "unidad": detalle.insumo.unidad_medida,
                "costo_unitario": format(costo, "f") if costo is not None else None,
                "vigente_desde": vigencia.isoformat() if vigencia else None,
                "importe": format(importe, "f") if importe is not None else None,
            })
        resultado[receta.variante_vendida_id] = {
            "variante_id": receta.variante_vendida_id,
            "variante": str(receta.variante_vendida),
            "momento_consumo": receta.momento_consumo,
            "costo_unitario_estimado": format(
                costo_conocido.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), ".2f",
            ),
            "parcial": parcial,
            "detalle": detalles,
        }
    return resultado
