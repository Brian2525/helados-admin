from apps.sucursales.acceso import (
    EMPRESA_ACTIVA,
    sucursales_en_contexto,
    sucursales_operativas,
)
from apps.compras.models import Proveedor
from django.shortcuts import redirect
from django.core.exceptions import PermissionDenied
from apps.core.permissions import tiene_permiso_operacion



class SucursalPermissionMixin:

    sucursal_lookup = "sucursal"

    def get_sucursales_usuario(self):
        return sucursales_en_contexto(self.request)

    def filtrar_por_sucursal_usuario(self, queryset):
        if self.request.user.is_superuser and EMPRESA_ACTIVA not in self.request.session:
            return queryset
        sucursales = self.get_sucursales_usuario()

        return queryset.filter(
            **{
                f"{self.sucursal_lookup}__in": sucursales
            }
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["sucursales"] = self.get_sucursales_usuario()
        return context

class SucursalQuerysetMixin(SucursalPermissionMixin):

    def get_queryset(self):
        return self.filtrar_por_sucursal_usuario(super().get_queryset())

class SucursalFormMixin(SucursalPermissionMixin):

    def get_form(self, form_class=None):
        form = super().get_form(form_class)

        if "sucursal" in form.fields:
            sucursales = self.get_sucursales_usuario()
            form.fields["sucursal"].queryset = sucursales
            if hasattr(form, "limitar_categorias"):
                form.limitar_categorias(sucursales)

        if "proveedor" in form.fields:
            if self.request.user.is_superuser:
                form.fields["proveedor"].queryset = Proveedor.objects.all()
            else:
                form.fields["proveedor"].queryset = Proveedor.objects.filter(
                    propietario=self.request.user
                )

        return form



class PropietarioQuerysetMixin:
    def get_queryset(self):
        qs = super().get_queryset()

        if self.request.user.is_superuser:
            return qs

        return qs.filter(
            propietario=self.request.user
        )






class ModulePermissionMixin:

    module_permission = None

    def dispatch(self, request, *args, **kwargs):

        if not request.user.is_authenticated:
            return super().dispatch(request, *args, **kwargs)

        if request.user.is_superuser:
            return super().dispatch(
                request,
                *args,
                **kwargs
            )

        perfil = getattr(request.user, "perfil", None)

        if perfil is None or not getattr(perfil, self.module_permission, False):
            raise PermissionDenied

        return super().dispatch(
            request,
            *args,
            **kwargs
        )


class PermisoOperacionSucursalMixin:
    permiso_operacion = None
    modulos_operacion = ()

    def validar_operacion(self, request):
        if not tiene_permiso_operacion(
            request.user,
            permiso=self.permiso_operacion,
            sucursal=request.sucursal_activa,
            modulos=self.modulos_operacion,
        ):
            raise PermissionDenied

    def get(self, request, *args, **kwargs):
        self.validar_operacion(request)
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        self.validar_operacion(request)
        return super().post(request, *args, **kwargs)





class SucursalActivaMixin:

    session_key = "sucursal_activa_id"

    def get_sucursal_activa(self):

        sucursal_id = self.request.session.get(
            self.session_key
        )

        if not sucursal_id:
            return None

        sucursales_permitidas = (
            sucursales_operativas(self.get_sucursales_usuario())
        )

        sucursal = (
            sucursales_permitidas
            .filter(
                id=sucursal_id,
                activa=True,
            )
            .first()
        )

        # La sucursal guardada ya no es válida
        if not sucursal:

            self.request.session.pop(
                self.session_key,
                None
            )

            return None

        return sucursal


    def dispatch(self, request, *args, **kwargs):

        # Superusuario también debe elegir
        # una sucursal para trabajar.

        sucursal = self.get_sucursal_activa()

        if not sucursal:

            return redirect(
                "sucursales:seleccionar_sucursal"
            )

        request.sucursal_activa = sucursal

        return super().dispatch(
            request,
            *args,
            **kwargs
        )
