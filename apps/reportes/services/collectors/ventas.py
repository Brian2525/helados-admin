"""Ventas netas por tickets y conciliación con los cierres diarios."""

from collections import defaultdict
from decimal import Decimal

from django.utils import timezone

from apps.ventas.models import CierreDiario, CorteCaja, Venta, VentaDiaria
from apps.ventas.services_cortes import fecha_transicion_cortes


ZERO = Decimal("0.00")
CAMPOS = ("total", "efectivo", "tarjeta", "otro")


def _build_variation(actual, anterior):
    diferencia = actual - anterior
    return {
        "actual": actual,
        "periodo_anterior": anterior,
        "variacion_absoluta": diferencia,
        "variacion_porcentual": (diferencia / anterior * 100) if anterior else None,
        "comparable": bool(anterior),
    }


def _datos_periodo(sucursales_qs, inicio, fin):
    sucursales = dict(sucursales_qs.values_list("id", "nombre"))
    transicion = fecha_transicion_cortes()
    diarios = {
        (fila["sucursal_id"], fila["fecha"]): fila
        for fila in VentaDiaria.objects.filter(
            sucursal_id__in=sucursales, fecha__range=(inicio, fin),
        ).values("sucursal_id", "fecha", "efectivo", "tarjeta", "otro")
    }
    cierres = {
        (fila["sucursal_id"], fila["fecha"]): fila
        for fila in CierreDiario.objects.filter(
            sucursal_id__in=sucursales, fecha__range=(inicio, fin),
        ).values("sucursal_id", "fecha", "estado", "completado_en")
    }
    tickets = defaultdict(lambda: {
        "total": ZERO, "efectivo": ZERO, "tarjeta": ZERO, "otro": ZERO,
        "confirmados": 0, "anulados": 0, "sin_corte": 0, "posteriores_cierre": 0,
    })
    for venta in Venta.objects.filter(
        sucursal_id__in=sucursales, fecha_hora__date__range=(inicio, fin),
    ).values("sucursal_id", "fecha_hora", "estado", "total", "efectivo", "tarjeta", "corte_caja_id"):
        fecha = timezone.localtime(venta["fecha_hora"]).date()
        clave = (venta["sucursal_id"], fecha)
        datos = tickets[clave]
        if venta["estado"] != Venta.EstadoVenta.CONFIRMADA:
            datos["anulados"] += 1
            continue
        datos["confirmados"] += 1
        datos["total"] += venta["total"]
        datos["efectivo"] += venta["efectivo"]
        datos["tarjeta"] += venta["tarjeta"]
        datos["otro"] += venta["total"] - venta["efectivo"] - venta["tarjeta"]
        if venta["corte_caja_id"] is None:
            datos["sin_corte"] += 1
        cierre = cierres.get(clave)
        if cierre and cierre["completado_en"] and venta["fecha_hora"] > cierre["completado_en"]:
            datos["posteriores_cierre"] += 1

    cortes = defaultdict(lambda: ZERO)
    for corte in CorteCaja.objects.filter(
        sucursal_id__in=sucursales, fecha__range=(inicio, fin),
    ).values("sucursal_id", "fecha", "efectivo", "tarjeta", "otro"):
        cortes[(corte["sucursal_id"], corte["fecha"])] += (
            corte["efectivo"] + corte["tarjeta"] + corte["otro"]
        )

    total = {campo: ZERO for campo in CAMPOS}
    por_sucursal = defaultdict(lambda: {
        **{campo: ZERO for campo in CAMPOS},
        "registros_diarios": 0, "fechas_unicas_registradas": 0, "dias_con_ventas": 0,
    })
    fuentes = {"tickets": 0, "consolidado_historico": 0, "consolidado_sin_tickets": 0}
    incidencias = []
    dias_con_ventas = set()
    for clave in sorted(set(diarios) | set(tickets)):
        sucursal_id, fecha = clave
        diario = diarios.get(clave)
        ticket = tickets.get(clave)
        hay_tickets = bool(ticket and (ticket["confirmados"] or ticket["anulados"]))
        if diario and not hay_tickets:
            fuente = "consolidado_historico" if fecha < transicion else "consolidado_sin_tickets"
            montos = {campo: diario[campo] for campo in ("efectivo", "tarjeta", "otro")}
            montos["total"] = sum(montos.values(), ZERO)
            incidencias.append({"codigo": fuente, "sucursal_id": sucursal_id, "fecha": fecha})
        else:
            fuente = "tickets"
            montos = {campo: ticket[campo] for campo in CAMPOS}
        fuentes[fuente] += 1
        resumen = por_sucursal[sucursal_id]
        for campo in CAMPOS:
            total[campo] += montos[campo]
            resumen[campo] += montos[campo]
        if diario:
            resumen["registros_diarios"] += 1
            resumen["fechas_unicas_registradas"] += 1
        if montos["total"]:
            resumen["dias_con_ventas"] += 1
            dias_con_ventas.add(clave)

        if hay_tickets:
            importe_cierre = cortes.get(clave)
            if importe_cierre is None and diario:
                importe_cierre = diario["efectivo"] + diario["tarjeta"] + diario["otro"]
            if importe_cierre is not None and importe_cierre != ticket["total"]:
                incidencias.append({
                    "codigo": "diferencia_tickets_cierre", "sucursal_id": sucursal_id,
                    "fecha": fecha, "tickets": ticket["total"], "cierre": importe_cierre,
                })
            if fecha >= transicion:
                cierre = cierres.get(clave)
                if not cierre or cierre["estado"] not in (
                    CierreDiario.Estado.COMPLETADO, CierreDiario.Estado.REVISADO,
                ):
                    incidencias.append({"codigo": "sin_cierre_diario", "sucursal_id": sucursal_id, "fecha": fecha})
                if ticket["sin_corte"]:
                    incidencias.append({
                        "codigo": "tickets_sin_corte", "sucursal_id": sucursal_id,
                        "fecha": fecha, "cantidad": ticket["sin_corte"],
                    })
                if ticket["posteriores_cierre"]:
                    incidencias.append({
                        "codigo": "ventas_posteriores_cierre", "sucursal_id": sucursal_id,
                        "fecha": fecha, "cantidad": ticket["posteriores_cierre"],
                    })
            elif not diario:
                incidencias.append({
                    "codigo": "sin_consolidado_historico", "sucursal_id": sucursal_id, "fecha": fecha,
                })

    total["registros_diarios"] = len(diarios)
    total["fechas_unicas_registradas"] = len({fecha for _, fecha in diarios})
    total["dias_con_ventas"] = len(dias_con_ventas)
    total["parcial"] = bool(incidencias)
    return {
        "actual": total,
        "por_sucursal": [
            {"sucursal_id": sid, "sucursal_nombre": sucursales[sid], **datos}
            for sid, datos in sorted(por_sucursal.items(), key=lambda item: sucursales[item[0]])
        ],
        "fuentes": fuentes,
        "incidencias": incidencias,
    }


def obtener_metricas_ventas(*, sucursales_qs, inicio, fin, inicio_anterior, fin_anterior):
    actual = _datos_periodo(sucursales_qs, inicio, fin)
    anterior = _datos_periodo(sucursales_qs, inicio_anterior, fin_anterior)
    return {
        "actual": actual["actual"],
        "periodo_anterior": anterior["actual"],
        "comparaciones": {
            campo: _build_variation(actual["actual"][campo], anterior["actual"][campo])
            for campo in CAMPOS
        },
        "por_sucursal": actual["por_sucursal"],
        "fuentes": actual["fuentes"],
        "incidencias": actual["incidencias"],
    }
