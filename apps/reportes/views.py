from django.shortcuts import render
# apps/reportes/views.py

from django.contrib import messages
from datetime import date
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.http import JsonResponse, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View
from django.views.generic import FormView, ListView, TemplateView
from django.utils import timezone





from apps.core.mixins import ModulePermissionMixin, SucursalPermissionMixin
from apps.reportes.forms import ReporteMensualGenerarForm, ReporteMensualFiltroForm
from apps.reportes.models import ReporteMensual
from apps.promociones.models import Promocion
from apps.sucursales.models import Sucursal 
from apps.reportes.services.mensual import generar_reporte_mensual
from apps.reportes.services.permisos import get_sucursales_usuario as get_sucursales_reporte
from apps.reportes.services.promociones import reporte_promociones 


class ReporteMensualAccessMixin:
    """
    Controla qué reportes guardados puede consultar/regenerar el usuario.

    Regla:
    - superuser: todos
    - propietario: sus reportes
    - usuario asignado a sucursal: solo reportes de esa sucursal
      (NO consolidados ajenos)
    """

    def get_queryset(self):
        qs = ReporteMensual.objects.select_related(
            "propietario",
            "sucursal",
            "generado_por",
        )

        if self.request.user.is_superuser:
            return qs.filter(propietario=self.request.user)

        return qs.filter(
            Q(propietario=self.request.user) |
            Q(sucursal__usuarios=self.request.user)
        ).distinct()


class ReporteMensualGenerarView(
    LoginRequiredMixin,
    ModulePermissionMixin,
    SucursalPermissionMixin,
    FormView,
):
    template_name = "reportes/reporte_mensual_generar.html"
    form_class = ReporteMensualGenerarForm
    module_permission = "administracion"

    def get_initial(self):
        initial = super().get_initial()

        anio = self.request.GET.get("anio")
        mes = self.request.GET.get("mes")
        sucursal_id = self.request.GET.get("sucursal")

        if anio:
            initial["anio"] = anio
        if mes:
            initial["mes"] = mes
        if sucursal_id:
            initial["sucursal"] = sucursal_id

        return initial

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["usuario"] = self.request.user
        kwargs["sucursales_qs"] = get_sucursales_reporte(self.request.user)
        return kwargs

    def form_valid(self, form):
        sucursal = form.cleaned_data.get("sucursal")

        reporte = generar_reporte_mensual(
            usuario=self.request.user,
            anio=form.cleaned_data["anio"],
            mes=form.cleaned_data["mes"],
            tipo_periodo=form.cleaned_data["tipo_periodo"],
            sucursal_id=sucursal.id if sucursal else None,
        )

        messages.success(
            self.request,
            "El reporte mensual fue generado/regenerado correctamente.",
        )

        return redirect("reportes:reporte_mensual_detalle", pk=reporte.pk)


class ReporteMensualRegenerarView(
    LoginRequiredMixin,
    ModulePermissionMixin,
    ReporteMensualAccessMixin,
    View,
):
    module_permission = "administracion"

    def post(self, request, *args, **kwargs):
        reporte = get_object_or_404(self.get_queryset(), pk=kwargs["pk"])

        reporte_actualizado = generar_reporte_mensual(
            usuario=request.user,
            anio=reporte.anio,
            mes=reporte.mes,
            tipo_periodo=reporte.tipo_periodo,
            sucursal_id=reporte.sucursal_id,
        )

        messages.success(
            request,
            "El reporte mensual fue regenerado correctamente.",
        )

        return redirect(
            "reportes:reporte_mensual_detalle",
            pk=reporte_actualizado.pk,
        )

    def get(self, request, *args, **kwargs):
        return HttpResponseNotAllowed(["POST"])


class ReporteMensualJSONView(
    LoginRequiredMixin,
    ModulePermissionMixin,
    ReporteMensualAccessMixin,
    View,
):
    module_permission = "administracion"

    def get(self, request, *args, **kwargs):
        reporte = get_object_or_404(self.get_queryset(), pk=kwargs["pk"])

        return JsonResponse(
            reporte.datos,
            safe=True,
            json_dumps_params={
                "indent": 2,
                "ensure_ascii": False,
            },
        )


class ReporteMensualDetalleView(
    LoginRequiredMixin, ModulePermissionMixin, ReporteMensualAccessMixin, TemplateView,
):
    template_name = "reportes/reporte_mensual_detalle.html"
    module_permission = "administracion"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["reporte"] = get_object_or_404(self.get_queryset(), pk=kwargs["pk"])
        return context


