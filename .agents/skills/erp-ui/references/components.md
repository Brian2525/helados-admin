# Componentes y Patrones UX — `erp-ui`

Recetas mínimas de Tailwind v3 + Django Templates alineadas con `sky-700`, `slate`, `emerald`, `amber` y `red`.
Referencia real del repositorio: [header.html](../../../../apps/core/templates/core/components/header.html), [empresas.html](../../../../apps/sucursales/templates/sucursales/empresas.html), [disponibilidad_variantes.html](../../../../apps/ventas/templates/ventas/disponibilidad_variantes.html) y [preparacion_list.html](../../../../apps/inventario/templates/inventario/preparacion_list.html).

---

## 1. Botones

Declarar siempre `type="button"` o `type="submit"`. En POS táctil añadir `min-h-12 rounded-xl touch-manipulation`.

```html
<!-- Primario -->
<button type="submit"
        class="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-sky-700 px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-sky-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-700 disabled:cursor-not-allowed disabled:opacity-50">
    Guardar
</button>

<!-- Secundario -->
<a href="..."
   class="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 transition hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-700">
    Cancelar
</a>

<!-- Éxito / Confirmación operativa (ej. cobrar, autorizar) -->
<button type="submit"
        class="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl bg-emerald-600 px-5 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-emerald-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-600 disabled:cursor-not-allowed disabled:opacity-50">
    Confirmar
</button>

<!-- Destructivo (anular, eliminar) -->
<button type="submit"
        class="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-red-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-600 disabled:cursor-not-allowed disabled:opacity-50">
    Eliminar
</button>
```

---

## 2. Formularios Django, inputs y validaciones

- Clase base para `TextInput`, `NumberInput`, `DateInput`, `EmailInput`, `PasswordInput`, `Select` y `Textarea` (en `forms.py` o HTML manual):
  ```text
  w-full min-h-11 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-sky-700 focus:outline-none focus:ring-2 focus:ring-sky-700/20 disabled:bg-slate-100 disabled:text-slate-500
  ```
- Checkbox: `h-4 w-4 rounded border border-slate-300 accent-sky-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700`.
- Estructura estándar por campo (referencia real: [gastos/form.html](../../../../apps/gastos/templates/gastos/form.html)):

```html
{% if form.non_field_errors %}
    <div role="alert" class="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
        {{ form.non_field_errors }}
    </div>
{% endif %}

<div>
    <label for="{{ field.id_for_label }}" class="mb-1.5 block text-sm font-medium text-slate-700">
        {{ field.label }}{% if field.field.required %} <span class="text-red-600" aria-hidden="true">*</span>{% endif %}
    </label>
    {{ field }}
    {% if field.help_text %}
        <p class="mt-1 text-xs text-slate-500">{{ field.help_text }}</p>
    {% endif %}
    {% if field.errors %}
        <div role="alert" class="mt-1 text-sm text-red-700">{{ field.errors }}</div>
    {% endif %}
</div>
```

- **Prevención de doble envío:** deshabilitar el botón `submit` al enviar (o en `fetch`) y mostrar texto de carga (`Guardando...`) en operaciones críticas (ventas, pagos, cierres, movimientos de inventario).

---

## 3. Tarjetas y tablas

### Tarjeta estándar
```html
<section class="rounded-xl border border-slate-200 bg-white shadow-sm">
    <header class="border-b border-slate-200 px-5 py-4">
        <h2 class="text-base font-semibold text-slate-900">Título de sección</h2>
        <p class="mt-0.5 text-sm text-slate-500">Descripción breve opcional.</p>
    </header>
    <div class="p-5">
        <!-- Contenido -->
    </div>
</section>
```

### Tabla responsive (referencia real: [empresas.html](../../../../apps/sucursales/templates/sucursales/empresas.html))
- Envolver **siempre** en `overflow-x-auto`.
- Usar `<th scope="col">` y alinear montos/cantidades con `text-right tabular-nums`.
- Verificar que `colspan` del bloque `{% empty %}` coincida con el número exacto de columnas.

