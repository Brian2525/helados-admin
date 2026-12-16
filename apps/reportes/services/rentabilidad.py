"""Resumen operativo estimado a partir de importes ya registrados."""

from decimal import Decimal

from django.db.models import Sum

from apps.gastos.models import Gasto
from apps.nomina.models import PagoNomina


ZERO = Decimal("0.00")


def calcular_rentabilidad_operativa(*, sucursales_qs, inicio, fin, ventas, inventario, nomina):
    """Cuenta gastos registrados y pagos de nómina aún sin Gasto asociado."""
    gastos_qs = Gasto.objects.filter(
        sucursal__in=sucursales_qs, fecha__range=(inicio, fin), estado=Gasto.Estado.REGISTRADO,
    )
    nominas_sin_gasto = PagoNomina.objects.filter(
        nomina__empleado__sucursal__in=sucursales_qs,
        nomina__isnull=False,
        gasto__isnull=True,
        fecha_pago__range=(inicio, fin),
    )
    gastos = gastos_qs.aggregate(total=Sum("monto"))["total"] or ZERO
    nomina_adicional = nominas_sin_gasto.aggregate(total=Sum("monto"))["total"] or ZERO
    ventas_netas = Decimal(str(ventas["actual"]["total"]))
    costo = Decimal(inventario["costo_consumo_estimado"])
    margen = ventas_netas - costo
    gasto_total = gastos + nomina_adicional
    evidencias = []
    if inventario["parcial"]:
        evidencias.append("costos_sin_capturar")
    if ventas["actual"].get("parcial"):
        evidencias.append("ventas_sin_conciliar")
    if nomina.get("pendientes_al_cierre", {}).get("cantidad_nominas_vencidas_sin_pago", 0):
        evidencias.append("nomina_pendiente")
    if not gastos_qs.exists() and not nominas_sin_gasto.exists() and ventas_netas:
        evidencias.append("sin_gastos_registrados")
    return {
        "ventas_netas": format(ventas_netas, ".2f"),
        "costo_consumo_estimado": format(costo, ".2f"),
        "margen_bruto_estimado": format(margen, ".2f"),
        "gastos_operativos_pagados": format(gasto_total, ".2f"),
        "resultado_operativo_estimado": format(margen - gasto_total, ".2f"),
        "gastos_desglose": {
            "gastos_registrados": format(gastos, ".2f"),
            "nomina_pagada_sin_gasto": format(nomina_adicional, ".2f"),
        },
        "parcial": bool(evidencias),
        "evidencias": evidencias,
    }
