from django.contrib import admin
from .models import Sucursal, Empresa

# Register your models here.

class SucursalAdmin(admin.ModelAdmin):
    list_display = ("nombre", "empresa", "propietario")
    search_fields = ("nombre", "empresa__nombre", "propietario__username")
    list_filter = ("empresa", "propietario")

class EmpresaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "propietario")
    search_fields = ("nombre", "propietario__username")
    list_filter = ("propietario",)


admin.site.register(Empresa, EmpresaAdmin)
admin.site.register(Sucursal, SucursalAdmin)



admin.site.site_header = "Administración de Sucursales"
