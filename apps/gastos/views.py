from django.urls import reverse_lazy
from django.db.models import Q
from django.views.generic import (
    ListView,
    CreateView,
    UpdateView,
    DeleteView,
    TemplateView,
)

from datetime import date
from calendar import monthrange
from apps.servicios.models import ServicioRecurrente, PagoServicio



from .models import CategoriaGasto, Gasto, CajaChica, MovimientoCajaChica
from .forms import CategoriaGastoForm, GastoForm, GastoCajaChicaForm
from .services import registrar_gasto_caja_chica, ingresar_dinero_caja_chica
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from apps.sucursales.models import Sucursal
from apps.compras.models import CuentaPorPagar
from apps.nomina.models import Empleado, Nomina
from apps.core.permissions import tiene_permiso_operacion


from django.db.models import Sum
from django.core.exceptions import ValidationError, PermissionDenied
from django.shortcuts import redirect, render
from django.db.models.deletion import ProtectedError
from apps.sucursales.acceso import empresa_activa, empresas_administrables
from .categorias import categorias_de_movimientos
from django.views import View
from django.contrib import messages





from apps.core.mixins import SucursalQuerysetMixin, SucursalFormMixin,SucursalPermissionMixin,ModulePermissionMixin, SucursalActivaMixin

















 
class CategoriaGastoListView(LoginRequiredMixin, TemplateView):
    template_name = "gastos/categorias/list.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        empresa = empresa_activa(self.request)
        contexto["genericas"] = CategoriaGasto.objects.filter(empresa__isnull=True)
        contexto["personalizadas"] = CategoriaGasto.objects.filter(empresa=empresa) if empresa else CategoriaGasto.objects.none()
        contexto["empresa_catalogo"] = empresa
        contexto["puede_administrar_catalogo"] = bool(
            empresa and empresas_administrables(self.request.user).filter(pk=empresa.pk).exists()
        )
        return contexto


class AdministrarCategoriaEmpresaMixin(LoginRequiredMixin):
    model = CategoriaGasto
    success_url = reverse_lazy("gastos:categoria_list")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            self.empresa = empresa_activa(request)
            if not self.empresa or not empresas_administrables(request.user).filter(pk=self.empresa.pk).exists():
                raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return CategoriaGasto.objects.filter(empresa=self.empresa)

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["empresa_catalogo"] = self.empresa
        return contexto


class CategoriaGastoCreateView(AdministrarCategoriaEmpresaMixin, CreateView):
    form_class = CategoriaGastoForm
    template_name = "gastos/categorias/form.html"

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.instance.empresa = self.empresa
        return form

    def form_valid(self, form):
        empresa_del_formulario = self.request.POST.get("empresa_contexto")
        if empresa_del_formulario is not None and empresa_del_formulario != str(self.empresa.pk):
            form.add_error(None, "Cambió la empresa activa. Verifica la empresa antes de guardar.")
            return self.form_invalid(form)
        return super().form_valid(form)


class CategoriaGastoUpdateView(AdministrarCategoriaEmpresaMixin, UpdateView):
    form_class = CategoriaGastoForm
    template_name = "gastos/categorias/form.html"


class CategoriaGastoDeleteView(AdministrarCategoriaEmpresaMixin, DeleteView):
    template_name = "gastos/categorias/delete.html"

    def form_valid(self, form):
        try:
            return super().form_valid(form)
        except ProtectedError:
            form.add_error(None, "La categoría tiene movimientos asociados. Puedes desactivarla desde Editar.")
            return self.form_invalid(form)




