from django import forms
from django.db.models import Q
from apps.sucursales.acceso import sucursales_en_contexto

from .models import CategoriaGasto


def categorias_para_sucursales(sucursales):
    return CategoriaGasto.objects.filter(
        Q(empresa__isnull=True) | Q(empresa_id__in=sucursales.order_by().values("empresa_id"))
    )


def categorias_de_movimientos(movimientos, sucursales):
    return CategoriaGasto.objects.filter(
        Q(pk__in=categorias_para_sucursales(sucursales).order_by().values("pk"))
        | Q(pk__in=movimientos.order_by().values("categoria_id"))
    ).select_related("empresa")


class SelectorEmpresa(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        instancia = getattr(value, "instance", None)
        if instancia is not None:
            opcion["attrs"]["data-empresa"] = instancia.empresa_id or ""
        if instancia is not None and getattr(self, "categoria_historica", None) == instancia.pk:
            opcion["attrs"]["data-sucursal-historica"] = self.sucursal_historica
        return opcion

    class Media:
        js = ("gastos/js/categorias_por_sucursal.js",)


class CategoriasPorSucursalFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not {"sucursal", "categoria"}.issubset(self.fields):
            return
        for nombre in ("sucursal", "categoria"):
            campo = self.fields[nombre]
            campo.widget = SelectorEmpresa(attrs={**campo.widget.attrs, f"data-{nombre}-de-gasto": ""})
            campo.widget.choices = campo.choices
        self.fields["categoria"].label_from_instance = lambda categoria: categoria.etiqueta
        self.limitar_categorias(self.fields["sucursal"].queryset)

    def limitar_categorias(self, sucursales):
        campo = self.fields["categoria"]
        disponibles = categorias_para_sucursales(sucursales).filter(activa=True)
        instancia = self.instance
        if instancia.pk and instancia.categoria_id and sucursales.filter(pk=instancia.sucursal_id).exists():
            categoria = instancia.categoria
            if not categoria.activa or (categoria.empresa_id and categoria.empresa_id != instancia.sucursal.empresa_id):
                campo.widget.categoria_historica = categoria.pk
                campo.widget.sucursal_historica = instancia.sucursal_id
                disponibles |= CategoriaGasto.objects.filter(pk=categoria.pk)
        campo.queryset = disponibles.select_related("empresa")


class CategoriaPorSucursalAdminForm(CategoriasPorSucursalFormMixin, forms.ModelForm):
    pass


class CategoriaPorSucursalAdminMixin:
    form = CategoriaPorSucursalAdminForm

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if request.user.is_superuser:
            return queryset
        return queryset.filter(sucursal__in=sucursales_en_contexto(request))

    def get_form(self, request, obj=None, **kwargs):
        formulario = super().get_form(request, obj, **kwargs)
        if request.user.is_superuser:
            return formulario
        sucursales = sucursales_en_contexto(request)

        class FormularioAutorizado(formulario):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                if {"sucursal", "categoria"}.issubset(self.fields):
                    self.fields["sucursal"].queryset = sucursales
                    self.limitar_categorias(sucursales)

        return FormularioAutorizado
