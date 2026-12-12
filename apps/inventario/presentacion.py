from django.utils.formats import number_format

from .models import VarianteProducto


def etiqueta_unidad_inventario(unidad):
    return "pzas" if unidad == VarianteProducto.UnidadMedida.UNIDAD else unidad


def formatear_existencia(cantidad, unidad):
    if cantidad is None:
        return "Sin inventario inicial"
    numero = number_format(cantidad.normalize(), force_grouping=True)
    return f"{numero} {etiqueta_unidad_inventario(unidad)}"