class GastoListView(ModulePermissionMixin, SucursalQuerysetMixin, LoginRequiredMixin, ListView):
    model = Gasto
    template_name = "gastos/list.html"
    context_object_name = "gastos"
    paginate_by = 20
    module_permission = "finanzas"

    def get_queryset(self):
        queryset = super().get_queryset()

        sucursal = self.request.GET.get("sucursal")
        categoria = self.request.GET.get("categoria")
        fecha_inicio = self.request.GET.get("fecha_inicio")
        fecha_fin = self.request.GET.get("fecha_fin")

        if sucursal:
            queryset = queryset.filter(sucursal_id=sucursal)

        if categoria:
            queryset = queryset.filter(categoria_id=categoria)

        if fecha_inicio:
            queryset = queryset.filter(fecha__gte=fecha_inicio)

        if fecha_fin:
            queryset = queryset.filter(fecha__lte=fecha_fin)

        return queryset.order_by("-fecha", "-id")

    def get_context_data(self, **kwargs):

        context = super().get_context_data(**kwargs) 
        # Categorías disponibles 
        context["categorias"] = categorias_de_movimientos(
            self.filtrar_por_sucursal_usuario(Gasto.objects.all()), self.get_sucursales_usuario(),
        )
        # Total de todos los gastos que cumplen los filtros 
        total_gastos = self.get_queryset().aggregate( 
            total=Sum("monto") 
            )["total"] or 0 
        context["total_gastos"] = total_gastos 

        return context


class GastoCreateView(ModulePermissionMixin, SucursalQuerysetMixin, SucursalFormMixin, LoginRequiredMixin, CreateView):
    model = Gasto
    form_class = GastoForm
    template_name = "gastos/form.html"
    success_url = reverse_lazy("gastos:list")
    module_permission = "ventas"

class GastoUpdateView(SucursalQuerysetMixin, SucursalFormMixin, LoginRequiredMixin, UpdateView):
    model = Gasto
    form_class = GastoForm
    template_name = "gastos/form.html"
    success_url = reverse_lazy("gastos:list")
    module_permission = "finanzas"


class GastoDeleteView(ModulePermissionMixin,SucursalQuerysetMixin, SucursalFormMixin, LoginRequiredMixin, DeleteView):
    model = Gasto
    template_name = "gastos/delete.html"
    success_url = reverse_lazy("gastos:list")
    module_permission = "finanzas"




  
