from django.contrib import admin

# Register your models here.
# 
from .models import Promocion, PromocionDetalle
from apps.sucursales.acceso import empresa_activa


class PromocionAdmin(admin.ModelAdmin):

    list_display = (
        "nombre",
        "tipo",
        "activa",
        "fecha_inicio",
        "fecha_fin",
    )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        empresa = empresa_activa(request)
        return qs.filter(detalles__producto__empresa=empresa).distinct() if empresa else qs.none()


class PromocionDetalleAdmin(admin.ModelAdmin):

    list_display = (
        "promocion",
        "producto",
        "cantidad",
        "cualquier_variante",
    )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        empresa = empresa_activa(request)
        return qs.filter(producto__empresa=empresa).distinct() if empresa else qs.none()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not request.user.is_superuser:
            empresa = empresa_activa(request)
            if db_field.name == "producto":
                from apps.inventario.models import Producto
                kwargs["queryset"] = Producto.objects.filter(empresa=empresa) if empresa else Producto.objects.none()
            elif db_field.name == "promocion":
                kwargs["queryset"] = Promocion.objects.filter(detalles__producto__empresa=empresa).distinct() if empresa else Promocion.objects.none()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if not request.user.is_superuser:
            empresa = empresa_activa(request)
            if db_field.name == "variantes_elegibles":
                from apps.inventario.models import VarianteProducto
                kwargs["queryset"] = VarianteProducto.objects.filter(producto__empresa=empresa) if empresa else VarianteProducto.objects.none()
            elif db_field.name == "sucursales":
                from apps.sucursales.models import Sucursal
                kwargs["queryset"] = Sucursal.objects.filter(empresa=empresa) if empresa else Sucursal.objects.none()
        return super().formfield_for_manytomany(db_field, request, **kwargs)




admin.site.register(Promocion, PromocionAdmin)
admin.site.register(PromocionDetalle, PromocionDetalleAdmin)
