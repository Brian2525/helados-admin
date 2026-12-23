---
name: erp-ui
description: >-
  Estándares de diseño UI, accesibilidad, Django Templates y Tailwind CSS para
  Helados Admin (POS táctil e interfaces administrativas). Usar siempre que se
  cree, modifique o revise cualquier plantilla HTML, formulario Django, componente
  visual, tabla, modal o interacción JS del ERP.
---

# Helados Admin — Skill `erp-ui`

Guía operativa única para **Antigravity (`dev2`)** y **Codex (`develop`)**.
Aplica **KISS, DRY y YAGNI** sobre la arquitectura actual (Django 5.2 Templates + Tailwind CSS + Vanilla JS).

---

## 1. Decisiones aprobadas del proyecto (inmutables salvo autorización)

- **D1 — Tailwind CSS:** Estrategia futura con **Tailwind Standalone CLI v3.4.x** (sin Node.js en producción). Mientras exista Play CDN, escribir siempre clases compatibles con v3 **y** preparadas para compilación limpia: declarar explícitamente `border` + color (`border border-slate-200`), no asumir `@tailwindcss/forms`, no usar clases dinámicas construidas por concatenación de strings.
- **D2 — Identidad visual:** Primario `sky-700` (hover `sky-800`), éxito `emerald`, error/destructivo `red`, advertencia `amber`, neutros `slate`. Prohibido introducir `gray-*`, `blue-*`, `indigo-*` o `teal-*` en pantallas nuevas.
- **D3 — Iconografía:** **SVG inline** (Heroicons o Lucide copiados como `<svg>` limpio) con `aria-hidden="true"` si acompaña texto, o `aria-label` en el `<button>` si es solo icono. Sin dependencias externas ni `data-lucide` (no está cargado). Sin emojis como elementos estructurales de UI. 100% compatible offline.
- **D4 — Componentes existentes:** Conservar los partials en `apps/core/templates/core/` sin eliminarlos. **No incluir** los partials huérfanos (`components/button.html`, `components/card.html`, `components/input.html` —es un `<button>` duplicado—, `components/modal.html`, `table.html`). Reutilizar solo los activos (`base_dashboard.html`, `base_pos.html`, `base_public.html`, `components/header.html`, `components/sidebar.html`, `pwa.html`, `ventas/pos/_nav_pos.html`) y crear partials nuevos solo cuando haya repetición real.
- **D5 — Alcance gradual:** Aplicar estas reglas a toda pantalla nueva y a los fragmentos que se modifiquen por tarea. **No** refactorizar plantillas no solicitadas ni `apps/reportes/templates/reportes/promociones.html` sin autorización.

---

## 2. Sistema visual base (tokens obligatorios)

| Categoría | Estándar obligatorio |
| :--- | :--- |
| **Neutros** | Canvas `bg-slate-100`, superficie `bg-white`, borde `border border-slate-200`, borde de control `border border-slate-300`, texto principal `text-slate-900`, secundario `text-slate-600`, auxiliar `text-slate-500`, sidebar `bg-slate-900 text-white`. |
| **Semántica** | Primario `bg-sky-700 hover:bg-sky-800 text-white` · Éxito `bg-emerald-50 border-emerald-200 text-emerald-800` / acción `bg-emerald-600 hover:bg-emerald-700` · Advertencia `bg-amber-50 border-amber-200 text-amber-900` · Error/Destructivo `bg-red-50 border-red-200 text-red-800` / acción `bg-red-600 hover:bg-red-700`. |
| **Tipografía** | Fuente del sistema (`font-sans`). Un solo `<h1>` visible por vista (`text-2xl font-bold tracking-tight text-slate-900`); secciones `<h2>` (`text-lg font-semibold text-slate-900`); cuerpo `text-sm text-slate-700`; etiquetas `text-sm font-medium text-slate-700`; metadatos `text-xs text-slate-500`. Importes y cantidades: siempre `tabular-nums`. |
| **Espaciado** | Base actual tiene `p-8` en `<section>`: **no agregar `p-6`/`p-8` extra** al contenedor raíz de la vista hija; usar `mx-auto max-w-7xl space-y-6` (listados), `max-w-3xl space-y-6` (formularios) o layout compacto en POS. Ritmo interno de tarjeta: `p-4 sm:p-6`. |
| **Bordes y sombras** | Tarjetas `rounded-xl border border-slate-200 bg-white shadow-sm` (POS táctil: `rounded-2xl`). Controles/botones Admin `rounded-lg`; POS táctil `rounded-xl`. |
| **Capas (`z-index`)** | `z-30` sticky/headers · `z-40` barra inferior POS (`_nav_pos.html`) · `z-50` modales y dropdowns · `z-[60]` confirmaciones críticas sobre modal. |
| **Foco accesible** | Obligatorio en todo elemento interactivo: `focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-700` (o `outline-red-600` en destructivos). |

---

## 3. Flujo de trabajo y carga progresiva de referencias

Antes de editar o crear UI, identifica el perfil del usuario y carga **únicamente** las referencias necesarias:

| Necesidad de la tarea | Archivo a consultar |
| :--- | :--- |
| Recetas de botones, formularios Django, tablas, tarjetas, modales, badges, mensajes y estados UX | [references/components.md](./references/components.md) |
| Pantalla de vendedor / POS táctil (iPad 10" horizontal, cobro, offline) | [references/pos-guidelines.md](./references/pos-guidelines.md) |
| Pantalla administrativa (móvil/tablet/escritorio, filtros, KPIs, gráficas, importes) | [references/admin-guidelines.md](./references/admin-guidelines.md) |
| Revisión final obligatoria antes de entregar cualquier cambio UI | [references/checklist.md](./references/checklist.md) |

### Diferencia clave entre perfiles

- **Vendedor (POS — `core/base_pos.html`):** Prioridad en velocidad, cero scroll innecesario en iPad 10" horizontal, botones grandes (`min-h-12` a `min-h-[58px]`, `touch-manipulation`), operación en una pantalla, prevención de toques accidentales y funcionamiento offline sin recursos externos.
- **Administrador (Back-office — `core/base_dashboard.html`):** Prioridad en claridad de datos, densidad equilibrada en escritorio/tablet/móvil, filtros y tablas con `overflow-x-auto`, formularios con validación clara, legibilidad de importes (`tabular-nums`, alineados a la derecha) y gráficas locales (`Chart.js` + `erp_charts.js`).

---

## 4. Estándares técnicos obligatorios

1. **Django Templates:** Extender `core/base_pos.html` (POS), `core/base_dashboard.html` (Admin) o `core/base_public.html` (acceso público). Respetar `{% csrf_token %}`, permisos en servidor y aislamiento por empresa/sucursal.
2. **Formularios:** Estilizar widgets con clases Tailwind explícitas (incluido `border border-slate-300 px-3 py-2`). Prohibido usar clases inexistentes (`form-control`, `form-select`, `tw-input`, `tw-textarea`, `tw-checkbox`).
3. **CSS personalizado:** Prohibido agregar bloques `<style>` o `style="..."` salvo `@media print` (tickets térmicos) o reglas de grid/media query de altura en iPad que Tailwind v3 no exprese limpiamente. Prohibido `!important` salvo `@media print`.
4. **JavaScript:** Usar JS únicamente cuando HTML/Django no basten (ej. totales dinámicos, modales, offline). Todo JS reutilizable nuevo va en `apps/<app>/static/<app>/js/` cargado vía `{% static %}` — nunca crear `.js` dentro de `templates/`.
5. **Anti-patrones prohibidos:**
   - `<button>` sin `type="button"` o `type="submit"`.
   - `<label>` sin `for="..."` (salvo que envuelva directamente el `<input>`).
   - `<table>` sin contenedor `overflow-x-auto`.
   - Clases `border-slate-300`/`border-gray-300` sin `border`.
   - Dependencias CDN nuevas (fuentes, iconos, librerías CSS/JS).
   - Pintar `messages` de Django ignorando `message.level_tag`.

---

## 5. Compatibilidad y uso en Antigravity y Codex

Esta skill vive en `.agents/skills/erp-ui/` (estándar abierto **Agent Skills**), descubierto automáticamente por **Antigravity** y **Codex** como **única fuente de verdad** sin duplicar archivos:

- **Antigravity (`dev2`):** Detecta `.agents/skills/erp-ui/SKILL.md` por nombre y descripción; se activa automáticamente al trabajar en UI o pidiendo *"usa la skill erp-ui"*.
- **Codex (`develop`):** Detecta `.agents/skills/erp-ui/SKILL.md` desde la raíz del repositorio una vez integrado el directorio `.agents/skills/erp-ui/` en `develop`; se invoca con `$erp-ui` o indicando *"aplica la skill erp-ui"*.
- **Verificación:** Validar siempre con `python manage.py check` y pruebas Django relevantes (`TestCase` / `Test Client`); la revisión visual se delega al desarrollador (sin Playwright).