class CompromisosListView(LoginRequiredMixin,SucursalPermissionMixin,TemplateView):

    template_name = "gastos/compromisos_pago.html"

    def get_context_data(self, **kwargs):

        context = super().get_context_data(**kwargs)

        hoy = date.today()

        # ==========================================================
        # FILTROS
        # ==========================================================

        tipo = self.request.GET.get("tipo", "todos")

        try:
            mes = int(self.request.GET.get("mes", hoy.month))
            if mes < 1 or mes > 12:
                mes = hoy.month
        except (TypeError, ValueError):
            mes = hoy.month

        try:
            anio = int(self.request.GET.get("anio", hoy.year))
        except (TypeError, ValueError):
            anio = hoy.year

        sucursal_id = self.request.GET.get("sucursal", "")

        compromisos = []

        # ==========================================================
        # SUCURSALES DISPONIBLES PARA EL USUARIO
        # ==========================================================

        sucursales = self.request.user.sucursales_asignadas.all()

        # Si el usuario es propietario, agregar sus sucursales
        sucursales_propias = self.request.user.sucursales_propias.all()

        sucursales = (
            (sucursales | sucursales_propias)
            .distinct()
            .order_by("nombre")
        )

        # ==========================================================
        # FILTRO DE SUCURSAL
        # ==========================================================

        if sucursal_id:
            try:
                sucursal_id = int(sucursal_id)
            except (TypeError, ValueError):
                sucursal_id = ""

        # ==========================================================
        # SERVICIOS RECURRENTES
        # ==========================================================

        if tipo in ["todos", "servicios"]:

            servicios = self.filtrar_por_sucursal_usuario(
                ServicioRecurrente.objects.filter(
                    activo=True
                ).select_related(
                    "sucursal",
                    "categoria"
                )
            )

            if sucursal_id:
                servicios = servicios.filter(
                    sucursal_id=sucursal_id
                )

            # Último día del mes seleccionado
            ultimo_dia = monthrange(anio, mes)[1]

            for servicio in servicios:

                # --------------------------------------------------
                # ¿Ya fue pagado ese servicio durante el mes?
                # --------------------------------------------------

                pagado = PagoServicio.objects.filter(
                    servicio=servicio,
                    fecha_pago__year=anio,
                    fecha_pago__month=mes,
                ).exists()

                if pagado:
                    continue

                # --------------------------------------------------
                # Evitar error para servicios con día 29, 30 o 31
                # en meses que no tienen ese día.
                # --------------------------------------------------

                dia_pago = min(
                    servicio.dia_pago,
                    ultimo_dia
                )

                fecha_vencimiento = date(
                    anio,
                    mes,
                    dia_pago
                )

                dias_restantes = (
                    fecha_vencimiento - hoy
                ).days

                if dias_restantes < 0:
                    estado = "vencido"
                elif dias_restantes <= 5:
                    estado = "proximo"
                else:
                    estado = "pendiente"

                compromisos.append({
                    "tipo": "Servicio",
                    "sucursal": servicio.sucursal,
                    "concepto": servicio.nombre,
                    "categoria": servicio.categoria,
                    "proveedor": servicio.proveedor,
                    "monto": servicio.monto_estimado,
                    "fecha": fecha_vencimiento,
                    "estado": estado,
                    "objeto": servicio,
                    "dias_restantes": dias_restantes,
                })

        # ==========================================================
        # CUENTAS POR PAGAR
        # ==========================================================

        if tipo in ["todos", "cuentas"]:

            cuentas = self.filtrar_por_sucursal_usuario(
                CuentaPorPagar.objects.select_related(
                    "proveedor",
                    "categoria",
                    "sucursal"
                )
            )

            if sucursal_id:
                cuentas = cuentas.filter(
                    sucursal_id=sucursal_id
                )

            # Filtrar por mes y año
            cuentas = cuentas.filter(
                fecha_vencimiento__year=anio,
                fecha_vencimiento__month=mes,
            )

            for cuenta in cuentas:

                if cuenta.estatus == "pagado":
                    continue

                dias_restantes = (
                    cuenta.fecha_vencimiento - hoy
                ).days

                # Si tu modelo usa "parcial", conservarlo
                if cuenta.estatus == "parcial":
                    estado = "parcial"
                elif dias_restantes < 0:
                    estado = "vencido"
                elif dias_restantes <= 5:
                    estado = "proximo"
                else:
                    estado = "pendiente"

                compromisos.append({
                    "tipo": "Cuenta",
                    "sucursal": cuenta.sucursal,
                    "concepto": cuenta.descripcion,
                    "categoria": cuenta.categoria,
                    "proveedor": cuenta.proveedor,
                    "monto": cuenta.saldo,
                    "fecha": cuenta.fecha_vencimiento,
                    "estado": estado,
                    "objeto": cuenta,
                    "dias_restantes": dias_restantes,
                })

        # ==========================================================
        # NÓMINA
        # ==========================================================

        if tipo in ["todos", "nomina"]:

            empleados = self.filtrar_por_sucursal_usuario(
                Empleado.objects.filter(
                    activo=True
                ).select_related(
                    "sucursal"
                )
            )

            if sucursal_id:
                empleados = empleados.filter(
                    sucursal_id=sucursal_id
                )

            nominas = Nomina.objects.filter(
                empleado__in=empleados,
                estado__in=["pendiente", "vencida"],
                fecha_vencimiento__year=anio,
                fecha_vencimiento__month=mes,
            ).select_related(
                "empleado",
                "empleado__sucursal",
            )

            for nomina in nominas:

                dias_restantes = (
                    nomina.fecha_vencimiento - hoy
                ).days

                if dias_restantes < 0:
                    estado = "vencido"
                elif dias_restantes <= 5:
                    estado = "proximo"
                else:
                    estado = "pendiente"

                compromisos.append({
                    "tipo": "Nomina",
                    "sucursal": nomina.empleado.sucursal,
                    "concepto": nomina.empleado.nombre,
                    "categoria": "Nómina",
                    "proveedor": "Empleado",
                    "monto": nomina.monto,
                    "fecha": nomina.fecha_vencimiento,
                    "estado": estado,
                    "objeto": nomina,
                    "dias_restantes": dias_restantes,
                })

        # ==========================================================
        # ORDENAR
        # ==========================================================

        compromisos.sort(
            key=lambda x: x["fecha"]
        )

        # ==========================================================
        # CONTEXTO
        # ==========================================================

        context["compromisos"] = compromisos
        context["tipo"] = tipo
        context["mes"] = mes
        context["anio"] = anio
        context["sucursal_id"] = sucursal_id
        context["sucursales"] = sucursales

        return context




class CajaChicaView(
    LoginRequiredMixin,
    SucursalPermissionMixin,
    SucursalActivaMixin,
    View,
):
    template_name = "gastos/caja_chica.html"

    def get_caja(self):
        return CajaChica.objects.filter(
            sucursal=self.request.sucursal_activa
        ).first()

    def get_contexto(self, form=None):
        caja = self.get_caja()

        movimientos = MovimientoCajaChica.objects.none()
        total_gastos = 0

        if caja:
            movimientos = (
                MovimientoCajaChica.objects.filter(
                    caja_chica=caja
                )
                .select_related(
                    "usuario",
                    "gasto",
                    "gasto__categoria",
                )
                .order_by("-created_at", "-id")[:20]
            )

            total_gastos = (
                MovimientoCajaChica.objects.filter(
                    caja_chica=caja,
                    tipo=MovimientoCajaChica.TipoMovimiento.GASTO,
                ).aggregate(
                    total=Sum("monto")
                )["total"] or 0
            )

        return {
            "sucursal": self.request.sucursal_activa,
            "caja": caja,
            "movimientos": movimientos,
            "total_gastos": abs(total_gastos),
            "form": form or GastoCajaChicaForm(sucursal=self.request.sucursal_activa),
            "puede_reponer": (
                            self.request.user.is_superuser
                            or (
                                self.request.user.is_authenticated
                                and self.request.sucursal_activa.propietario_id
                                == self.request.user.pk
                            )
                        ),
        }

    def get(self, request, *args, **kwargs):
        return render(
            request,
            self.template_name,
            self.get_contexto(),
        )

    def post(self, request, *args, **kwargs):
        caja = self.get_caja()

        if not caja or not caja.activa:
            messages.error(
                request,
                "La caja chica no está habilitada."
            )
            return redirect("gastos:caja_chica")

        form = GastoCajaChicaForm(
            request.POST,
            request.FILES,
            sucursal=request.sucursal_activa,
        )

        if form.is_valid():
            try:
                registrar_gasto_caja_chica(
                    sucursal=request.sucursal_activa,
                    categoria=form.cleaned_data["categoria"],
                    monto=form.cleaned_data["monto"],
                    descripcion=form.cleaned_data["descripcion"],
                    usuario=request.user,
                )

                messages.success(
                    request,
                    "Gasto registrado correctamente."
                )
                return redirect("gastos:caja_chica")

            except ValidationError as error:
                form.add_error(None, error)

        return render(
            request,
            self.template_name,
            self.get_contexto(form=form),
            status=400,
        )


class ReponerCajaChicaView(
    LoginRequiredMixin,
    SucursalPermissionMixin,
    SucursalActivaMixin,
    UserPassesTestMixin,
    View,
):
    def test_func(self):
        return tiene_permiso_operacion(
            user=self.request.user,
            permiso="gastos.puede_reponer_caja_chica",
            sucursal=self.request.sucursal_activa,
        )

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            raise PermissionDenied(
                "No tienes permiso para reponer caja chica."
            )
        return super().handle_no_permission()

    def post(self, request, *args, **kwargs):
        try:
            ingresar_dinero_caja_chica(
                sucursal=request.sucursal_activa,
                monto=request.POST.get("monto"),
                usuario=request.user,
                observaciones=request.POST.get(
                    "observaciones", ""
                ),
            )

            messages.success(
                request,
                "Dinero ingresado correctamente."
            )

        except ValidationError as error:
            messages.error(
                request,
                "; ".join(error.messages)
            )

        return redirect("gastos:caja_chica")
