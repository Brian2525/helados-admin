# Lineamientos de Interfaces Administrativas — `erp-ui`

Aplica a pantallas de gestión, finanzas, inventario administrativo, dashboard y reportes que extienden `core/base_dashboard.html`.
Referencias reales del repositorio: [empresas.html](../../../../apps/sucursales/templates/sucursales/empresas.html), [gastos/form.html](../../../../apps/gastos/templates/gastos/form.html), [home.html](../../../../apps/dashboard/templates/dashboard/home.html) y [erp_charts.js](../../../../apps/core/static/core/js/erp_charts.js).

---

## 1. Principios de diseño administrativo (móvil, tablet y escritorio)

1. **Ancho y espaciado consistente:**
   - Listados/dashboards: `mx-auto max-w-7xl space-y-6`.
   - Formularios CRUD: `mx-auto max-w-3xl space-y-6`.
   - No envolver la vista en `p-6`/`p-8` extra mientras `base_dashboard.html` mantenga `p-8` en `<section>`.
   - Considerar que el sidebar ocupa `w-64` (256px) desde `md:`; en tablet `1024px` el área útil ronda `700px`, por lo que los grids de filtros deben ser `grid-cols-1 sm:grid-cols-2 lg:grid-cols-4` (no `md:grid-cols-5`).
2. **Filtros y tablas:**
   - Toda barra de filtros incluye `<label for="...">` en cada campo, botón primario `Filtrar` (`bg-sky-700`) y enlace secundario `Limpiar`.
   - Toda `<table>` va dentro de `<div class="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">`.
   - Mostrar filtros activos o estado vacío explícito cuando la búsqueda no devuelva resultados.
