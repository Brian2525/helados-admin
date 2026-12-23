# Checklist de Revisión Frontend — `erp-ui`

Aplicar antes de cerrar cualquier pantalla nueva o modificación de interfaz en `dev2` o `develop`.

## 1. Identidad visual y Tailwind CSS
- [ ] Usa neutros `slate`, primario `sky-700` (`hover:bg-sky-800`), éxito `emerald`, advertencia `amber`, error/destructivo `red`.
- [ ] No introduce `gray-*`, `blue-*`, `indigo-*` ni `teal-*` nuevos.
- [ ] Todo borde declara explícitamente `border` + color (`border border-slate-200` / `border-slate-300`), compatible con Tailwind Standalone CLI v3.4.x.
- [ ] No usa clases fantasma (`form-control`, `form-select`, `tw-input`, `tw-textarea`, `tw-checkbox`).
- [ ] Sin bloques `<style>` ni `style="..."` innecesarios (excepto `@media print` o ajuste puntual de altura POS).
- [ ] Iconos en **SVG inline** (sin `data-lucide`, sin CDNs de iconos, sin emojis estructurales).

## 2. Componentes y estados UX
- [ ] Todo `<button>` declara `type="button"` o `type="submit"`.
- [ ] Formularios muestran errores de campo y `non_field_errors` con `role="alert"`.
- [ ] Acciones críticas previenen doble envío y muestran estado de carga; acciones destructivas piden confirmación clara.
- [ ] Estados vacíos indican qué falta y la acción disponible (con `colspan` exacto en tablas).
- [ ] Mensajes de Django distinguen `error`, `warning`, `success` e `info` por `message.level_tag`.
- [ ] Modales tienen `role="dialog"`, `aria-modal="true"`, `aria-labelledby`, cierre con `Escape` y backdrop, y restauran el foco.

## 3. Responsive (escritorio, iPad 10" horizontal y móvil)
- [ ] No duplica `p-6`/`p-8` innecesariamente sobre el padding de la plantilla base.
- [ ] Todas las `<table>` están envueltas en `overflow-x-auto`.
- [ ] Contenedores flex/grid con texto largo o tablas incluyen `min-w-0` para evitar desbordamiento horizontal.
- [ ] En **POS**: iPad 10" horizontal opera sin scroll excesivo, botones `>= 48px` (`touch-manipulation`), sin depender de recursos externos (offline-safe), y margen inferior `pb-24`/`pb-28` si incluye `_nav_pos.html`.
- [ ] En **Admin**: importes con `tabular-nums` y `text-right`, filtros adaptados a 1/2/4 columnas sin apretarse junto al sidebar `w-64`.

## 4. Accesibilidad y seguridad técnica
- [ ] Un solo `<h1>` principal claro; encabezados en orden lógico (`h1` → `h2` → `h3`).
- [ ] Todos los `<label>` asociados mediante `for="..."` (o envolviendo su control).
- [ ] Todos los `<svg>` decorativos llevan `aria-hidden="true"`; botones solo-icono llevan `aria-label`.
- [ ] Foco visible (`focus-visible:outline`) en todos los enlaces, botones y controles.
- [ ] JS nuevo reutilizable ubicado en `apps/<app>/static/<app>/js/` (nunca en `templates/`).
- [ ] Sin cambios a lógica de negocio, permisos, modelos, reportes ni archivos fuera del alcance.

## 5. Validación técnica en terminal
- [ ] Ejecutar `python manage.py check`.
- [ ] Ejecutar las pruebas Django (`TestCase` / `Test Client`) de los módulos tocados (sin Playwright).
- [ ] Revisar `git status`, `git diff` y `git diff --check`; indicar al desarrollador qué validar visualmente en escritorio, móvil e iPad horizontal.