```html
<div class="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
    <table class="min-w-full divide-y divide-slate-200 text-sm">
        <thead class="bg-slate-50 text-slate-600">
            <tr>
                <th scope="col" class="px-4 py-3 text-left text-xs font-semibold uppercase tracking-wide">Concepto</th>
                <th scope="col" class="px-4 py-3 text-right text-xs font-semibold uppercase tracking-wide">Monto</th>
                <th scope="col" class="px-4 py-3 text-left text-xs font-semibold uppercase tracking-wide">Estado</th>
                <th scope="col" class="px-4 py-3 text-right text-xs font-semibold uppercase tracking-wide">Acciones</th>
            </tr>
        </thead>
        <tbody class="divide-y divide-slate-200 bg-white">
            {% for item in items %}
                <tr class="hover:bg-slate-50">
                    <td class="px-4 py-3 font-medium text-slate-900">{{ item.nombre }}</td>
                    <td class="px-4 py-3 text-right font-semibold tabular-nums text-slate-900">${{ item.monto|floatformat:2 }}</td>
                    <td class="px-4 py-3"><!-- badge --></td>
                    <td class="px-4 py-3 text-right"><!-- acciones --></td>
                </tr>
            {% empty %}
                <tr>
                    <td colspan="4" class="px-4 py-10 text-center text-sm text-slate-500">
                        No hay registros con los filtros actuales.
                    </td>
                </tr>
            {% endfor %}
        </tbody>
    </table>
</div>
```

---

## 4. Badges e indicadores de estado

```html
<span class="inline-flex items-center rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">Confirmada</span>
<span class="inline-flex items-center rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-900">Pendiente</span>
<span class="inline-flex items-center rounded-full border border-red-200 bg-red-50 px-2.5 py-0.5 text-xs font-semibold text-red-800">Anulada</span>
<span class="inline-flex items-center rounded-full border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">Inactivo</span>
```

---

## 5. Modales accesibles

Referencia real: [preparacion_list.html](../../../../apps/inventario/templates/inventario/preparacion_list.html#L398-L445) y [nueva_venta.html](../../../../apps/ventas/templates/ventas/pos/nueva_venta.html#L166-L220).

Requisitos mínimos obligatorios:
- `role="dialog"`, `aria-modal="true"` y `aria-labelledby="..."` (o `<dialog>` nativo).
- Botón cerrar explícito con `type="button"` y `aria-label="Cerrar"`.
- Cerrar con tecla `Escape` y clic en backdrop, **restaurando el foco** al botón que abrió el modal.
- Limitar altura con `max-h-[85vh] overflow-y-auto` para no recortar en iPad horizontal ni móvil.
- Acciones destructivas (anular venta, descartar carrito, eliminar registro) requieren confirmación explícita y botón rojo diferenciado de cancelar.

---

## 6. Mensajes de Django y estados UX

### Mensajes de Django (mapear `message.level_tag`)
Referencia real: [disponibilidad_variantes.html](../../../../apps/ventas/templates/ventas/disponibilidad_variantes.html#L19-L27).

```html
{% if messages %}
    <div class="space-y-2">
        {% for message in messages %}
            <div role="{% if message.level_tag == 'error' %}alert{% else %}status{% endif %}"
                 aria-live="{% if message.level_tag == 'error' %}assertive{% else %}polite{% endif %}"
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
```

### Estados UX obligatorios
- **Estado vacío:** indicar qué falta y, si el usuario tiene permiso, ofrecer una acción clara (ej. botón *"Registrar..."* o *"Limpiar filtros"*).
- **Estado de carga:** deshabilitar controles afectados, cambiar etiqueta del botón (`Procesando...`) y anunciar cambios con `role="status" aria-live="polite"`.
- **Estado de error:** mensaje concreto y accionable (`role="alert"`), conservando lo capturado por el usuario y ofreciendo reintento cuando dependa de red.
- **Iconos SVG inline:** copiar `<svg viewBox="0 0 24 24" class="h-5 w-5 shrink-0" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">` (Heroicons/Lucide). No usar `data-lucide` ni emojis estructurales.
