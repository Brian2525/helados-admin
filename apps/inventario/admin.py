from django.contrib import admin
from django.utils.html import format_html
from .models import Producto, VarianteProducto, InventarioDiario, Receta, RecetaDetalle, MovimientoInventario, InventarioInicialDetalle, CategoriaProducto, GrupoModificador, Modificador, VarianteModificador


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



class VarianteProductoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "producto", "stock_minimo_preparacion", "activo")
    list_filter = ("activo", "producto")
    search_fields = ("nombre","producto__nombre")

    inlines = [
        VarianteModificadorInline,
    ]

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