3. **Legibilidad de importes monetarios y KPIs:**
   - Usar `tabular-nums`, formato de 2 decimales (`floatformat:2`), alineación derecha (`text-right`) en tablas y `whitespace-nowrap`.
   - Diferenciar montos negativos/adeudos con `text-red-700` y saldos positivos/ingresos con `text-emerald-700` (nunca depender solo del color; conservar el signo `-`).
   - En vistas con privacidad de importes (referencia: [home.html](../../../../apps/dashboard/templates/dashboard/home.html#L148-L176) y [hoy.html](../../../../apps/dashboard/templates/dashboard/hoy.html#L79)), usar `aria-pressed` y SVG inline para el botón mostrar/ocultar.
4. **Reportes y gráficas:**
   - Reutilizar exclusivamente **Chart.js 4.4.9 vendoreado** (`core/vendor/chartjs/chart.umd.min.js`) y el wrapper [erp_charts.js](../../../../apps/core/static/core/js/erp_charts.js) pasando datos por `<script type="application/json">` (`json_script`).
   - Envolver cada `<canvas>` en un contenedor `relative w-full min-w-0 h-56 sm:h-64` con estado vacío claro cuando no haya datos.
   - Respetar la restricción de proyecto: **no modificar la lógica de reportes** sin autorización.

---

## 2. Ejemplo real de interfaz administrativa (estandarizado)

Basado en [empresas.html](../../../../apps/sucursales/templates/sucursales/empresas.html) y [gastos/list.html](../../../../apps/gastos/templates/gastos/list.html), aplicando la paleta aprobada (`sky-700`, `slate`, `emerald`, `amber`, `red`), responsive limpio y accesibilidad:

```html
{% extends "core/base_dashboard.html" %}
{% block title %}Cuentas por pagar{% endblock %}
{% block page_title %}Cuentas por pagar{% endblock %}

{% block content %}
<div class="mx-auto max-w-7xl space-y-6">
    <!-- Encabezado de módulo -->
    <header class="flex flex-wrap items-center justify-between gap-4">
        <div>
            <h1 class="text-2xl font-bold tracking-tight text-slate-900">Cuentas por pagar</h1>
            <p class="mt-1 text-sm text-slate-500">Seguimiento de compromisos con proveedores por sucursal.</p>
        </div>
        <a href="{% url 'compras:cuenta_create' %}"
           class="inline-flex min-h-11 items-center gap-2 rounded-lg bg-sky-700 px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-sky-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-700">
            <svg class="h-4 w-4 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                <path stroke-linecap="round" stroke-linejoin="round" d="M12 5v14m-7-7h14"/>
            </svg>
            Nueva cuenta
        </a>
    </header>

    <!-- Mensajes de Django -->
    {% if messages %}
        <div class="space-y-2">
            {% for message in messages %}
                <div role="{% if message.level_tag == 'error' %}alert{% else %}status{% endif %}"
                     class="rounded-lg border px-4 py-3 text-sm font-medium
                     {% if message.level_tag == 'error' %}border-red-200 bg-red-50 text-red-800
                     {% elif message.level_tag == 'warning' %}border-amber-200 bg-amber-50 text-amber-900
                     {% elif message.level_tag == 'success' %}border-emerald-200 bg-emerald-50 text-emerald-800
                     {% else %}border-sky-200 bg-sky-50 text-sky-900{% endif %}">
                    {{ message }}
                </div>
            {% endfor %}
        </div>
    {% endif %}

    <!-- Tarjetas KPI -->
    <section class="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-label="Indicadores">
        <div class="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <p class="text-xs font-semibold uppercase tracking-wide text-slate-500">Saldo pendiente</p>
            <p class="mt-2 text-2xl font-bold tabular-nums text-slate-900">${{ total_pendiente|floatformat:2 }}</p>
        </div>
        <div class="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <p class="text-xs font-semibold uppercase tracking-wide text-slate-500">Por vencer (7 días)</p>
            <p class="mt-2 text-2xl font-bold tabular-nums text-amber-800">${{ total_por_vencer|floatformat:2 }}</p>
        </div>
        <div class="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <p class="text-xs font-semibold uppercase tracking-wide text-slate-500">Pagado este mes</p>
            <p class="mt-2 text-2xl font-bold tabular-nums text-emerald-700">${{ total_pagado|floatformat:2 }}</p>
        </div>
    </section>

    <!-- Filtros responsive -->
    <section class="rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
        <form method="get" class="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div>
                <label for="filtro-sucursal" class="mb-1.5 block text-sm font-medium text-slate-700">Sucursal</label>
                <select id="filtro-sucursal" name="sucursal"
                        class="w-full min-h-11 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-sky-700 focus:outline-none focus:ring-2 focus:ring-sky-700/20">
                    <option value="">Todas las sucursales</option>
                    {% for sucursal in sucursales %}
                        <option value="{{ sucursal.pk }}" {% if sucursal.pk == sucursal_seleccionada %}selected{% endif %}>
                            {{ sucursal.nombre }}
                        </option>
                    {% endfor %}
                </select>
            </div>
            <div>
                <label for="filtro-estado" class="mb-1.5 block text-sm font-medium text-slate-700">Estado</label>
                <select id="filtro-estado" name="estado"
                        class="w-full min-h-11 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-sky-700 focus:outline-none focus:ring-2 focus:ring-sky-700/20">
                    <option value="">Todos</option>
                    <option value="pendiente" {% if estado == 'pendiente' %}selected{% endif %}>Pendiente</option>
                    <option value="pagada" {% if estado == 'pagada' %}selected{% endif %}>Pagada</option>
                </select>
            </div>
            <div class="flex items-end gap-2 sm:col-span-2">
                <button type="submit"
                        class="inline-flex min-h-11 items-center justify-center rounded-lg bg-sky-700 px-4 py-2 text-sm font-semibold text-white transition hover:bg-sky-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-700">
                    Filtrar
                </button>
                <a href="{% url 'compras:cuenta_list' %}"
                   class="inline-flex min-h-11 items-center justify-center rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-50">
                    Limpiar
                </a>
            </div>
        </form>
    </section>

    <!-- Tabla con scroll horizontal seguro -->
    <div class="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
        <table class="min-w-full divide-y divide-slate-200 text-sm">
            <thead class="bg-slate-50 text-slate-600">
                <tr>
                    <th scope="col" class="px-4 py-3 text-left text-xs font-semibold uppercase tracking-wide">Proveedor</th>
                    <th scope="col" class="px-4 py-3 text-left text-xs font-semibold uppercase tracking-wide">Vencimiento</th>
                    <th scope="col" class="px-4 py-3 text-right text-xs font-semibold uppercase tracking-wide">Saldo</th>
                    <th scope="col" class="px-4 py-3 text-left text-xs font-semibold uppercase tracking-wide">Estado</th>
                    <th scope="col" class="px-4 py-3 text-right text-xs font-semibold uppercase tracking-wide">Acciones</th>
                </tr>
            </thead>
            <tbody class="divide-y divide-slate-200 bg-white">
                {% for cuenta in cuentas %}
                    <tr class="hover:bg-slate-50">
                        <td class="px-4 py-3 font-medium text-slate-900">{{ cuenta.proveedor }}</td>
                        <td class="whitespace-nowrap px-4 py-3 tabular-nums text-slate-600">{{ cuenta.fecha_vencimiento|date:"d/m/Y" }}</td>
                        <td class="whitespace-nowrap px-4 py-3 text-right font-semibold tabular-nums text-slate-900">${{ cuenta.saldo_pendiente|floatformat:2 }}</td>
                        <td class="px-4 py-3">
                            {% if cuenta.saldo_pendiente <= 0 %}
                                <span class="inline-flex rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">Pagada</span>
                            {% else %}
                                <span class="inline-flex rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-900">Pendiente</span>
                            {% endif %}
                        </td>
                        <td class="whitespace-nowrap px-4 py-3 text-right">
                            <a href="{% url 'compras:cuenta_detail' cuenta.pk %}"
                               class="font-semibold text-sky-700 hover:text-sky-800 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700">
                                Ver detalle
                            </a>
                        </td>
                    </tr>
                {% empty %}
                    <tr>
                        <td colspan="5" class="px-4 py-10 text-center text-sm text-slate-500">
                            No hay cuentas registradas con los filtros seleccionados.
                        </td>
                    </tr>
                {% endfor %}
            </tbody>
        </table>
    </div>
</div>
{% endblock %}
```
