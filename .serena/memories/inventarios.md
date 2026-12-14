# Inventario por sucursal

## Existencias y consumo · `apps/inventario/services.py`
- Rige la segunda definición de `existencia_teorica_diaria(sucursal, fecha, fecha_hora_fin=None)`. Fin con zona horaria, por defecto medianoche local del día siguiente. Toma el último `InventarioInicialAutorizado` en estado `AUTORIZADO` anterior al fin, con desempate por mayor id.
- Incluye variantes activas de productos activos con control de inventario. Sin corte o sin `InventarioInicialDetalle` para la variante, devuelve `sin_inventario_inicial=True`, `cantidad_teorica=None` y consumo y movimientos en cero.
- `cantidad_teorica = inicial + movimientos_netos - consumo_teorico`. Ventas y movimientos de la sucursal cumplen `corte < fecha_hora < fin`. Suma `MovimientoInventario.cantidad_firmada` excluyendo `VENTA` e `INVENTARIO_INICIAL` para evitar duplicidades.
- `consumo_teorico_desde_corte` usa `_detalles_venta_para_consumo` (ventas confirmadas) y acumula `consumo_detalle_venta` por id de insumo sin crear movimientos.
- Receta activa de `VENTA` consume cada insumo según cantidad vendida × cantidad de receta. En `PREPARACION` consume la variante vendida. Sin receta consume esa variante si el producto controla inventario. Una receta inactiva omite el consumo base. En todos los casos suma `cantidad_consumida` de modificadores con insumo (relaciones en `mem:modificadores`).
- Consultas por variante en `existencias_actuales_por_variante`. Operaciones atómicas en `registrar_preparacion`, `registrar_entrada_inventario`, `registrar_merma` y `realizar_recuento`.

## Modelos · `apps/inventario/models.py`
- `CategoriaProducto` → `Producto` → `VarianteProducto`. `Receta.variante_vendida` es 1:1 y `RecetaDetalle.insumo` identifica el componente.
- `MovimientoInventario` vincula sucursal y variante, opcionalmente venta y detalle. `clean` exige cantidad positiva. `cantidad_firmada` suma entradas y resta salidas.
- `InventarioDiario` es único por sucursal, variante y fecha. Su propiedad `inventario_inicial` lee el conteo físico anterior o cero. El cálculo teórico usa el corte autorizado. `consumo` resta el conteo actual al anterior. `diferencia` es físico menos teórico o `None` si falta el teórico.

## Cierre · `apps/inventario/views.py`
`CierreInventarioView.get_existencias` llama a `existencia_teorica_diaria` para la sucursal activa y fecha local. El `post` atómico bloquea cambios con `CierreDiario` completado o revisado (flujo en `mem:cierres`). Valida el formulario y guarda con `InventarioDiario.objects.update_or_create` el conteo, la cantidad teórica y el consumo teórico de las variantes encontradas. No crea movimientos.