class ReporteMensualListView(LoginRequiredMixin,ModulePermissionMixin,ReporteMensualAccessMixin,SucursalPermissionMixin,ListView,):
    model = ReporteMensual
    template_name = "reportes/reporte_mensual_list.html"
    context_object_name = "reportes"
    paginate_by = 20
    module_permission = "administracion"

    def get_filter_form(self):
        if not hasattr(self, "_filter_form"):
            self._filter_form = ReporteMensualFiltroForm(
                data=self.request.GET or None,
                usuario=self.request.user,
                sucursales_qs=get_sucursales_reporte(self.request.user),
            )
        return self._filter_form

    def get_queryset(self):
        qs = super().get_queryset().select_related(
            "propietario",
            "sucursal",
            "generado_por",
        )

        form = self.get_filter_form()

        if form.is_valid():
            anio = form.cleaned_data.get("anio")
            mes = form.cleaned_data.get("mes")
            sucursal = form.cleaned_data.get("sucursal")
            consolidado = form.cleaned_data.get("consolidado")

            if anio:
                qs = qs.filter(anio=anio)

            if mes:
                qs = qs.filter(mes=mes)

            if sucursal:
                qs = qs.filter(sucursal=sucursal)

            if consolidado == "si":
                qs = qs.filter(sucursal__isnull=True)
            elif consolidado == "no":
                qs = qs.filter(sucursal__isnull=False)

        return qs.order_by("-anio", "-mes", "tipo_periodo", "sucursal__nombre", "id")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["filter_form"] = self.get_filter_form()
        return context



class ReportePromocionesView(
    LoginRequiredMixin,
    SucursalPermissionMixin,
    TemplateView,
):
    template_name = "reportes/promociones.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        hoy = timezone.localdate()

        def leer_fecha(nombre, predeterminada):
            valor = self.request.GET.get(nombre)

            if not valor:
                return predeterminada

            try:
                return date.fromisoformat(valor)
            except ValueError:
                return predeterminada

        fecha_inicio = leer_fecha(
            "fecha_inicio",
            hoy.replace(day=1),
        )

        fecha_fin = leer_fecha(
            "fecha_fin",
            hoy,
        )

        # =====================================
        # SUCURSALES PERMITIDAS
        # =====================================

        sucursales = list(
            get_sucursales_reporte(self.request.user)
            .filter(activa=True)
            .order_by("nombre")
        )

        permitidas_ids = {
            sucursal.id
            for sucursal in sucursales
        }

        # =====================================
        # SELECCIÓN MÚLTIPLE
        # =====================================

        recibidas = self.request.GET.getlist(
            "sucursales"
        )

        seleccionadas_ids = set()

        for valor in recibidas:
            if valor.isdigit():
                sucursal_id = int(valor)

                if sucursal_id in permitidas_ids:
                    seleccionadas_ids.add(sucursal_id)

        # Sin selección, mostrar todas
        # las sucursales permitidas.
        todas_sucursales = (
            not seleccionadas_ids
            or seleccionadas_ids == permitidas_ids
        )

        if todas_sucursales:
            sucursales_filtro = permitidas_ids
            seleccionadas_ids = set()
        else:
            sucursales_filtro = seleccionadas_ids

        # =====================================
        # OTROS FILTROS
        # =====================================

        def leer_id(nombre):
            valor = self.request.GET.get(nombre, "")
            return int(valor) if valor.isdigit() else None

        promocion_id = leer_id("promocion")
        tipo = self.request.GET.get("tipo", "")

        tipos_validos = {
            valor
            for valor, etiqueta in Promocion.Tipo.choices
        }

        if tipo not in tipos_validos:
            tipo = ""

        # =====================================
        # GENERAR REPORTE
        # =====================================

        resultado = reporte_promociones(
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
            sucursales_ids=list(sucursales_filtro),
            promocion_id=promocion_id,
            tipo=tipo or None,
        )

        context.update({
            "resumen": resultado["resumen"],
            "por_promocion": resultado["por_promocion"],
            "por_sucursal": resultado["por_sucursal"],

            "fecha_inicio": fecha_inicio,
            "fecha_fin": fecha_fin,

            "sucursales": sucursales,
            "sucursales_seleccionadas": seleccionadas_ids,
            "todas_sucursales": todas_sucursales,

            "promociones": Promocion.objects.order_by(
                "nombre"
            ),
            "tipos": Promocion.Tipo.choices,

            "promocion_id": promocion_id,
            "tipo_seleccionado": tipo,
        })

        return context
