from django.contrib import admin
from django.db.models import Q
from datetime import date
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from .models import Producto, VarianteProducto, InventarioDiario, Receta, RecetaDetalle, MovimientoInventario, InventarioInicialDetalle, CategoriaProducto, GrupoModificador, Modificador, VarianteModificador, CostoReferenciaHistorico
from .services_costos import costos_recetas_estimados
from apps.sucursales.acceso import EMPRESA_ACTIVA, empresa_activa


def empresas_admin_permitidas(request):
    if request.user.is_superuser:
        return None
    empresa = empresa_activa(request)
    if empresa:
        return [empresa.pk]
    return []


@admin.register(CategoriaProducto)
class CategoriaProductoAdmin(admin.ModelAdmin):
    list_display = (
        "nombre",
        "activa",
    )

    search_fields = ("nombre",)
    list_filter = ("activa",)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        empresas = empresas_admin_permitidas(request)
        return qs if empresas is None else qs.filter(empresa_id__in=empresas)

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if "empresa" in form.base_fields:
            form.base_fields["empresa"].required = True
            empresas = empresas_admin_permitidas(request)
            if empresas is not None:
                form.base_fields["empresa"].queryset = form.base_fields["empresa"].queryset.filter(pk__in=empresas)
        return form



# Register your models here.
class ProductoAdmin(admin.ModelAdmin):
    list_display = (
        "nombre",
        "categoria",
        "tipo",
        "vista_previa",
        "registrar_venta_diaria",
        "activo",
    )

    list_filter = (
        "activo",
        "tipo",
        "categoria",
    )

    search_fields = (
        "nombre",
        "descripcion",
    )

    readonly_fields = ("vista_previa",)

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if "empresa" in form.base_fields:
            form.base_fields["empresa"].required = True
            empresas = empresas_admin_permitidas(request)
            if empresas is not None:
                form.base_fields["empresa"].queryset = form.base_fields["empresa"].queryset.filter(pk__in=empresas)
        if "categoria" in form.base_fields:
            empresas = empresas_admin_permitidas(request)
            if empresas is not None:
                form.base_fields["categoria"].queryset = form.base_fields["categoria"].queryset.filter(empresa_id__in=empresas)
        return form

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        empresas = empresas_admin_permitidas(request)
        return qs if empresas is None else qs.filter(empresa_id__in=empresas)

    def vista_previa(self, obj):
        if obj and obj.imagen:
            return format_html(
                '<img src="{}" '
                'style="width:70px;height:70px;'
                'object-fit:contain;border-radius:8px;">',
                obj.imagen.url,
            )
        return "Sin imagen"

    vista_previa.short_description = "Fotografía"

class VarianteModificadorInline(admin.TabularInline):

    model = VarianteModificador

    extra = 0

    fields = (
        "modificador",
        "cantidad",
        "precio_extra",
        "activo",
    )

    autocomplete_fields = ("modificador",)

    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        if obj is not None:
            from .models import Modificador
            formset.form.base_fields["modificador"].queryset = Modificador.objects.filter(
                Q(insumo__isnull=True) | Q(insumo__producto__empresa_id=obj.producto.empresa_id)
            ).filter(
                Q(variantes_configuradas__isnull=True)
                | Q(variantes_configuradas__variante__producto__empresa_id=obj.producto.empresa_id)
            ).distinct()
        return formset



class CostoReferenciaHistoricoInline(admin.TabularInline):
    model = CostoReferenciaHistorico
    extra = 0
    can_delete = False
    readonly_fields = ("vigente_desde", "costo_unitario")

    def has_add_permission(self, request, obj=None):
        return False


class VarianteProductoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "producto", "stock_minimo_preparacion", "costo_unitario_referencia", "costo_estimado_receta", "activo")
    list_filter = ("activo", "producto")
    search_fields = ("nombre","producto__nombre")
    readonly_fields = ("costo_estimado_receta", "desglose_costo_receta")

    inlines = [
        VarianteModificadorInline,
        CostoReferenciaHistoricoInline,
    ]

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        empresas = empresas_admin_permitidas(request)
        return qs if empresas is None else qs.filter(producto__empresa_id__in=empresas)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "producto":
            empresas = empresas_admin_permitidas(request)
            if empresas is not None:
                kwargs["queryset"] = Producto.objects.filter(empresa_id__in=empresas)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    @admin.display(description="Costo estimado por receta")
    def costo_estimado_receta(self, obj):
        if not obj.pk:
            return "—"
        dato = costos_recetas_estimados([obj], timezone.localdate()).get(obj.pk)
        if dato is None:
            return "Sin receta activa"
        sufijo = " (parcial)" if dato["parcial"] else ""
        return f"${dato['costo_unitario_estimado']}{sufijo}"

    @admin.display(description="Desglose del costo estimado")
    def desglose_costo_receta(self, obj):
        if not obj.pk:
            return "—"
        dato = costos_recetas_estimados([obj], timezone.localdate()).get(obj.pk)
        if dato is None:
            return "Sin receta activa"
        filas = (
            (
                detalle["insumo"], detalle["cantidad"], detalle["unidad"],
                f"${detalle['costo_unitario']}" if detalle["costo_unitario"] else "sin costo",
                f"${detalle['importe']}" if detalle["importe"] else "pendiente",
            ) for detalle in dato["detalle"]
        )
        return format_html(
            "<ul>{}</ul>",
            format_html_join("", "<li>{}: {} {} × {} = {}</li>", filas),
        )

    def save_model(self, request, obj, form, change):
        anterior = None
        if change:
            anterior = VarianteProducto.objects.get(pk=obj.pk).costo_unitario_referencia
        super().save_model(request, obj, form, change)
        actual = obj.costo_unitario_referencia
        if not change and actual is None:
            return
        if change and anterior == actual:
            return
        historial = obj.historial_costos_referencia
        if change and not historial.exists() and anterior is not None:
            historial.create(vigente_desde=date(2000, 1, 1), costo_unitario=anterior)
        inicio_mes = timezone.localdate().replace(day=1)
        historial.update_or_create(
            vigente_desde=inicio_mes, defaults={"costo_unitario": actual},
        )

class InventarioDiarioAdmin(admin.ModelAdmin):
    list_display = ("sucursal", "variante", "fecha", "cantidad")
    list_filter = ("sucursal", "variante", "fecha")
    search_fields = ("sucursal__nombre", "variante__nombre")

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        empresas = empresas_admin_permitidas(request)
        return qs if empresas is None else qs.filter(sucursal__empresa_id__in=empresas, variante__producto__empresa_id__in=empresas)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        empresas = empresas_admin_permitidas(request)
        if empresas is not None:
            if db_field.name == "sucursal":
                kwargs["queryset"] = kwargs["queryset"].filter(empresa_id__in=empresas)
            elif db_field.name == "variante":
                kwargs["queryset"] = VarianteProducto.objects.filter(producto__empresa_id__in=empresas)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)



class RecetaAdmin(admin.ModelAdmin):
    list_filter = ("activa",)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        empresas = empresas_admin_permitidas(request)
        return qs if empresas is None else qs.filter(variante_vendida__producto__empresa_id__in=empresas)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "variante_vendida":
            empresas = empresas_admin_permitidas(request)
            if empresas is not None:
                kwargs["queryset"] = VarianteProducto.objects.filter(producto__empresa_id__in=empresas)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
    


class MovimientoInventarioAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "fecha_hora",
        "sucursal",
        "variante",
        "tipo",
        "cantidad",
        "usuario",
    )

    list_filter = (
        "sucursal",
        "tipo",
        "fecha_hora",
    )

    search_fields = (
        "variante__nombre",
        "variante__producto__nombre",
        "observaciones",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    ordering = ("-fecha_hora", "-id")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "variante":
            kwargs["queryset"] = VarianteProducto.objects.filter(
                activo=True,
                producto__activo=True,
                producto__controlar_inventario=True,
            ).select_related("producto")
            empresas = empresas_admin_permitidas(request)
            if empresas is not None:
                kwargs["queryset"] = kwargs["queryset"].filter(producto__empresa_id__in=empresas)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        empresas = empresas_admin_permitidas(request)
        return qs if empresas is None else qs.filter(sucursal__empresa_id__in=empresas, variante__producto__empresa_id__in=empresas)

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_exclude(self, request, obj=None):
        campos = tuple(super().get_exclude(request, obj) or ())
        if obj is None:
            return campos + ("venta", "venta_detalle")
        return campos
    


class InventarioInicialDetalleAdmin(admin.ModelAdmin):
    list_display = ("inventario", "variante", "cantidad")
    search_fields = ("sucursal__nombre", "variante__nombre")
    list_filter = ( "inventario__sucursal", )
    list_select_related = (
        "inventario__sucursal",
        "variante",
    )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        empresas = empresas_admin_permitidas(request)
        return qs if empresas is None else qs.filter(inventario__sucursal__empresa_id__in=empresas, variante__producto__empresa_id__in=empresas)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        empresas = empresas_admin_permitidas(request)
        if empresas is not None:
            if db_field.name == "variante":
                kwargs["queryset"] = VarianteProducto.objects.filter(producto__empresa_id__in=empresas)
            elif db_field.name == "inventario":
                kwargs["queryset"] = kwargs["queryset"].filter(sucursal__empresa_id__in=empresas)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)



