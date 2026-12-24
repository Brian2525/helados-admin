# POS offline multiempresa: control previo a salida

- [ ] Ensayar juntas las migraciones pendientes de catálogo en una copia anonimizada y aislada. No aplicarlas a producción desde este clon.
- [ ] Probar respaldo y restauración de esa copia; documentar tiempos y conteos antes de actualizar.
- [ ] Conciliar por empresa y sucursal los conteos e importes de ventas, movimientos de inventario y cierres antes y después del ensayo.
- [ ] En cada dispositivo, sincronizar y revisar las ventas pendientes del contexto original antes de actualizar. Registrar UUID rechazados y conservarlos para resolución; nunca reasignar empresa, sucursal ni vendedor.
- [ ] Probar A y B con nombres de producto repetidos, B vacía, una sucursal nueva de A, roles distintos, cambio de cuenta, desconexión, reinicio, caché anterior y reintentos de sincronización.
- [ ] Coordinar la actualización del Service Worker y los cambios de servidor en una sola ventana; verificar que la nueva versión borre catálogos anteriores y conserve las ventas pendientes en IndexedDB.
- [ ] Ejecutar smoke tests de catálogo, cobro, sincronización y cierre por empresa, incluida disponibilidad manual y permisos vigentes.
- [ ] Solicitar revisión funcional y autorización humana antes de abrir a clientes.

No avanzar si queda algún catálogo o venta sin contexto atribuible, se pierde una venta pendiente, aparece una lectura o escritura cruzada, se duplica una venta o un consumo, o difieren los controles históricos.
