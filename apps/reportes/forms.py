# apps/reportes/forms.py

from django import forms
from django.utils import timezone

from apps.sucursales.models import Sucursal
from apps.reportes.services.periodos import obtener_rango_fijo


class ReporteMensualGenerarForm(forms.Form):
    tipo_periodo = forms.ChoiceField(label="Tipo de periodo", choices=[
        ("mensual", "Mensual"), ("bimestral", "Bimestral"),
        ("trimestral", "Trimestral"), ("anual", "Anual"),
    ])
    anio = forms.ChoiceField(label="Año")

    mes = forms.ChoiceField(label="Mes", choices=[
        (1, "Enero"), (2, "Febrero"), (3, "Marzo"), (4, "Abril"),
        (5, "Mayo"), (6, "Junio"), (7, "Julio"), (8, "Agosto"),
        (9, "Septiembre"), (10, "Octubre"), (11, "Noviembre"), (12, "Diciembre"),
    ])

    sucursal = forms.ModelChoiceField(
        queryset=Sucursal.objects.none(),
        required=False,
        empty_label="Todas mis sucursales (consolidado)",
        label="Sucursal",
    )

    def __init__(self, *args, usuario=None, sucursales_qs=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.usuario = usuario

        self.fields["sucursal"].queryset = sucursales_qs or Sucursal.objects.none()
        hoy = timezone.localdate()
        self.fields["anio"].choices = [(str(anio), str(anio)) for anio in range(hoy.year, 1999, -1)]
        self.fields["anio"].initial = str(hoy.year)
        self.fields["mes"].initial = str(hoy.month)
        self.fields["tipo_periodo"].initial = "mensual"

    def clean(self):
        cleaned_data = super().clean()

        if cleaned_data.get("anio"):
            cleaned_data["anio"] = int(cleaned_data["anio"])
        if cleaned_data.get("mes"):
            cleaned_data["mes"] = int(cleaned_data["mes"])
        if cleaned_data.get("anio") and cleaned_data.get("mes") and cleaned_data.get("tipo_periodo"):
            try:
                obtener_rango_fijo(cleaned_data["anio"], cleaned_data["mes"], cleaned_data["tipo_periodo"])
            except forms.ValidationError as error:
                self.add_error("mes", error)
        return cleaned_data





class ReporteMensualFiltroForm(forms.Form):
    anio = forms.IntegerField(
        required=False,
        min_value=2000,
        max_value=2100,
        label="Año",
    )

    mes = forms.IntegerField(
        required=False,
        min_value=1,
        max_value=12,
        label="Mes",
    )

    sucursal = forms.ModelChoiceField(
        queryset=Sucursal.objects.none(),
        required=False,
        empty_label="Todas",
        label="Sucursal",
    )

    consolidado = forms.ChoiceField(
        required=False,
        label="Alcance",
        choices=[
            ("", "Todos"),
            ("si", "Solo consolidados"),
            ("no", "Solo por sucursal"),
        ],
    )

    def __init__(self, *args, usuario=None, sucursales_qs=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.usuario = usuario

        self.fields["sucursal"].queryset = sucursales_qs or Sucursal.objects.none()


    def clean(self):
        cleaned_data = super().clean()

        sucursal = cleaned_data.get("sucursal")
        consolidado = cleaned_data.get("consolidado")

        if sucursal and consolidado == "si":
            self.add_error(
                "consolidado",
                "No puedes filtrar por sucursal específica y consolidado al mismo tiempo.",
            )

        return cleaned_data
