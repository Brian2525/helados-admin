"""Configuración reproducible de la fecha fija de transición de CAJ-01."""

import os
from datetime import date
from decimal import Decimal


CAJA_CORTES_DESDE = date.fromisoformat(
    os.environ.get("CAJA_CORTES_DESDE", "2026-12-14")
)

FONDO_CAMBIO = Decimal("400.00")
