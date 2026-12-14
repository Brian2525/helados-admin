# CAJ-01: activación de cortes de caja

`helados/settings.py` está excluido de Git. En cada entorno, importar la configuración versionada:

```python
from .caja_config import CAJA_CORTES_DESDE
```

`CAJA_CORTES_DESDE` acepta una fecha ISO `YYYY-MM-DD` como variable de entorno y usa
`2026-12-15` por defecto. Debe ser una fecha fija posterior al último consolidado
histórico de cada sucursal. Si una fecha tiene `VentaDiaria` anterior sin cortes, el
servicio rechaza el nuevo corte para evitar sobrescribir importes históricos.

Antes de activar en producción: respaldar la base, revisar y aplicar las migraciones
0014 y 0015, configurar la fecha de transición y programar el comando existente
`python manage.py cerrar_cajas` después de medianoche. El comando procesa las ventas
pendientes de ayer. No es necesario instalar otro servicio.

El corte automático queda pendiente de verificación física y aparece en el dashboard
administrativo. El administrador autorizado ingresa el efectivo contado y una
observación; el total vendido y los importes originales del corte no cambian.
