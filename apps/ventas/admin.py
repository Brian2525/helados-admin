from django.contrib import admin
from django.db.models import Q
from apps.sucursales.acceso import empresa_activa
from .models import (
    ResumenSemanal,
    VarianteSucursalDeshabilitada,
    Venta,
    VentaDetalle,
    VentaDiaria,
)



# Register your models here.


def empresas_admin_permitidas(request):
    if request.user.is_superuser:
        return None
    empresa = empresa_activa(request)
    return [empresa.pk] if empresa else []


class AdminEmpresaQuerysetMixin:
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        empresas = empresas_admin_permitidas(request)
        return qs if empresas is None else qs.filter(sucursal__empresa_id__in=empresas)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        empresas = empresas_admin_permitidas(request)
        if empresas is not None and db_field.name == "sucursal":
            from apps.sucursales.models import Sucursal
            kwargs["queryset"] = Sucursal.objects.filter(empresa_id__in=empresas)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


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

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        empresas = empresas_admin_permitidas(request)
        if empresas is None:
            return qs
        return qs.filter(venta_detalle__venta__sucursal__empresa_id__in=empresas).filter(
            Q(insumo__isnull=True) | Q(insumo__producto__empresa_id__in=empresas)
        )

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False



class VentaAdmin(AdminEmpresaQuerysetMixin, admin.ModelAdmin):
    list_display = ("sucursal" ,"fecha_hora", "total", "usuario", "estado")
    list_filter = ("sucursal", "usuario", "fecha_hora", "estado")
    search_fields = ("sucursal__nombre", "usuario__username")


class VentaDiariaAdmin(AdminEmpresaQuerysetMixin, admin.ModelAdmin):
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

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        empresas = empresas_admin_permitidas(request)
        return qs if empresas is None else qs.filter(
            venta__sucursal__empresa_id__in=empresas,
            variante__producto__empresa_id__in=empresas,
        )

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        empresas = empresas_admin_permitidas(request)
        if empresas is not None:
            if db_field.name == "venta":
                kwargs["queryset"] = Venta.objects.filter(sucursal__empresa_id__in=empresas)
            elif db_field.name == "variante":
                from apps.inventario.models import VarianteProducto
                kwargs["queryset"] = VarianteProducto.objects.filter(producto__empresa_id__in=empresas)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

class ResumenSemanalAdmin(AdminEmpresaQuerysetMixin, admin.ModelAdmin):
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

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        empresas = empresas_admin_permitidas(request)
        return qs if empresas is None else qs.filter(
            sucursal__empresa_id__in=empresas,
            variante__producto__empresa_id__in=empresas,
        )

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        empresas = empresas_admin_permitidas(request)
        if empresas is not None:
            if db_field.name == "sucursal":
                from apps.sucursales.models import Sucursal
                kwargs["queryset"] = Sucursal.objects.filter(empresa_id__in=empresas)
            elif db_field.name == "variante":
                from apps.inventario.models import VarianteProducto
                kwargs["queryset"] = VarianteProducto.objects.filter(producto__empresa_id__in=empresas)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


admin.site.register(VentaDetalle, VentaDetalleAdmin)
admin.site.register(ResumenSemanal, ResumenSemanalAdmin)
admin.site.register(Venta, VentaAdmin)
admin.site.register(VentaDiaria,VentaDiariaAdmin)
admin.site.register(VarianteSucursalDeshabilitada, VarianteSucursalDeshabilitadaAdmin)