class ModificadorInline(admin.TabularInline):

    model = Modificador

    extra = 0

    fields = (
        "nombre",
        "insumo",
        "activo",
    )

    autocomplete_fields = ("insumo",)


class GrupoModificadorAdmin(admin.ModelAdmin):

    list_display = (
        "nombre",
        "activo",
    )

    list_filter = ("activo",)

    search_fields = ("nombre",)

    inlines = [ModificadorInline]

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        empresas = empresas_admin_permitidas(request)
        return qs if empresas is None else qs.filter(
            modificadores__variantes_configuradas__variante__producto__empresa_id__in=empresas
        ).distinct()



class ModificadorAdmin(admin.ModelAdmin):

    list_display = (
        "nombre",
        "grupo",
        "insumo",
        "activo",
    )

    list_filter = (
        "grupo",
        "activo",
    )

    search_fields = (
        "nombre",
        "grupo__nombre",
        "insumo__nombre",
        "insumo__producto__nombre",
    )

    autocomplete_fields = (
        "grupo",
        "insumo",
    )

    list_select_related = (
        "grupo",
        "insumo",
        "insumo__producto",
    )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        empresas = empresas_admin_permitidas(request)
        return qs if empresas is None else qs.filter(
            Q(insumo__producto__empresa_id__in=empresas)
            | Q(variantes_configuradas__variante__producto__empresa_id__in=empresas)
        ).distinct()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        empresas = empresas_admin_permitidas(request)
        if empresas is not None and db_field.name == "insumo":
            kwargs["queryset"] = VarianteProducto.objects.filter(producto__empresa_id__in=empresas)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class VarianteModificadorAdmin(admin.ModelAdmin):

    list_display = (
        "variante",
        "modificador",
        "cantidad",
        "precio_extra",
        "activo",
    )

    list_filter = (
        "activo",
        "modificador__grupo",
        "variante__producto",
    )

    search_fields = (
        "variante__nombre",
        "variante__producto__nombre",
        "modificador__nombre",
    )

    autocomplete_fields = (
        "variante",
        "modificador",
    )

    list_select_related = (
        "variante",
        "variante__producto",
        "modificador",
        "modificador__grupo",
    )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        empresas = empresas_admin_permitidas(request)
        return qs if empresas is None else qs.filter(variante__producto__empresa_id__in=empresas)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        empresas = empresas_admin_permitidas(request)
        if empresas is not None:
            if db_field.name == "variante":
                kwargs["queryset"] = VarianteProducto.objects.filter(producto__empresa_id__in=empresas)
            elif db_field.name == "modificador":
                kwargs["queryset"] = Modificador.objects.filter(
                    variantes_configuradas__variante__producto__empresa_id__in=empresas
                ).distinct()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class RecetaDetalleAdmin(admin.ModelAdmin):

    list_display = (
        "receta",
        "insumo",
        "cantidad",
    )

    list_filter = (
        "receta__activa",
        "insumo__producto",
    )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        empresas = empresas_admin_permitidas(request)
        return qs if empresas is None else qs.filter(receta__variante_vendida__producto__empresa_id__in=empresas, insumo__producto__empresa_id__in=empresas)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        empresas = empresas_admin_permitidas(request)
        if empresas is not None:
            if db_field.name == "insumo":
                kwargs["queryset"] = VarianteProducto.objects.filter(producto__empresa_id__in=empresas)
            elif db_field.name == "receta":
                kwargs["queryset"] = Receta.objects.filter(variante_vendida__producto__empresa_id__in=empresas)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)



admin.site.register(Producto, ProductoAdmin)
admin.site.register(Receta, RecetaAdmin)
admin.site.register(RecetaDetalle, RecetaDetalleAdmin)
admin.site.register(MovimientoInventario, MovimientoInventarioAdmin)
admin.site.register(InventarioInicialDetalle, InventarioInicialDetalleAdmin)
admin.site.register(GrupoModificador, GrupoModificadorAdmin)
admin.site.register(Modificador, ModificadorAdmin)
admin.site.register(VarianteModificador, VarianteModificadorAdmin)



admin.site.register(VarianteProducto, VarianteProductoAdmin)
admin.site.register(InventarioDiario, InventarioDiarioAdmin)

