from django import forms
from apps.core.forms import TailwindModelForm
from apps.gastos.categorias import CategoriasPorSucursalFormMixin


from .models import ServicioRecurrente, PagoServicio


class ServicioRecurrenteForm(CategoriasPorSucursalFormMixin, TailwindModelForm):

    class Meta:
        model = ServicioRecurrente

        fields = [
            "sucursal",
            "categoria",
            "nombre",
            "proveedor",
            "monto_estimado",
            "dia_pago",
            "intervalo_meses",
            "fecha_primer_vencimiento",
            "activo",
            "observaciones",
        ]

        widgets = {

            "monto_estimado": forms.NumberInput(
                attrs={
                    "step": "0.01"
                }
            ),

            "dia_pago": forms.NumberInput(
                attrs={
                    "min": "1",
                    "max": "31"
                }
            ),

            "fecha_primer_vencimiento": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),

            "observaciones": forms.Textarea(
                attrs={
                    "rows": 3
                }
            )

        }



class PagoServicioForm(TailwindModelForm):

    class Meta:

        model = PagoServicio

        fields = [
            "servicio",
            "fecha_pago",
            "fecha_vencimiento",
            "monto",
            "observaciones",
        ]

        widgets = {
            "servicio": forms.HiddenInput(),
            "fecha_pago": forms.DateInput(
                attrs={"type": "date"}
            ),
            "fecha_vencimiento": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }
