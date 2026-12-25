from django.urls import reverse_lazy
from django.http import Http404
from django.core.exceptions import PermissionDenied
from django.views.generic import (
    ListView,
    CreateView,
    UpdateView,
    DeleteView,
)

from .acceso import (
    EMPRESA_ACTIVA,
    empresa_activa,
    empresas_administrables,
    empresas_del_usuario,
    sucursales_del_usuario,
    sucursales_operativas,
)
from .models import Empresa, Sucursal
from .forms import SucursalForm
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views import View

from django.contrib import messages

from django.shortcuts import render, redirect, get_object_or_404


from apps.core.mixins import SucursalPermissionMixin, SucursalActivaMixin, ModulePermissionMixin
from apps.usuarios.models import EmpresaUsuario


class EmpresaListView(LoginRequiredMixin, ListView):
    template_name = "sucursales/empresas.html"
    context_object_name = "empresas"

    def get_queryset(self):
        return empresas_administrables(self.request.user).order_by("nombre", "pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        perfil = getattr(self.request.user, "perfil", None)
        context["puede_crear_empresa"] = (
            self.request.user.is_superuser or getattr(perfil, "administracion", False)
        )
        return context


class EmpresaCreateView(ModulePermissionMixin, LoginRequiredMixin, CreateView):
    model = Empresa
    module_permission = "administracion"
    fields = ["nombre"]
    template_name = "sucursales/empresa_form.html"
    success_url = reverse_lazy("sucursales:empresas")

    def form_valid(self, form):
        form.instance.propietario = self.request.user
        return super().form_valid(form)


class CambiarEmpresaView(LoginRequiredMixin, View):
    def post(self, request):
        empresa_id = request.POST.get("empresa", "")
        origen = request.POST.get("origen", "")
        desde_pos = origen == "pos"
        if empresa_id == "sin_empresa":
            if not sucursales_del_usuario(request.user).filter(empresa__isnull=True).exists():
                raise Http404
            empresa = None
        else:
            if not empresa_id.isascii() or not empresa_id.isdecimal() or len(empresa_id) > 19:
                raise Http404
            empresa = get_object_or_404(empresas_del_usuario(request.user), pk=empresa_id)

        destino = {
            "pos": "sucursales:seleccionar_sucursal",
            "administracion": "sucursales:list",
            "dashboard": "dashboard:home",
        }.get(origen, "inicio")
        if EMPRESA_ACTIVA in request.session and request.session[EMPRESA_ACTIVA] == (empresa.pk if empresa else None):
            if desde_pos:
                destino = "ventas:pos_nueva_venta"
            return redirect(destino)

        if request.session.get("pos_venta") and request.POST.get("descartar_venta") != "1":
            return render(request, "sucursales/confirmar_empresa.html", {
                "empresa_destino": empresa,
                "empresa_id": empresa_id,
                "origen": origen,
            })

        request.session.pop("pos_venta", None)
        request.session.pop("sucursal_activa_id", None)
        request.session[EMPRESA_ACTIVA] = empresa.pk if empresa else None
        return redirect(destino)

class AdministrarSucursalesMixin(LoginRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            self.empresa = empresa_activa(request)
            perfil = getattr(request.user, "perfil", None)
            administrador = request.user.is_superuser or getattr(perfil, "administracion", False)
            if self.empresa:
                administrador_empresa = EmpresaUsuario.objects.filter(
                    empresa=self.empresa,
                    usuario=request.user,
                    rol=EmpresaUsuario.Rol.ADMINISTRADOR,
                ).exists()
                permitido = (administrador or administrador_empresa) and empresas_administrables(
                    request.user
                ).filter(pk=self.empresa.pk).exists()
            else:
                permitido = administrador
            if not permitido:
                raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return sucursales_del_usuario(self.request.user).filter(empresa=self.empresa)


class SucursalListView(AdministrarSucursalesMixin, ListView):
    model = Sucursal
    template_name = "sucursales/list.html"
    context_object_name = "sucursales"



class SucursalCreateView(AdministrarSucursalesMixin, CreateView):
    model = Sucursal
    form_class = SucursalForm
    template_name = "sucursales/form.html"
    success_url = reverse_lazy("sucursales:list")


    def form_valid(self, form):
        form.instance.empresa = self.empresa
        form.instance.propietario = self.empresa.propietario if self.empresa else self.request.user

        if Sucursal.objects.filter(
            propietario=form.instance.propietario,
            nombre=form.instance.nombre,
        ).exists():
            form.add_error(
                "nombre",
                "Ya tienes una sucursal con ese nombre."
            )
            return self.form_invalid(form)

        return super().form_valid(form)
        
    



class SucursalUpdateView(AdministrarSucursalesMixin, UpdateView):
    model = Sucursal
    form_class = SucursalForm
    template_name = "sucursales/form.html"
    success_url = reverse_lazy("sucursales:list")



class SucursalDeleteView(AdministrarSucursalesMixin, DeleteView):
    model = Sucursal
    template_name = "sucursales/delete.html"
    success_url = reverse_lazy("sucursales:list")





class SeleccionarSucursalView(LoginRequiredMixin,SucursalPermissionMixin,View):

    template_name = "sucursales/seleccionar.html"

    def get(self, request):

        sucursales = (
            sucursales_operativas(self.get_sucursales_usuario())
            .filter(activa=True)
            .select_related("empresa")
            .order_by("empresa__nombre", "nombre")
        )

        return render(
            request,
            self.template_name,
            {
                "sucursales": sucursales
            }
        )


    def post(self, request):

        sucursal_id = request.POST.get(
            "sucursal"
        )

        sucursal = (
            sucursales_operativas(self.get_sucursales_usuario())
            .filter(
                id=sucursal_id,
                activa=True,
            )
            .first()
        )

        if not sucursal:

            messages.error(
                request,
                "La sucursal seleccionada no es válida."
            )

            return redirect(
                "sucursales:seleccionar_sucursal"
            )


        request.session[
            "sucursal_activa_id"
        ] = sucursal.id
        if sucursal.empresa_id:
            request.session[EMPRESA_ACTIVA] = sucursal.empresa_id

        messages.success(
            request,
            f"Sucursal activa: {sucursal.nombre}"
        )

        return redirect(
            "ventas:pos_nueva_venta"
        )



class ConfirmarCambioSucursalView(LoginRequiredMixin,SucursalActivaMixin,SucursalPermissionMixin,View):

    template_name = (
        "sucursales/confirmar_cambio.html"
    )

    def get(self, request):

        return render(
            request,
            self.template_name,
            {
                "sucursal_activa":
                    request.sucursal_activa
            }
        )


    def post(self, request):

        request.session.pop(
            "sucursal_activa_id",
            None
        )

        return redirect(
            "sucursales:seleccionar_sucursal"
        )
