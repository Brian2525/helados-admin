from django.contrib import admin
from .models import PagoServicio, ServicioRecurrente
from apps.gastos.categorias import CategoriaPorSucursalAdminMixin
from apps.sucursales.acceso import sucursales_en_contexto
# Register your models here.


@admin.register(PagoServicio)
class PagoServicioAdmin(admin.ModelAdmin):
    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if request.user.is_superuser:
            return queryset
        return queryset.filter(servicio__sucursal__in=sucursales_en_contexto(request))

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "servicio" and not request.user.is_superuser:
            kwargs["queryset"] = ServicioRecurrente.objects.filter(sucursal__in=sucursales_en_contexto(request))
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(ServicioRecurrente)
class ServicioRecurrenteAdmin(CategoriaPorSucursalAdminMixin, admin.ModelAdmin):
    pass
