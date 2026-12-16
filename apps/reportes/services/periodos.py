# apps/reportes/services/periodos.py

import calendar
from dataclasses import dataclass
from datetime import date

from django.core.exceptions import ValidationError
from django.utils import timezone


@dataclass(frozen=True)
class RangoPeriodo:
    anio: int
    mes: int
    inicio: date
    fin: date


def validar_periodo(anio: int, mes: int) -> None:
    if mes < 1 or mes > 12:
        raise ValidationError({"mes": "El mes debe estar entre 1 y 12."})

    if anio < 2000 or anio > 2100:
        raise ValidationError({"anio": "El año está fuera del rango permitido."})

    anio_actual = timezone.localdate().year
    if anio > anio_actual + 1:
        raise ValidationError(
            {"anio": "No se permite generar reportes para años demasiado futuros."}
        )


def obtener_rango_mensual(anio: int, mes: int) -> RangoPeriodo:
    validar_periodo(anio, mes)

    ultimo_dia = calendar.monthrange(anio, mes)[1]

    return RangoPeriodo(
        anio=anio,
        mes=mes,
        inicio=date(anio, mes, 1),
        fin=date(anio, mes, ultimo_dia),
    )


def obtener_periodo_anterior(anio: int, mes: int) -> RangoPeriodo:
    validar_periodo(anio, mes)

    if mes == 1:
        anio_anterior = anio - 1
        mes_anterior = 12
    else:
        anio_anterior = anio
        mes_anterior = mes - 1

    return obtener_rango_mensual(anio_anterior, mes_anterior)


MESES_POR_PERIODO = {"mensual": 1, "bimestral": 2, "trimestral": 3, "anual": 12}


def obtener_rango_fijo(anio: int, mes: int, tipo: str) -> RangoPeriodo:
    validar_periodo(anio, mes)
    meses = MESES_POR_PERIODO.get(tipo)
    if meses is None:
        raise ValidationError({"tipo_periodo": "Selecciona un periodo válido."})
    if (mes - 1) % meses or mes + meses - 1 > 12:
        raise ValidationError({"mes": "Selecciona el primer mes de un periodo fijo."})
    mes_final = mes + meses - 1
    return RangoPeriodo(
        anio=anio, mes=mes, inicio=date(anio, mes, 1),
        fin=date(anio, mes_final, calendar.monthrange(anio, mes_final)[1]),
    )


def obtener_rango_fijo_anterior(anio: int, mes: int, tipo: str) -> RangoPeriodo:
    meses = MESES_POR_PERIODO.get(tipo)
    if meses is None:
        raise ValidationError({"tipo_periodo": "Selecciona un periodo válido."})
    mes_anterior = mes - meses
    return obtener_rango_fijo(anio - 1 if mes_anterior < 1 else anio,
                              mes_anterior + 12 if mes_anterior < 1 else mes_anterior, tipo)
