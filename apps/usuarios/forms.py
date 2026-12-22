from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db.models import Q

from apps.nomina.models import Empleado
from apps.sucursales.models import Empresa, Sucursal
from apps.core.forms import TailwindModelForm

from .models import EmpresaUsuario


PERMISOS_MODULO = (
    "administracion", "dashboard", "ventas", "finanzas", "inventario",
    "supervisor", "gastos", "compras", "nomina",
)
PERMISOS_OPERACION = {
    "reponer_caja_chica": ("gastos", "puede_reponer_caja_chica", "Reponer caja chica"),
    "recuento_inventario": ("inventario", "realizar_recuento_inventario", "Realizar recuento de inventario"),
}


class CuentaUsuarioForm(TailwindModelForm):
    empresa = forms.ModelChoiceField(queryset=Empresa.objects.none())
    rol = forms.ChoiceField(choices=EmpresaUsuario.Rol.choices)
    sucursales = forms.ModelMultipleChoiceField(
        queryset=Sucursal.objects.none(), required=False,
        help_text="Sucursales autorizadas para operar; la sucursal laboral se elige aparte.",
        widget=forms.CheckboxSelectMultiple,
    )
    password1 = forms.CharField(label="Contraseña", widget=forms.PasswordInput, required=False)
    password2 = forms.CharField(label="Confirmar contraseña", widget=forms.PasswordInput, required=False)
    empleado_opcion = forms.ChoiceField(
        label="Vínculo laboral",
        choices=(("ninguno", "Sin empleado"), ("existente", "Vincular empleado existente"),
                 ("nuevo", "Crear empleado en esta misma pantalla")),
    )
    empleado_existente = forms.ModelChoiceField(
        label="Empleado existente", queryset=Empleado.objects.none(), required=False,
    )

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "is_active")

    def __init__(self, *args, empresas, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["sucursales"].widget.attrs["class"] = (
            "h-4 w-4 rounded border-slate-300 text-sky-700 focus:ring-sky-500"
        )
        self.fields["empresa"].queryset = empresas
        empresa_id = self.data.get("empresa") if self.is_bound else self.initial.get("empresa")
        empresa = (
            empresas.filter(pk=empresa_id).first()
            if empresa_id and str(empresa_id).isascii() and str(empresa_id).isdecimal()
            and len(str(empresa_id)) <= 19 and int(empresa_id) <= 9223372036854775807
            else None
        )
        if empresa:
            self.fields["sucursales"].queryset = Sucursal.objects.filter(empresa=empresa)
            empleados = Empleado.objects.filter(sucursal__empresa=empresa)
            self.fields["empleado_existente"].queryset = (
                empleados.filter(Q(usuario__isnull=True) | Q(usuario=self.instance))
                if self.instance.pk else empleados.filter(usuario__isnull=True)
            )
        perfil = getattr(self.instance, "perfil", None) if self.instance.pk else None
        for permiso in PERMISOS_MODULO:
            self.fields[permiso] = forms.BooleanField(required=False, initial=getattr(perfil, permiso, False))
        for nombre, (aplicacion, codigo, etiqueta) in PERMISOS_OPERACION.items():
            inicial = self.instance.pk and self.instance.user_permissions.filter(
                content_type__app_label=aplicacion, codename=codigo,
            ).exists()
            self.fields[nombre] = forms.BooleanField(required=False, initial=inicial, label=etiqueta)
        for nombre in (*PERMISOS_MODULO, *PERMISOS_OPERACION):
            self.fields[nombre].widget.attrs["class"] = (
                "h-4 w-4 rounded border-slate-300 text-sky-700 focus:ring-sky-500"
            )

    def clean(self):
        datos = super().clean()
        if not self.instance.pk and not datos.get("password1"):
            self.add_error("password1", "La contraseña es obligatoria para una cuenta nueva.")
        if datos.get("password1") != datos.get("password2"):
            self.add_error("password2", "Las contraseñas no coinciden.")
        if datos.get("password1"):
            try:
                validate_password(datos["password1"], self.instance)
            except ValidationError as error:
                self.add_error("password1", error)
        empresa = datos.get("empresa")
        if empresa and any(sucursal.empresa_id != empresa.pk for sucursal in datos.get("sucursales", [])):
            self.add_error("sucursales", "Las sucursales deben pertenecer a la empresa seleccionada.")
        if datos.get("empleado_opcion") == "existente" and not datos.get("empleado_existente"):
            self.add_error("empleado_existente", "Selecciona un empleado existente.")
        return datos
