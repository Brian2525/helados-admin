# Lineamientos de Interfaces POS — `erp-ui`

Aplica a todas las pantallas operativas de sucursal que extienden `core/base_pos.html`.
Referencias reales del repositorio: [nueva_venta.html](../../../../apps/ventas/templates/ventas/pos/nueva_venta.html), [cobro.html](../../../../apps/ventas/templates/ventas/pos/cobro.html), [mas.html](../../../../apps/ventas/templates/ventas/pos/mas.html) y [_nav_pos.html](../../../../apps/ventas/templates/ventas/pos/_nav_pos.html).

---

## 1. Principios de diseño para vendedor (iPad 10" horizontal)

Viewport objetivo principal: **iPad 10" horizontal (`1024×768` / `1080×810` / `1180×820`)**, con soporte degradado limpio a móvil (`360px+`).

1. **Una sola pantalla por tarea:** catálogo + carrito juntos (`nueva_venta.html`), resumen + métodos de pago juntos (`cobro.html`). Evitar wizards de 4–5 pasos cuando 1–2 pantallas bastan.
2. **Altura útil primero:** el header global y la barra inferior (`_nav_pos.html`, `72px`) ya consumen altura vertical; limitar listas internas con `max-h-[min(42vh,340px)] overflow-y-auto overscroll-contain` y usar `@media (max-height: 750px)` si hace falta compactar en iPad horizontal.
3. **Interacción táctil cómoda:**
   - Objetivos táctiles mínimos `min-h-12` (48px); acciones principales (cobrar, método de pago, tarjetas de menú) `min-h-[58px]` a `min-h-20`.
   - Incluir `touch-manipulation` y feedback táctil `active:scale-[0.98]` en botones y tarjetas clicables.
   - Separación mínima `gap-2` o `gap-3` entre botones críticos para evitar toques accidentales.
4. **Prevención de errores operativos:**
   - Bloquear doble cobro/envío deshabilitando el botón tras el primer toque y respetando `operacion_uuid` / idempotencia en backend.
   - Separar visualmente acciones destructivas (`Anular`, `Descartar`) de acciones de confirmación (`Cobrar` en `emerald-600`).
   - Mostrar siempre la **sucursal activa** de forma visible y sin ambigüedad.
5. **Compatibilidad offline obligatoria:**
   - Cero dependencias de recursos externos (sin fuentes web, sin CDN de iconos, sin scripts remotos nuevos).
   - Iconos exclusivamente en **SVG inline**.
   - Mantener los avisos de conectividad/pendientes accesibles (`role="status" aria-live="polite"`) y compatibles con [pos_offline.js](../../../../apps/ventas/static/ventas/pos_offline.js) y [pos_offline_sw.js](../../../../apps/ventas/static/ventas/pos_offline_sw.js).
6. **Navegación inferior (`_nav_pos.html`):**
   - Toda vista que incluya `_nav_pos.html` debe dejar margen inferior suficiente (`pb-24` o `pb-28`) para que el último control nunca quede tapado por la barra fija (`z-40`).
   - En pantallas de foco crítico (ej. `cobro.html`), omitir la barra inferior y ofrecer botón explícito `← Volver`.

---

## 2. Ejemplo real de interfaz POS (estandarizado)

Basado en la arquitectura real de [cobro.html](../../../../apps/ventas/templates/ventas/pos/cobro.html) y [nueva_venta.html](../../../../apps/ventas/templates/ventas/pos/nueva_venta.html), aplicando la paleta aprobada (`sky-700`, `slate`, `emerald`, `red`), SVG inline y accesibilidad:

```html
{% extends "core/base_pos.html" %}
{% block title %}Cobro rápido{% endblock %}
{% block page_title %}Cobro{% endblock %}

{% block content %}
<div class="mx-auto max-w-6xl space-y-4 pb-6">
    <!-- Encabezado compacto -->
    <header class="flex flex-wrap items-center justify-between gap-3">
        <a href="{% url 'ventas:pos_nueva_venta' %}"
           class="inline-flex min-h-12 items-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-50 touch-manipulation focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-700">
            <svg class="h-5 w-5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                <path stroke-linecap="round" stroke-linejoin="round" d="M15 19l-7-7 7-7"/>
            </svg>
            Volver al catálogo
        </a>
        <div class="text-right">
            <h1 class="text-xl font-bold text-slate-900">Confirmar cobro</h1>
            <p class="text-xs text-slate-500">Sucursal: {{ sucursal_activa.nombre }}</p>
        </div>
    </header>

    <!-- Estado de error inline (sin alert() nativo) -->
    <div id="pos-error" role="alert" aria-live="assertive"
         class="hidden rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm font-semibold text-red-800"></div>

    <!-- Dos columnas en iPad horizontal (md/lg), apilado en móvil -->
    <div class="grid grid-cols-1 gap-4 md:grid-cols-12 md:items-start">
        <!-- Resumen de venta (scrollable internamente para no perder el CTA) -->
        <section class="min-w-0 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm md:col-span-7">
            <div class="flex items-center justify-between border-b border-slate-200 px-4 py-3">
                <h2 class="text-sm font-semibold text-slate-900">Resumen de venta</h2>
                <span class="text-xs font-medium text-slate-500">{{ items|length }} productos</span>
            </div>
            <ul class="max-h-[42vh] divide-y divide-slate-200 overflow-y-auto overscroll-contain">
                {% for item in items %}
                    <li class="flex items-center justify-between gap-3 px-4 py-3">
                        <div class="min-w-0">
                            <p class="truncate text-sm font-semibold text-slate-900">{{ item.producto_nombre }}</p>
                            <p class="text-xs text-slate-500">{{ item.variante_nombre }} × {{ item.cantidad }}</p>
                        </div>
                        <span class="shrink-0 text-sm font-semibold tabular-nums text-slate-900">${{ item.subtotal|floatformat:2 }}</span>
                    </li>
                {% endfor %}
            </ul>
            <div class="flex items-center justify-between border-t border-slate-200 bg-slate-50 px-4 py-3">
                <span class="text-sm font-semibold text-slate-700">Total a cobrar</span>
                <span class="text-2xl font-bold tabular-nums text-slate-900">${{ total|floatformat:2 }}</span>
            </div>
        </section>

        <!-- Panel táctil de método y confirmación -->
        <section class="min-w-0 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm md:col-span-5">
            <h2 class="mb-3 text-sm font-semibold text-slate-900">Método de pago</h2>
            <div class="grid grid-cols-2 gap-3">
                <button type="button" data-metodo="efectivo"
                        class="min-h-[58px] rounded-xl border border-slate-300 bg-white px-4 py-3 text-base font-semibold text-slate-900 transition hover:border-sky-700 hover:bg-sky-50 active:scale-[0.98] touch-manipulation focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700">
                    Efectivo
                </button>
                <button type="button" data-metodo="tarjeta"
                        class="min-h-[58px] rounded-xl border border-slate-300 bg-white px-4 py-3 text-base font-semibold text-slate-900 transition hover:border-sky-700 hover:bg-sky-50 active:scale-[0.98] touch-manipulation focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700">
                    Tarjeta
                </button>
            </div>

            <button type="submit" id="btn-confirmar-cobro"
                    class="mt-4 inline-flex min-h-[58px] w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 px-5 py-3 text-base font-bold text-white shadow-sm transition hover:bg-emerald-700 active:scale-[0.98] touch-manipulation focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-600 disabled:cursor-not-allowed disabled:opacity-50">
                Cobrar ${{ total|floatformat:2 }}
            </button>
        </section>
    </div>
</div>
{% endblock %}
```
