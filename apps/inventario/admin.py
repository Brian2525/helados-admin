from django.contrib import admin
from datetime import date
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from .models import Producto, VarianteProducto, InventarioDiario, Receta, RecetaDetalle, MovimientoInventario, InventarioInicialDetalle, CategoriaProducto, GrupoModificador, Modificador, VarianteModificador, CostoReferenciaHistorico
from .services_costos import costos_recetas_estimados


@admin.register(CategoriaProducto)
class CategoriaProductoAdmin(admin.ModelAdmin):
    list_display = (
        "nombre",
        "activa",
    )

    search_fields = ("nombre",)
    list_filter = ("activa",)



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



class RecetaAdmin(admin.ModelAdmin):
    list_filter = ("activa",)
    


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
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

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

