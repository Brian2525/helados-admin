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

Para identificar la venta confirmada anterior a la transición, consultar las ventas
de la sucursal y fecha afectadas en el historial de ventas (VEN-05, VEN-06 y VEN-07).
Comparar ID, fecha y hora, método de pago, importe y estado con el ticket y con el
consolidado `VentaDiaria` de ese día. Una venta anterior a `CAJA_CORTES_DESDE` puede
tener `corte_caja_id` vacío: eso no implica que esté sin cobrar ni autoriza a crear
otro corte. Guardar la referencia del ID y las evidencias fuera de Git; no modificar
la venta, el consolidado ni los importes históricos para reconciliarla.
