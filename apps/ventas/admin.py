from django.contrib import admin
from .models import (
    ResumenSemanal,
    VarianteSucursalDeshabilitada,
    Venta,
    VentaDetalle,
    VentaDiaria,
)



# Register your models here.


class VentaDetalleModificadorAdmin(admin.ModelAdmin):

    list_display = (
        "venta_detalle",
        "nombre",
        "insumo",
        "cantidad_consumida",
        "precio_extra",
        "created_at",
    )

    list_filter = (
        "created_at",
        "modificador__grupo",
    )

    search_fields = (
        "nombre",
        "venta_detalle__producto_nombre",
        "venta_detalle__variante_nombre",
    )

    readonly_fields = (
        "venta_detalle",
        "modificador",
        "nombre",
        "insumo",
        "cantidad_consumida",
        "precio_extra",
        "created_at",
    )

    list_select_related = (
        "venta_detalle",
        "modificador",
        "insumo",
        "insumo__producto",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False



class VentaAdmin(admin.ModelAdmin):
    list_display = ("sucursal" ,"fecha_hora", "total", "usuario", "estado")
    list_filter = ("sucursal", "usuario", "fecha_hora", "estado")
    search_fields = ("sucursal__nombre", "usuario__username")


class VentaDiariaAdmin(admin.ModelAdmin): 
    list_display=("sucursal","fecha",)


class VentaDetalleAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "sucursal",
        "venta",
        "variante",
        "cantidad",
        "precio_unitario",
        "subtotal",
    )

    list_filter = (
        ("venta__sucursal", admin.RelatedOnlyFieldListFilter),
        ("variante", admin.RelatedOnlyFieldListFilter),
        "venta__fecha_hora",
    )

    search_fields = (
        "venta__sucursal__nombre",
        "producto_nombre",
        "variante_nombre",
        "variante__producto__nombre",
    )

    list_select_related = (
        "venta",
        "venta__sucursal",
        "variante",
    )

    list_per_page = 50

    @admin.display(
        description="Sucursal",
        ordering="venta__sucursal__nombre"
    )
    def sucursal(self, obj):
        return obj.venta.sucursal

class ResumenSemanalAdmin(admin.ModelAdmin):
    list_display = ("sucursal", "fecha_inicio", "fecha_fin", "total_ventas", "total_gastos",)
    list_filter = ("sucursal", "fecha_inicio", "fecha_fin")
    search_fields = ("sucursal__nombre",)



class VarianteSucursalDeshabilitadaAdmin(admin.ModelAdmin):
    list_display = ("sucursal", "variante", "created_at")
    list_filter = ("sucursal",)
    search_fields = (
        "sucursal__nombre",
        "variante__nombre",
        "variante__producto__nombre",
    )
    list_select_related = ("sucursal", "variante", "variante__producto")


admin.site.register(VentaDetalle, VentaDetalleAdmin)
admin.site.register(ResumenSemanal, ResumenSemanalAdmin)
admin.site.register(Venta, VentaAdmin)
admin.site.register(VentaDiaria,VentaDiariaAdmin)
admin.site.register(VarianteSucursalDeshabilitada, VarianteSucursalDeshabilitadaAdmin)
