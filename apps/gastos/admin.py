from django.contrib import admin
from .models import Gasto, CategoriaGasto, CajaChica, MovimientoCajaChica
from .categorias import CategoriaPorSucursalAdminMixin



class GastoAdmin(CategoriaPorSucursalAdminMixin, admin.ModelAdmin):
    list_display = ['descripcion', 'categoria', 'monto', 'fecha', 'sucursal']
    list_filter = [('sucursal', admin.RelatedOnlyFieldListFilter), ('categoria', admin.RelatedOnlyFieldListFilter)]

class CategoriaGastoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "activa")
    exclude = ("empresa",)

    def get_queryset(self, request):
        return super().get_queryset(request).filter(empresa__isnull=True)

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser and (obj is None or obj.codigo_sistema is None)

    def get_readonly_fields(self, request, obj=None):
        return ("nombre", "activa") if obj and obj.codigo_sistema else ()

    def get_actions(self, request):
        acciones = super().get_actions(request)
        acciones.pop("delete_selected", None)
        return acciones



admin.site.register(CategoriaGasto, CategoriaGastoAdmin)
admin.site.register(Gasto, GastoAdmin)
admin.site.register(CajaChica)
admin.site.register(MovimientoCajaChica)









# Register your models here.
