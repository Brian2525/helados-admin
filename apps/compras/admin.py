from django.contrib import admin
from .models import Proveedor, CuentaPorPagar, ConfiguracionCompraInsumo
from apps.gastos.categorias import CategoriaPorSucursalAdminMixin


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

# Register your models here.
