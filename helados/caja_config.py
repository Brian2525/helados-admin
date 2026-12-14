"""Configuración reproducible de la fecha fija de transición de CAJ-01."""

import os
from datetime import date


CAJA_CORTES_DESDE = date.fromisoformat(
    os.environ.get("CAJA_CORTES_DESDE", "2026-12-15")
)
