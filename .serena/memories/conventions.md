# Convenciones de desarrollo
- Seguir `AGENTS.md`. Revisar `git status` antes de editar, respetar cambios ajenos y limitar el alcance. Consultar símbolos y referencias con Serena. Explicar decisiones en español.
- Símbolos de dominio en español. Reutilizar lógica en `services.py` y mantener las vistas web en `views.py`.
- Preservar permisos y filtros por empresa y sucursal. Acceso compartido en `apps/sucursales/acceso.py` y `apps/core/mixins.py`. Ver roles y contexto en `mem:multiempresa_permisos`.
- Dinero con `Decimal`. Conservar `transaction.atomic`, ventas y cierres históricos. Evitar movimientos de inventario duplicados. No editar migraciones históricas aplicadas ni ejecutar migraciones sin autorización.