from django.contrib import admin
from .models import Sucursal, Empresa

# Register your models here.

class SucursalAdmin(admin.ModelAdmin):
    list_display = ("nombre", "tipo", "empresa", "propietario", "activa")
    search_fields = ("nombre", "empresa__nombre", "propietario__username")
    list_filter = ("tipo", "activa", "empresa", "propietario")

class EmpresaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "propietario")
    search_fields = ("nombre", "propietario__username")
    list_filter = ("propietario",)


admin.site.register(Empresa, EmpresaAdmin)
admin.site.register(Sucursal, SucursalAdmin)



admin.site.site_header = "Administración de Sucursales"
