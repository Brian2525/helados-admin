from django.contrib import admin
from .models import GuiaCapacitacion


@admin.register(GuiaCapacitacion)
class GuiaCapacitacionAdmin(admin.ModelAdmin):
    list_display = ("tema", "archivo")
