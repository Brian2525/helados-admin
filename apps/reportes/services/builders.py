from apps.reportes.services.serializers import serialize_value


def _construir_alcance(*, sucursal, sucursales_qs) -> dict:
    sucursales_incluidas = list(
        sucursales_qs.order_by("nombre").values("id", "nombre")
    )

    return {
        "consolidado": sucursal is None,
        "sucursal_id": sucursal.id if sucursal else None,
        "sucursal_nombre": sucursal.nombre if sucursal else None,
        "sucursales_incluidas": sucursales_incluidas,
    }


def _construir_periodo(*, rango_actual, rango_anterior, tipo_periodo="mensual") -> dict:
    return {
        "tipo": tipo_periodo,
        "anio": rango_actual.anio,
        "mes": rango_actual.mes,
        "inicio": rango_actual.inicio,
        "fin": rango_actual.fin,
        "periodo_anterior": {
            "anio": rango_anterior.anio,
            "mes": rango_anterior.mes,
            "inicio": rango_anterior.inicio,
            "fin": rango_anterior.fin,
        },
    }


def _construir_advertencias(*, ventas, gastos, nomina, cuentas_por_pagar) -> list[dict]:
    advertencias = [
        {
            "codigo": "gastos_nomina_pueden_solaparse",
            "detalle": (
                "Gastos y nómina se reportan por separado. Si existen gastos "
                "categorizados como nómina, pueden representar el mismo fenómeno "
                "económico desde otra capa de registro."
            ),
        },
        {
            "codigo": "nomina_sucursal_no_historica",
            "detalle": (
                "La sucursal de nómina se asigna mediante Nomina -> Empleado -> "
                "sucursal actual. Si un empleado cambia de sucursal, la atribución "
                "histórica puede variar."
            ),
        },
        {
            "codigo": "nomina_pagos_sin_nomina_excluidos",
            "detalle": (
                "Los pagos de nómina sin relación a una nómina específica se "
                "excluyen del reporte porque no pueden asignarse confiablemente "
                "a un propietario ni a una sucursal."
            ),
        },
        {
            "codigo": "cuentas_por_pagar_saldo_calculado_por_movimientos",
            "detalle": (
                "Las cuentas por pagar se calculan por fecha de creación, pagos "
                "registrados y saldo acumulado al cierre. No dependen del estatus "
                "actual del modelo."
            ),
        },
    ]

    if ventas.get("fuentes", {}).get("consolidado_historico", 0) or ventas.get("fuentes", {}).get("consolidado_sin_tickets", 0):
        advertencias.append({
            "codigo": "ventas_con_consolidado_sin_detalle",
            "detalle": "Algunos días usan VentaDiaria porque no hay detalle transaccional confiable.",
        })

    if ventas.get("actual", {}).get("parcial"):
        advertencias.append({
            "codigo": "ventas_conciliacion_pendiente",
            "detalle": "Revisa las incidencias de tickets, cortes y cierres del periodo.",
        })

    if ventas.get("actual", {}).get("dias_con_ventas", ventas.get("actual", {}).get("registros_diarios", 0)) == 0:
        advertencias.append(
            {
                "codigo": "ventas_sin_registros_en_periodo",
                "detalle": "No se encontraron registros de ventas en el periodo actual.",
            }
        )

    if gastos.get("actual", {}).get("cantidad_registros", 0) == 0:
        advertencias.append(
            {
                "codigo": "gastos_sin_registros_en_periodo",
                "detalle": "No se encontraron gastos registrados en el periodo actual.",
            }
        )

    if nomina.get("actual", {}).get("cantidad_pagos", 0) == 0:
        advertencias.append(
            {
                "codigo": "nomina_sin_pagos_en_periodo",
                "detalle": "No se encontraron pagos de nómina en el periodo actual.",
            }
        )

    if (
        cuentas_por_pagar.get("actual", {}).get("cuentas_creadas_count", 0) == 0
        and cuentas_por_pagar.get("actual", {}).get("pagos_realizados_count", 0) == 0
        and cuentas_por_pagar.get("actual", {}).get("cuentas_con_saldo_al_cierre", 0) == 0
    ):
        advertencias.append(
            {
                "codigo": "cuentas_por_pagar_sin_movimiento_en_periodo",
                "detalle": (
                    "No se encontraron cuentas por pagar creadas, pagos aplicados "
                    "ni saldos abiertos al cierre en el alcance consultado."
                ),
            }
        )

    return advertencias


def construir_snapshot_reporte_mensual(
    *,
    propietario,
    sucursal,
    sucursales_qs,
    rango_actual,
    rango_anterior,
    tipo_periodo="mensual",
    generado_por,
    generado_en,
    ventas,
    gastos,
    nomina,
    cuentas_por_pagar,
    sucursales_resumen,
    inventario=None,
    rentabilidad=None,
    schema_version=5,
) -> dict:
    inventario = inventario or {
        "costo_consumo_estimado": "0.00", "estimado": True,
        "parcial": False, "detalle": [], "productos_receta": [],
    }
    advertencias = _construir_advertencias(
        ventas=ventas,
        gastos=gastos,
        nomina=nomina,
        cuentas_por_pagar=cuentas_por_pagar,
    )
    if inventario["parcial"]:
        advertencias.append({
            "codigo": "costo_consumo_inventario_parcial",
            "detalle": "Hay cantidades consumidas sin costo unitario de referencia.",
        })
    snapshot = {
        "schema_version": schema_version,
        "tipo": "reporte_mensual" if tipo_periodo == "mensual" else "reporte_periodico",
        "propietario": {
            "id": propietario.id,
            "username": propietario.username,
        },
        "alcance": _construir_alcance(
            sucursal=sucursal,
            sucursales_qs=sucursales_qs,
        ),
        "periodo": _construir_periodo(
            rango_actual=rango_actual,
            rango_anterior=rango_anterior,
            tipo_periodo=tipo_periodo,
        ),
        "generado": {
            "en": generado_en,
            "por_usuario_id": generado_por.id if generado_por else None,
            "por_username": generado_por.username if generado_por else None,
        },
        "modulos_incluidos": [
            "ventas",
            "gastos",
            "nomina",
            "cuentas_por_pagar",
            "sucursales",
            "costo_consumo_inventario",
            "rentabilidad_operativa_estimada",
        ],
        "modulos_pendientes": [],
        "fuentes": {
            "ventas": "Venta confirmada; VentaDiaria como respaldo histórico o sin tickets",
            "gastos": "Gasto",
            "nomina_pagada": "PagoNomina",
            "nomina_pendiente": "Nomina",
            "cuentas_por_pagar": "CuentaPorPagar",
            "pagos_cuentas_por_pagar": "PagoCuentaPorPagar",
            "costo_consumo_inventario": "VentaDetalle y MovimientoInventario.produccion_salida",
            "rentabilidad_operativa_estimada": "Gasto registrado y PagoNomina sin Gasto asociado; por fecha de pago o registro",
        },
        "ventas": ventas,
        "gastos": gastos,
        "nomina": nomina,
        "cuentas_por_pagar": cuentas_por_pagar,
        "inventario": inventario,
        "rentabilidad": rentabilidad,
        "sucursales": sucursales_resumen,
        "advertencias": advertencias,
    }

    return serialize_value(snapshot)
