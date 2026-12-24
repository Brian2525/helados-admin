from django.contrib import admin
from .models import Proveedor, CuentaPorPagar, ConfiguracionCompraInsumo
from apps.gastos.categorias import CategoriaPorSucursalAdminMixin
from apps.sucursales.acceso import empresa_activa


class ProveedorAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'telefono', 'correo', 'activo']
    search_fields = ['nombre', 'telefono', 'correo']


class CuentaPorPagarAdmin(CategoriaPorSucursalAdminMixin, admin.ModelAdmin):
    list_display = ['proveedor', 'monto_total', 'fecha_vencimiento']
    list_filter = [ 'fecha_vencimiento']
    search_fields = ['proveedor__nombre', 'monto_total']



admin.site.register(Proveedor, ProveedorAdmin)
admin.site.register(CuentaPorPagar, CuentaPorPagarAdmin)


@admin.register(ConfiguracionCompraInsumo)
class ConfiguracionCompraInsumoAdmin(admin.ModelAdmin):
    list_display = ["empresa", "variante", "proveedor", "plazo_entrega_dias", "nombre_presentacion", "presentacion_compra", "dias_cobertura_compra"]
    list_select_related = ["empresa", "variante", "proveedor"]
    list_filter = ["empresa", "proveedor"]
    search_fields = ["variante__producto__nombre", "variante__nombre", "proveedor__nombre"]

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        empresa = empresa_activa(request)
        return qs.filter(empresa=empresa) if empresa else qs.none()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not request.user.is_superuser:
            empresa = empresa_activa(request)
            if db_field.name == "empresa":
                kwargs["queryset"] = kwargs["queryset"].filter(pk=empresa.pk) if empresa else kwargs["queryset"].none()
            elif db_field.name == "variante":
                from apps.inventario.models import VarianteProducto
                kwargs["queryset"] = VarianteProducto.objects.filter(producto__empresa=empresa) if empresa else VarianteProducto.objects.none()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

# Register your models here.
