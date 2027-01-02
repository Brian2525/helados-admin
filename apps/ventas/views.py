from django.http import Http404
import json
from django.db.models import Prefetch, Q


from django.urls import reverse_lazy
from django.views.generic import (
    DetailView,
    ListView,
    CreateView,
    UpdateView,
    DeleteView,
    TemplateView,
    )

from .models import ResumenSemanal, SolicitudAnulacionVenta, VentaDiaria
from django.views import View
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db import transaction
from django.db import IntegrityError, OperationalError
from django.db.models import Prefetch
from django.core.exceptions import ValidationError
from datetime import date, timedelta
import time
from django.http import JsonResponse
from django.http import HttpResponse
from django.core.exceptions import PermissionDenied
from apps.ventas.services_anulacion import (
    anular_venta,
    resolver_solicitud_anulacion,
    solicitar_anulacion_venta,
    usuario_puede_anular,
)
from apps.ventas.services_tickets import (
    datos_ticket_corte,
    datos_ticket_venta,
)



from .forms import ResumenSemanalForm, VentaDiariaForm, VentaDetalleFormSet, VentaForm, CierreCajaForm 
from decimal import Decimal, InvalidOperation
from apps.sucursales.models import Sucursal
from django.contrib.auth.mixins import LoginRequiredMixin
from apps.core.mixins import SucursalQuerysetMixin, SucursalFormMixin,ModulePermissionMixin, SucursalPermissionMixin, SucursalActivaMixin
from apps.core.capacitacion import perfiles_capacitacion
from .services import construir_resumen_semanal
from .models import (
    Venta,
    VentaDetalle,
    CierreDiario,
    CorteCaja,
    VarianteSucursalDeshabilitada,
)
from apps.sucursales.acceso import (
    EMPRESA_ACTIVA,
    empresa_activa,
    empresas_administrables,
    sucursales_del_usuario,
    sucursales_operativas,
)
from .services_cortes import (
    fecha_transicion_cortes, resumen_pendiente_corte,
    generar_corte_caja, ventas_pendientes_corte,
    verificar_corte_automatico, usuario_puede_verificar_corte,
)
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from uuid import UUID, uuid4
from apps.inventario.models import VarianteProducto, Producto, InventarioDiario, VarianteModificador, RecetaDetalle
from apps.inventario.presentacion import formatear_existencia
from apps.inventario.services import existencias_actuales_por_variante
from .forms import POSCobroForm
from .services import reporte_ventas_periodo, resumen_ventas_dia, generar_venta_diaria, aplicar_promociones_venta, calcular_promociones_carrito


from apps.inventario.services_modificadores import (
    obtener_modificadores_disponibles_por_variantes,
    validar_modificadores,
)

from apps.ventas.models import VentaDetalleModificador

from decimal import InvalidOperation, ROUND_HALF_UP
from django.contrib.staticfiles import finders
from django.templatetags.static import static
from django.urls import reverse
from apps.promociones.models import Promocion








class ResumenSemanalListView(ModulePermissionMixin,SucursalQuerysetMixin, LoginRequiredMixin,ListView ):
    model = ResumenSemanal
    module_permission = "administracion"
    template_name = "ventas/list.html"
    context_object_name = "ventas:resumenes"


class ResumenSemanalCreateView(ModulePermissionMixin,SucursalQuerysetMixin, SucursalFormMixin, LoginRequiredMixin, CreateView):
    model = ResumenSemanal
    module_permission = "administracion"
    form_class = ResumenSemanalForm
    template_name = "ventas/create.html"
    success_url = reverse_lazy("ventas:resumen_list")


class ResumenSemanalUpdateView(ModulePermissionMixin,SucursalQuerysetMixin,  SucursalFormMixin, LoginRequiredMixin, UpdateView):
    model = ResumenSemanal
    module_permission = "administracion"
    form_class = ResumenSemanalForm
    template_name = "ventas/update.html"
    success_url = reverse_lazy("ventas:resumen_list")


class ResumenSemanalDeleteView(ModulePermissionMixin,SucursalQuerysetMixin, LoginRequiredMixin, DeleteView):
    model = ResumenSemanal
    module_permission = "administracion"
    template_name = "ventas/delete.html"
    success_url = reverse_lazy("ventas:resumen_list")









class VentaDiariaListView(ModulePermissionMixin,SucursalQuerysetMixin,LoginRequiredMixin, ListView):

    model = VentaDiaria
    module_permission = "administracion"
    template_name = "ventas/ventas_diarias/venta_diaria_list.html"
    context_object_name = "ventas"
    paginate_by = 30


    def get_queryset(self):
        queryset = (
            VentaDiaria.objects
            .filter(sucursal__in=self.get_sucursales_usuario())
            .select_related("sucursal")
            .order_by("-fecha", "-id")
        )

        sucursal = self.request.GET.get("sucursal")
        fecha_inicio = self.request.GET.get("fecha_inicio")
        fecha_fin = self.request.GET.get("fecha_fin")

        if sucursal:
            queryset = queryset.filter(sucursal_id=sucursal)

        if fecha_inicio:
            queryset = queryset.filter(fecha__gte=fecha_inicio)

        if fecha_fin:
            queryset = queryset.filter(fecha__lte=fecha_fin)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        context["sucursales"] = self.get_sucursales_usuario()

        # Mantener valores seleccionados
        context["filtros"] = {
            "sucursal": self.request.GET.get("sucursal", ""),
            "fecha_inicio": self.request.GET.get("fecha_inicio", ""),
            "fecha_fin": self.request.GET.get("fecha_fin", ""),
        }

        return context











class VentaDiariaCreateView(ModulePermissionMixin,SucursalQuerysetMixin,SucursalFormMixin,LoginRequiredMixin,CreateView
):

    model = VentaDiaria
    module_permission = "ventas"
    form_class = VentaDiariaForm
    template_name = "ventas/ventas_diarias/venta_diaria_form.html"

    success_url = reverse_lazy(
        "ventas:venta_diaria_completada"
    )

    def form_valid(self, form):

        form.instance.usuario = self.request.user

        response = super().form_valid(form)

        construir_resumen_semanal(
            self.object.sucursal,
            self.object.fecha
        )

        return response
        



class VentaDiariaCompletadaView(LoginRequiredMixin,TemplateView):

    template_name = "ventas/ventas_diarias/venta_diaria_completada.html"

    def get_context_data(self, **kwargs):

       

        context = super().get_context_data(**kwargs)

        context["nombre_usuario"] = (
            self.request.user.get_full_name()
            or self.request.user.username
        )

        return context





class VentaDiariaUpdateView(ModulePermissionMixin,SucursalQuerysetMixin,SucursalFormMixin, LoginRequiredMixin, UpdateView):

    model = VentaDiaria
    module_permission = "administracion"
    form_class = VentaDiariaForm
    template_name = "ventas/ventas_diarias/venta_diaria_form.html"
    success_url = reverse_lazy(
        "ventas:venta_diaria_list"
    )

    def form_valid(self, form):

        venta_anterior = self.get_object()

        sucursal_anterior = venta_anterior.sucursal
        fecha_anterior = venta_anterior.fecha

        response = super().form_valid(form)

        construir_resumen_semanal(
            sucursal_anterior,
            fecha_anterior
        )

        construir_resumen_semanal(
            self.object.sucursal,
            self.object.fecha
        )

        return response




class VentaDiariaDeleteView(ModulePermissionMixin,SucursalQuerysetMixin,LoginRequiredMixin, DeleteView):

    model = VentaDiaria
    module_permission = "administracion"
    template_name = "ventas/ventas_diarias/venta_diaria_confirm_delete.html"
    success_url = reverse_lazy(
        "ventas:venta_diaria_list"
    )



    def delete(self, request, *args, **kwargs):

        venta = self.get_object()

        sucursal = venta.sucursal
        fecha = venta.fecha

        response = super().delete(request, *args, **kwargs)

        construir_resumen_semanal(
            sucursal,
            fecha
        )

        return response



class VentaListView(SucursalPermissionMixin, LoginRequiredMixin, ListView):
    model = Venta
    template_name = "ventas/venta_list.html"
    context_object_name = "ventas"
    paginate_by = 30

    def get_queryset(self):
        sucursales = self.get_sucursales_usuario()

        qs = (
            Venta.objects
            .filter(sucursal__in=sucursales)
            .select_related("sucursal", "usuario")
            .prefetch_related("detalles")
            .order_by("-fecha_hora")
        )

        sucursal_id = self.request.GET.get("sucursal")
        estado = self.request.GET.get("estado")
        fecha = self.request.GET.get("fecha")

        if sucursal_id:
            qs = qs.filter(sucursal_id=sucursal_id)

        if estado:
            qs = qs.filter(estado=estado)

        if fecha:
            qs = qs.filter(fecha_hora__date=fecha)

        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        sucursales = self.get_sucursales_usuario()
        sucursales_admin = [
            s for s in sucursales if usuario_puede_anular(self.request.user, sucursal=s)
        ]
        context["solicitudes_anulacion_pendientes"] = (
            SolicitudAnulacionVenta.objects.filter(
                sucursal__in=sucursales_admin,
                estado=SolicitudAnulacionVenta.Estado.PENDIENTE,
            )
            .select_related("venta", "sucursal", "solicitada_por")
            .order_by("-created_at")
            if sucursales_admin
            else []
        )
        return context


class VentaDetailView(SucursalPermissionMixin, LoginRequiredMixin, DetailView):
    model = Venta
    template_name = "ventas/venta_detail.html"
    context_object_name = "venta"

    def get_queryset(self):
        return (
            Venta.objects
            .filter(sucursal__in=self.get_sucursales_usuario())
            .select_related("sucursal", "usuario")
            .prefetch_related("detalles", "detalles__variante")
        )




class VentaCatalogoEmpresaMixin:
    def preparar_formset(self, formset):
        sucursales = self.get_sucursales_usuario()
        empresas = list(sucursales.values_list("empresa_id", flat=True).distinct())
        for detalle in formset.forms:
            detalle.fields["variante"].queryset = VarianteProducto.objects.filter(
                activo=True, producto__activo=True, producto__empresa_id__in=empresas
            )


class VentaCreateView(VentaCatalogoEmpresaMixin, SucursalPermissionMixin, LoginRequiredMixin, View):
    template_name = "ventas/venta_form.html"

    def get(self, request):
        form = VentaForm()
        form.fields["sucursal"].queryset = self.get_sucursales_usuario()
        formset = VentaDetalleFormSet()
        self.preparar_formset(formset)

        return render(
            request,
            self.template_name,
            {
                "form": form,
                "formset": formset,
                "titulo": "Nueva venta",
            }
        )

    @transaction.atomic
    def post(self, request):
        form = VentaForm(request.POST)
        form.fields["sucursal"].queryset = self.get_sucursales_usuario()
        formset = VentaDetalleFormSet(request.POST)
        self.preparar_formset(formset)

        if form.is_valid() and formset.is_valid():
            sucursal = form.cleaned_data["sucursal"]
            variantes_ajenas = [
                f.cleaned_data["variante"] for f in formset.forms
                if f.cleaned_data and f.cleaned_data.get("variante")
                and f.cleaned_data["variante"].producto.empresa_id != sucursal.empresa_id
            ]
            deshabilitadas_ids = set(
                VarianteSucursalDeshabilitada.objects.filter(
                    sucursal=sucursal
                ).values_list("variante_id", flat=True)
            )
            if variantes_ajenas:
                form.add_error(None, "Todas las variantes deben pertenecer a la empresa de la sucursal.")
            variantes_no_disponibles = [
                f"{detalle_form.cleaned_data['variante'].producto.nombre} - {detalle_form.cleaned_data['variante'].nombre}"
                for detalle_form in formset.forms
                if detalle_form.cleaned_data
                and not detalle_form.cleaned_data.get("DELETE", False)
                and detalle_form.cleaned_data.get("variante")
                and detalle_form.cleaned_data["variante"].pk in deshabilitadas_ids
            ]
            if variantes_ajenas:
                pass
            elif variantes_no_disponibles:
                form.add_error(
                    None,
                    "No se puede registrar la venta porque las siguientes variantes no están disponibles en la sucursal: "
                    + ", ".join(variantes_no_disponibles)
                    + ".",
                )
            else:
                venta = form.save(commit=False)
                venta.usuario = request.user
                venta.estado = Venta.EstadoVenta.CONFIRMADA
                venta.subtotal = Decimal("0.00")
                venta.total = Decimal("0.00")
                venta.save()

                formset.instance = venta
                detalles = formset.save()

                venta.recalcular_totales()

                messages.success(
                    request,
                    "La venta fue registrada correctamente."
                )

                return redirect(
                    "ventas:venta_detail",
                    pk=venta.pk
                )

        return render(
            request,
            self.template_name,
            {
                "form": form,
                "formset": formset,
                "titulo": "Nueva venta",
            }
        )


class VentaUpdateView(VentaCatalogoEmpresaMixin, SucursalPermissionMixin, LoginRequiredMixin, View):
    template_name = "ventas/venta_form.html"

    def get_object(self):
        return get_object_or_404(
            Venta.objects.filter(
                sucursal__in=self.get_sucursales_usuario()
            ),
            pk=self.kwargs["pk"]
        )

    def get(self, request, pk):
        venta = self.get_object()

        if venta.estado == Venta.EstadoVenta.ANULADA:
            messages.error(request, "No puedes editar una venta anulada.")
            return redirect("ventas:venta_detail", pk=venta.pk)

        form = VentaForm(instance=venta)
        form.fields["sucursal"].queryset = self.get_sucursales_usuario()
        formset = VentaDetalleFormSet(instance=venta)
        self.preparar_formset(formset)

        return render(
            request,
            self.template_name,
            {
                "form": form,
                "formset": formset,
                "venta": venta,
                "titulo": "Editar venta",
            }
        )

    @transaction.atomic
    def post(self, request, pk):
        venta = self.get_object()

        if venta.estado == Venta.EstadoVenta.ANULADA:
            messages.error(request, "No puedes editar una venta anulada.")
            return redirect("ventas:venta_detail", pk=venta.pk)

        form = VentaForm(request.POST, instance=venta)
        form.fields["sucursal"].queryset = self.get_sucursales_usuario()
        formset = VentaDetalleFormSet(request.POST, instance=venta)
        self.preparar_formset(formset)

        if form.is_valid() and formset.is_valid():
            sucursal = form.cleaned_data["sucursal"]
            if any(
                f.cleaned_data and f.cleaned_data.get("variante")
                and f.cleaned_data["variante"].producto.empresa_id != sucursal.empresa_id
                for f in formset.forms
            ):
                form.add_error(None, "Todas las variantes deben pertenecer a la empresa de la sucursal.")
                return render(request, self.template_name, {"form": form, "formset": formset, "venta": venta, "titulo": "Editar venta"}, status=400)
            venta = form.save(commit=False)
            venta.save()

            formset.instance = venta
            formset.save()

            venta.recalcular_totales()

            messages.success(
                request,
                "La venta fue actualizada correctamente."
            )

            return redirect("ventas:venta_detail", pk=venta.pk)

        return render(
            request,
            self.template_name,
            {
                "form": form,
                "formset": formset,
                "venta": venta,
                "titulo": "Editar venta",
            }
        )


class VentaAnularView(
    LoginRequiredMixin,
    SucursalPermissionMixin,
    View,
):
    template_name = "ventas/venta_confirm_anular.html"

    def get_object(self):
        venta = get_object_or_404(
            Venta.objects.select_related("sucursal").filter(
                sucursal__in=self.get_sucursales_usuario()
            ),
            pk=self.kwargs["pk"],
        )
        if not usuario_puede_anular(self.request.user, sucursal=venta.sucursal):
            raise PermissionDenied(
                "No tienes permiso para anular ventas."
            )
        return venta

    def get(self, request, pk):
        venta = self.get_object()

        if venta.estado == Venta.EstadoVenta.ANULADA:
            messages.warning(
                request,
                "La venta ya se encuentra anulada."
            )
            return redirect(
                "ventas:venta_detail",
                pk=venta.pk,
            )

        return render(
            request,
            self.template_name,
            {"venta": venta},
        )

    def post(self, request, pk):
        venta = self.get_object()
        motivo = request.POST.get(
            "motivo_anulacion", ""
        )

        try:
            anular_venta(
                venta_id=venta.pk,
                usuario=request.user,
                motivo=motivo,
                sucursales_autorizadas=(
                    self.get_sucursales_usuario()
                ),
            )

        except ValidationError as exc:
            messages.error(
                request,
                "; ".join(exc.messages),
            )

            return redirect(
                "ventas:venta_anular",
                pk=pk,
            )

        messages.success(
            request,
            "La venta fue anulada correctamente."
        )

        return redirect(
            "ventas:pos_transacciones"
        )


class VentaSolicitarAnulacionView(
    LoginRequiredMixin,
    SucursalPermissionMixin,
    View,
):
    template_name = "ventas/venta_solicitar_anulacion.html"

    def get_object(self):
        return get_object_or_404(
            Venta.objects.select_related("sucursal").filter(
                sucursal__in=self.get_sucursales_usuario()
            ),
            pk=self.kwargs["pk"],
        )

    def get(self, request, pk):
        venta = self.get_object()
        if venta.estado == Venta.EstadoVenta.ANULADA:
            messages.warning(request, "La venta ya se encuentra anulada.")
            return redirect("ventas:pos_transacciones")
        if SolicitudAnulacionVenta.objects.filter(
            venta=venta,
            estado=SolicitudAnulacionVenta.Estado.PENDIENTE,
        ).exists():
            messages.info(request, "Ya existe una solicitud pendiente de anulación para esta venta.")
            return redirect("ventas:pos_transacciones")
        return render(request, self.template_name, {"venta": venta})

    def post(self, request, pk):
        motivo = request.POST.get("motivo", "")
        try:
            solicitar_anulacion_venta(
                venta_id=pk,
                usuario=request.user,
                motivo=motivo,
                sucursales_autorizadas=self.get_sucursales_usuario(),
            )
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
            return redirect("ventas:venta_solicitar_anulacion", pk=pk)

        messages.success(
            request,
            "Solicitud de anulación enviada. Un administrador la revisará antes de anular la venta.",
        )
        return redirect("ventas:pos_transacciones")


class SolicitudAnulacionResolverView(
    LoginRequiredMixin,
    SucursalPermissionMixin,
    View,
):
    http_method_names = ["post"]

    def post(self, request, pk):
        accion = request.POST.get("accion", "")
        if accion not in ("aprobar", "rechazar"):
            messages.error(request, "Acción inválida.")
            return redirect("ventas:venta_list")
        observacion = request.POST.get("observacion", "")
        try:
            solicitud = resolver_solicitud_anulacion(
                solicitud_id=pk,
                usuario=request.user,
                aprobar=(accion == "aprobar"),
                observacion=observacion,
                sucursales_autorizadas=self.get_sucursales_usuario(),
            )
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
            return redirect("ventas:venta_list")

        if solicitud.estado == SolicitudAnulacionVenta.Estado.APROBADA:
            messages.success(request, f"Solicitud aprobada: venta #{solicitud.venta_id} anulada correctamente.")
        else:
            messages.success(request, f"Solicitud rechazada para la venta #{solicitud.venta_id}.")
        return redirect("ventas:venta_list")









####


class POSCalculoMixin: 

    
    def calcular_totales_pos(self, pos_data, *, validar_disponibilidad_sucursal=True):

        from apps.promociones.services import (
            calcular_promociones_carrito,
        )

        cantidades_carrito = {}
        items_calculados = []

        subtotal = Decimal("0.00")

        # ==========================================
        # VALIDAR SUCURSAL
        # ==========================================

        sucursal_id = pos_data.get("sucursal_id")

        sucursal = (
            self.get_sucursales_usuario()
            .filter(
                id=sucursal_id,
                activa=True,
            )
            .first()
        )

        if sucursal is None:
            raise PermissionDenied(
                "La sucursal de esta venta no está disponible."
            )

        filtro_empresa = (
            {"producto__empresa_id": sucursal.empresa_id}
            if sucursal.empresa_id is not None
            else {"producto__empresa__isnull": True}
        )

        deshabilitadas_ids = (
            set(
                VarianteSucursalDeshabilitada.objects.filter(
                    sucursal=sucursal
                ).values_list("variante_id", flat=True)
            )
            if validar_disponibilidad_sucursal
            else set()
        )

        # ==========================================
        # LEER PRODUCTOS (CARGA EN LOTE SIN N+1)
        # ==========================================

        items_entrada = pos_data.get("items", [])
        variante_ids = {
            item["variante_id"]
            for item in items_entrada
            if isinstance(item, dict) and item.get("variante_id") is not None
        }
        variantes_por_id = {
            variante.pk: variante
            for variante in VarianteProducto.objects.select_related(
                "producto"
            ).filter(
                pk__in=variante_ids,
                activo=True,
                producto__activo=True,
                producto__tipo__in=["terminado", "ambos"],
                **filtro_empresa,
            )
        }
        modificadores_por_variante = (
            obtener_modificadores_disponibles_por_variantes(
                variantes_por_id.keys()
            )
        )

        for item in items_entrada:

            variante = variantes_por_id.get(item["variante_id"])
            if variante is None:
                raise Http404("Variante no disponible.")

            if validar_disponibilidad_sucursal and variante.id in deshabilitadas_ids:
                raise ValidationError(
                    f"La variante «{variante.producto.nombre} - {variante.nombre}» no está disponible en esta sucursal."
                )

            try:
                cantidad = Decimal(str(item["cantidad"]))
            except (InvalidOperation, TypeError, ValueError):
                raise ValidationError(
                    "La cantidad del producto no es válida."
                )

            if not cantidad.is_finite() or cantidad <= 0:
                raise ValidationError(
                    "La cantidad debe ser mayor que cero."
                )

            if cantidad > Decimal("99999999.99"):
                raise ValidationError(
                    "La cantidad supera el máximo permitido."
                )

            if cantidad != cantidad.quantize(Decimal("0.01")):
                raise ValidationError(
                    "La cantidad admite como máximo dos decimales."
                )

            # ==========================================
            # VALIDAR MODIFICADORES
            # ==========================================

            modificadores_ids = item.get(
                "modificadores_ids",
                [],
            )

            configuraciones = validar_modificadores(
                variante.id,
                modificadores_ids,
                disponibles=modificadores_por_variante.get(variante.id, []),
            )

            # ==========================================
            # CALCULAR PRECIO DE LOS EXTRAS
            # ==========================================

            precio_base = variante.precio_venta

            precio_extras = sum(
                (
                    config.precio_extra
                    for config in configuraciones
                ),
                Decimal("0.00"),
            )

            precio_unitario = (
                precio_base + precio_extras
            )

            subtotal_item = (
                cantidad * precio_unitario
            ).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP,
            )

            subtotal += subtotal_item

            # ==========================================
            # ACUMULAR CANTIDADES PARA PROMOCIONES
            # ==========================================

            cantidades_carrito[variante.id] = (
                cantidades_carrito.get(
                    variante.id,
                    Decimal("0.00"),
                )
                + cantidad
            )

            # ==========================================
            # PREPARAR MODIFICADORES HISTÓRICOS
            # ==========================================

            modificadores_calculados = []

            for config in configuraciones:

                modificador = config.modificador

                modificadores_calculados.append({

                    "modificador": modificador,

                    "nombre": modificador.nombre,

                    "insumo": modificador.insumo,

                    "cantidad_consumida": (
                        config.cantidad * cantidad
                    ),

                    "precio_extra": config.precio_extra,

                })

            # ==========================================
            # PREPARAR DETALLE
            # ==========================================

            items_calculados.append({

                "variante": variante,

                "variante_id": variante.id,

                "producto_nombre": variante.producto.nombre,

                "variante_nombre": variante.nombre,

                "cantidad": cantidad,

                "precio_base": precio_base,

                "precio_extras": precio_extras,

                "precio_unitario": precio_unitario,

                "subtotal": subtotal_item,

                "modificadores": modificadores_calculados,

            })

        if not items_calculados:
            raise ValidationError(
                "No hay productos en el carrito."
            )

        # ==========================================
        # CALCULAR PROMOCIONES
        # ==========================================

        resultado_promociones = calcular_promociones_carrito(
            cantidades_carrito=cantidades_carrito,
            fecha=pos_data.get("fecha") or timezone.localdate(),
            sucursal=sucursal,
        )

        descuento = resultado_promociones["descuento_total"]

        if descuento < 0 or descuento > subtotal:
            raise ValidationError(
                "El descuento calculado no es válido."
            )

        total = subtotal - descuento

        return {

            "items": items_calculados,

            "cantidades_carrito": cantidades_carrito,

            "subtotal": subtotal,

            "descuento": descuento,

            "total": total,

            "promociones": resultado_promociones["promociones"],

        }

    # ==========================================================





############- POS - PUNTO DE VENTA - #############


class POSNuevaVentaView(
    LoginRequiredMixin,
    SucursalPermissionMixin,
    SucursalActivaMixin,
    POSCalculoMixin,
    View,
):

    template_name = "ventas/pos/nueva_venta.html"

    def get_variantes(self):
        qs = (
            VarianteProducto.objects
            .filter(
                activo=True,
                producto__activo=True,
                producto__registrar_venta_diaria=True,
                producto__tipo__in=["terminado", "ambos"],
            )
            .exclude(
                sucursales_deshabilitadas__sucursal=self.request.sucursal_activa
            )
            .select_related("producto")
            .order_by("nombre")
        )
        empresa_id = self.request.sucursal_activa.empresa_id
        if empresa_id is not None:
            qs = qs.filter(producto__empresa_id=empresa_id)
        else:
            qs = qs.filter(producto__empresa__isnull=True)
        return qs

    def get_productos(self):

        modificadores = (
            VarianteModificador.objects
            .filter(
                activo=True,
                modificador__activo=True,
                modificador__grupo__activo=True,
            )
            .filter(
                Q(modificador__insumo__isnull=True)
                | Q(
                    modificador__insumo__activo=True,
                    modificador__insumo__producto__activo=True,
                )
            )
            .select_related(
                "modificador",
                "modificador__grupo",
                "modificador__insumo",
            )
            .order_by(
                "modificador__grupo__nombre",
                "modificador__nombre",
            )
        )
        empresa_id = self.request.sucursal_activa.empresa_id
        if empresa_id is not None:
            modificadores = modificadores.filter(
                Q(modificador__insumo__isnull=True)
                | Q(modificador__insumo__producto__empresa_id=empresa_id)
            )
        else:
            modificadores = modificadores.filter(
                Q(modificador__insumo__isnull=True)
                | Q(modificador__insumo__producto__empresa__isnull=True)
            )

        variantes_disponibles = self.get_variantes()

        variantes_activas = (
            variantes_disponibles
            .prefetch_related(
                Prefetch(
                    "receta__detalles",
                    queryset=RecetaDetalle.objects.select_related("insumo__producto__categoria"),
                ),
                Prefetch(
                    "modificadores_disponibles",
                    queryset=modificadores,
                    to_attr="modificadores_pos",
                )
            )
        )

        productos = (
            Producto.objects
            .filter(
                activo=True,
                registrar_venta_diaria=True,
                tipo__in=["terminado", "ambos"],
                id__in=variantes_disponibles.values("producto_id"),
            )
            .prefetch_related(
                Prefetch(
                    "variantes_producto",
                    queryset=variantes_activas,
                    to_attr="variantes_pos",
                )
            )
            .order_by("nombre")
        )
        if empresa_id is not None:
            productos = productos.filter(empresa_id=empresa_id)
        else:
            productos = productos.filter(empresa__isnull=True)

        return productos

    # ==========================================
    # CONSTRUIR CATÁLOGO PARA JAVASCRIPT
    # ==========================================

    def etiqueta_existencia_variante(self, existencias, variante_id):
        fila = existencias.get(variante_id)
        if fila is None:
            return None
        return formatear_existencia(fila["cantidad_teorica"], fila["variante"].unidad_medida)

    def etiqueta_existencia_producto(self, producto, variantes, existencias):
        if not producto.controlar_inventario or not variantes:
            return None
        if len(variantes) == 1:
            return variantes[0]["existencia"]

        filas = [existencias.get(variante["id"]) for variante in variantes]
        if any(fila is None for fila in filas):
            return "Ver existencias"
        cantidades = [fila["cantidad_teorica"] for fila in filas]
        if all(cantidad is None for cantidad in cantidades):
            return "Sin inventario inicial"
        unidades = {fila["variante"].unidad_medida for fila in filas}
        if len(unidades) != 1 or any(cantidad is None for cantidad in cantidades):
            return "Ver existencias"
        return formatear_existencia(sum(cantidades), unidades.pop())

    def construir_catalogo_pos(self, productos, existencias):

        catalogo = {}

        for producto in productos:

            variantes = []
            envases_tarjeta = {}

            for variante in producto.variantes_pos:

                grupos = {}
                insumos_receta = []
                receta = getattr(variante, "receta", None)
                if receta is not None and receta.activa:
                    for detalle in receta.detalles.all():
                        insumo = detalle.insumo
                        categoria = insumo.producto.categoria
                        if categoria is None or categoria.nombre.casefold() != "envases y desechables":
                            continue
                        fila = existencias.get(insumo.pk)
                        cantidad = fila["cantidad_teorica"] if fila is not None else None
                        existencia_insumo = (
                            formatear_existencia(cantidad, insumo.unidad_medida)
                            if cantidad is not None else f"No disponible ({insumo.get_unidad_medida_display()})"
                        )
                        insumos_receta.append({
                            "nombre": f"{insumo.producto.nombre} · {insumo.nombre}",
                            "existencia": existencia_insumo,
                        })
                        if not producto.controlar_inventario and insumo.pk not in envases_tarjeta:
                            envases_tarjeta[insumo.pk] = f"{insumo.nombre}: {existencia_insumo}"

                for config in variante.modificadores_pos:

                    modificador = config.modificador
                    grupo = modificador.grupo

                    if grupo.id not in grupos:

                        grupos[grupo.id] = {
                            "id": grupo.id,
                            "nombre": grupo.nombre,
                            "minimo": grupo.minimo_selecciones,
                            "maximo": grupo.maximo_selecciones,
                            "opciones": [],
                        }

                    grupos[grupo.id]["opciones"].append({

                        "id": modificador.id,

                        "nombre": modificador.nombre,

                        "existencia_insumo": self.etiqueta_existencia_variante(existencias, modificador.insumo_id),

                        "precio_extra": str(
                            config.precio_extra
                        ),

                        "imagen": (
                            config.imagen.url
                            if config.imagen
                            else ""
                        ),

                    })

                variantes.append({

                    "id": variante.id,

                    "nombre": variante.nombre,

                    "precio": str(variante.precio_venta),

                    "imagen": variante.imagen_pos_url,

                    "existencia": self.etiqueta_existencia_variante(existencias, variante.pk),
                    "insumos_receta": insumos_receta,

                    "grupos": list(grupos.values()),

                })

            catalogo[str(producto.id)] = {

                "nombre": producto.nombre,

                "variantes": variantes,

                "existencia": self.etiqueta_existencia_producto(producto, variantes, existencias),
                "envases_tarjeta": list(envases_tarjeta.values()),

            }

        return catalogo

    # ==========================================
    # GET
    # ==========================================

    def get(self, request):

        productos = list(self.get_productos())
        existencias = existencias_actuales_por_variante(request.sucursal_activa)
        catalogo = self.construir_catalogo_pos(productos, existencias)
        promociones_pos = []
        for promo in Promocion.objects.filter(
            activa=True,
            detalles__producto__empresa_id=request.sucursal_activa.empresa_id,
        ).distinct().prefetch_related(
            "detalles__variantes_elegibles", "detalles__sucursales",
            "detalles__producto__variantes_producto",
        ).order_by("id"):
            detalles = []
            for detalle in promo.detalles.all():
                if not detalle.producto:
                    continue
                if detalle.producto.empresa_id != request.sucursal_activa.empresa_id:
                    continue
                sucursales = [s.pk for s in detalle.sucursales.all()]
                if (promo.tipo == Promocion.Tipo.COMPRA_LLEVA and sucursales
                        and request.sucursal_activa.pk not in sucursales):
                    continue
                variantes = (
                    detalle.producto.variantes_producto.all()
                    if detalle.cualquier_variante else detalle.variantes_elegibles.all()
                )
                detalles.append({
                    "cantidad": detalle.cantidad,
                    "variantes": [v.pk for v in variantes if v.activo],
                })
            if not detalles:
                continue
            promociones_pos.append({
                "nombre": promo.nombre, "tipo": promo.tipo,
                "fecha_inicio": promo.fecha_inicio.isoformat() if promo.fecha_inicio else None,
                "fecha_fin": promo.fecha_fin.isoformat() if promo.fecha_fin else None,
                "dias": [getattr(promo, dia) for dia in (
                    "lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo",
                )],
                "precio_grupo": str(promo.precio_grupo or 0),
                "descuento_total": str(promo.descuento_total or 0),
                "descuento_por_unidad": str(promo.descuento_por_unidad or 0),
                "cantidad_compra": promo.cantidad_compra,
                "cantidad_lleva": promo.cantidad_lleva,
                "detalles": detalles,
            })
        por_preparar = []
        for variante in self.get_variantes().filter(
            producto__controlar_inventario=True,
            stock_minimo_preparacion__isnull=False,
        ):
            fila = existencias.get(variante.pk)
            if fila is None or fila["cantidad_teorica"] is None:
                continue
            cantidad = fila["cantidad_teorica"]
            if cantidad < variante.stock_minimo_preparacion:
                por_preparar.append({
                    "nombre": f"{variante.producto.nombre} · {variante.nombre}",
                    "existencia": formatear_existencia(cantidad, variante.unidad_medida),
                    "stock_minimo_preparacion": formatear_existencia(
                        variante.stock_minimo_preparacion, variante.unidad_medida,
                    ),
                })
        if por_preparar:
            ahora = timezone.localtime()
            periodo = "manana" if ahora.hour < 12 else "tarde"
            clave_aviso = (
                f"aviso_preparacion_{request.user.pk}_{request.sucursal_activa.pk}"
            )
            valor_aviso = f"{ahora.date().isoformat()}_{periodo}"
            if request.session.get(clave_aviso) == valor_aviso:
                por_preparar = []
            else:
                request.session[clave_aviso] = valor_aviso

        respuesta = render(
            request,
            self.template_name,
            {
                "tarjetas_pos": [
                    (
                        producto,
                        catalogo[str(producto.pk)]["existencia"],
                        catalogo[str(producto.pk)]["envases_tarjeta"],
                    )
                    for producto in productos
                ],
                "catalogo_pos": catalogo,
                "promociones_pos": promociones_pos,
                "pos_usuario_id": request.user.pk,
                "pos_empresa_id": request.sucursal_activa.empresa_id or "",
                "pos_manifest_url": reverse("ventas:pos_manifest"),
                "por_preparar": por_preparar,
                "sucursal_activa": request.sucursal_activa,
                "pos_seccion": "venta",
            }
        )
        respuesta["Cache-Control"] = "private, no-store"
        return respuesta



    # ==========================================
    # LEER Y VALIDAR CARRITO
    # ==========================================

    def obtener_carrito(self, request):

        try:

            items = json.loads(
                request.POST.get("items_json", "[]")
            )

        except (json.JSONDecodeError, TypeError):

            raise ValidationError(
                "No se pudo interpretar el carrito."
            )

        if not isinstance(items, list) or not items:

            raise ValidationError(
                "Debes capturar al menos un producto."
            )

        if len(items) > 200:

            raise ValidationError(
                "El carrito supera el límite de líneas."
            )

        variantes_validas = set(
            self.get_variantes().values_list(
                "id",
                flat=True,
            )
        )

        items_validados = []

        for item in items:

            if not isinstance(item, dict):

                raise ValidationError(
                    "El formato del producto no es válido."
                )

            variante_id = item.get("variante_id")

            if (
                type(variante_id) is not int
                or variante_id not in variantes_validas
            ):

                raise ValidationError(
                    "Uno de los productos no está disponible."
                )

            modificadores_ids = item.get(
                "modificadores_ids",
                [],
            )

            if not isinstance(modificadores_ids, list):

                raise ValidationError(
                    "Los modificadores no son válidos."
                )

            items_validados.append({

                "variante_id": variante_id,

                "cantidad": str(
                    item.get("cantidad", "")
                ),

                "modificadores_ids": modificadores_ids,

            })

        return items_validados

    # ==========================================
    # SERIALIZAR PROMOCIONES
    # ==========================================

    def serializar_promociones(self, promociones):

        return [
            {
                "nombre": promo["nombre"],

                "cantidad_aplicaciones": str(
                    promo["cantidad_aplicaciones"]
                ),

                "descuento_por_aplicacion": str(
                    promo["descuento_por_aplicacion"]
                ),

                "descuento": str(
                    promo["descuento"]
                ),
            }
            for promo in promociones
        ]

    # ==========================================
    # POST
    # ==========================================

    def post(self, request):

        sucursal = request.sucursal_activa

        es_calculo = (
            request.POST.get("accion") == "calcular"
        )

        try:

            sucursal_del_carrito = request.POST.get("sucursal_id")
            if sucursal_del_carrito is not None and sucursal_del_carrito != str(sucursal.pk):
                raise ValidationError("La sucursal cambió. Abre una nueva venta para continuar.")

            items = self.obtener_carrito(request)

            pos_data = {

                "sucursal_id": sucursal.id,

                "sucursal_nombre": sucursal.nombre,

                "items": items,

            }

            calculo = self.calcular_totales_pos(
                pos_data
            )

        except (ValidationError, Http404) as exc:

            mensaje = (
                " ".join(exc.messages)
                if isinstance(exc, ValidationError)
                else "Uno de los productos no está disponible."
            )

            if es_calculo:

                return JsonResponse(
                    {"error": mensaje},
                    status=400,
                )

            messages.error(request, mensaje)

            return redirect(
                "ventas:pos_nueva_venta"
            )

        # ==========================================
        # VISTA PREVIA DE PROMOCIONES
        # ==========================================

        if es_calculo:

            return JsonResponse({

                "subtotal": str(calculo["subtotal"]),

                "descuento": str(calculo["descuento"]),

                "total": str(calculo["total"]),

                "promociones": self.serializar_promociones(
                    calculo["promociones"]
                ),

            })

        # ==========================================
        # GUARDAR VENTA TEMPORAL
        # ==========================================

        items_sesion = []

        for item in calculo["items"]:

            items_sesion.append({

                "variante_id": item["variante_id"],

                "producto_nombre": item["producto_nombre"],

                "variante_nombre": item["variante_nombre"],

                "cantidad": str(item["cantidad"]),

                "precio_unitario": str(
                    item["precio_unitario"]
                ),

                "subtotal": str(item["subtotal"]),

                "modificadores_ids": [
                    m["modificador"].id
                    for m in item["modificadores"]
                ],

            })

        request.session["pos_venta"] = {

            "operacion_uuid": str(uuid4()),

            "sucursal_id": sucursal.id,

            "sucursal_nombre": sucursal.nombre,

            "items": items_sesion,

            "subtotal": str(calculo["subtotal"]),

            "descuento": str(calculo["descuento"]),

            "total": str(calculo["total"]),

        }

        request.session.modified = True

        return redirect(
            "ventas:pos_cobro"
        )



class POSCobroView(
    LoginRequiredMixin,
    SucursalPermissionMixin,
    POSCalculoMixin,
    View
):
    template_name = "ventas/pos/cobro.html"

    def get_pos_data(self, request):
        return request.session.get("pos_venta")

    @staticmethod
    def _parsear_uuid(valor):
        if not isinstance(valor, str):
            return None
        texto = valor.strip()
        if not texto:
            return None
        try:
            identificador = UUID(texto)
        except (ValueError, TypeError, AttributeError):
            return None
        if str(identificador) != texto:
            return None
        return identificador

    @staticmethod
    def _es_peticion_ajax(request):
        return (
            request.headers.get("X-Requested-With") == "XMLHttpRequest"
            or "application/json" in request.headers.get("Accept", "")
        )

    def _asegurar_operacion_uuid(self, request, pos_data):
        identificador = self._parsear_uuid(pos_data.get("operacion_uuid"))
        if identificador is None:
            identificador = uuid4()
            pos_data = dict(pos_data)
            pos_data["operacion_uuid"] = str(identificador)
            request.session["pos_venta"] = pos_data
            request.session.modified = True
        return str(identificador)

    def _contexto_cobro(self, pos_data, calculo, form, operacion_uuid):
        return {
            "pos_data": pos_data,
            "items": calculo["items"],
            "subtotal": calculo["subtotal"],
            "descuento": calculo["descuento"],
            "total": calculo["total"],
            "promociones": calculo["promociones"],
            "form": form,
            "operacion_uuid": operacion_uuid,
        }

    @staticmethod
    def _primer_error_form(form):
        for errores in form.errors.values():
            if errores:
                return str(errores[0])
        return "Los datos del cobro no son válidos."

    def _responder_exito_cobro(self, venta, *, es_ajax):
        redirect_url = reverse(
            "ventas:pos_exito",
            kwargs={"venta_id": venta.id},
        )
        if es_ajax:
            return JsonResponse({
                "ok": True,
                "venta_id": venta.id,
                "redirect_url": redirect_url,
            })
        return redirect(redirect_url)

    def _responder_error_cobro(
        self,
        request,
        mensaje,
        *,
        status,
        es_ajax,
        redirect_url=None,
        reintentable=False,
    ):
        if es_ajax:
            payload = {"error": mensaje, "reintentable": reintentable}
            if redirect_url:
                payload["redirect_url"] = redirect_url
            return JsonResponse(payload, status=status)
        if redirect_url:
            messages.error(request, mensaje)
            return redirect(redirect_url)
        return HttpResponse(
            mensaje,
            status=status,
            content_type="text/plain; charset=utf-8",
        )

    def _buscar_venta_por_uuid(self, identificador):
        return (
            Venta.objects
            .select_related("sucursal", "usuario")
            .prefetch_related("detalles__modificadores")
            .filter(offline_uuid=identificador)
            .first()
        )

    def _buscar_venta_tras_conflicto(self, identificador, *, reintentar_bloqueo=False):
        intentos = 6 if reintentar_bloqueo else 1
        for intento in range(intentos):
            try:
                existente = self._buscar_venta_por_uuid(identificador)
            except OperationalError:
                if intento == intentos - 1:
                    raise
                time.sleep(0.05)
                continue
            if existente is not None or intento == intentos - 1:
                return existente
            time.sleep(0.05)
        return None

    def _limpiar_sesion_pos(self, request):
        request.session.pop("pos_venta", None)
        request.session.pop("pos_pago", None)
        request.session.modified = True

    def _venta_coincide_con_operacion(self, request, venta, pos_data):
        if venta.estado != Venta.EstadoVenta.CONFIRMADA:
            return False
        if (venta.observaciones or "").startswith("Venta POS sin conexión"):
            return False
        if venta.usuario_id != request.user.pk:
            return False
        if not self.get_sucursales_usuario().filter(
            pk=venta.sucursal_id,
            activa=True,
        ).exists():
            return False

        sucursal_activa_id = request.session.get("sucursal_activa_id")
        if sucursal_activa_id is not None:
            if str(sucursal_activa_id) != str(venta.sucursal_id):
                return False
        elif pos_data is None:
            return False

        form = POSCobroForm(request.POST, total=venta.total)
        if not form.is_valid():
            return False

        forma_pago = form.cleaned_data["forma_pago"]
        if forma_pago != venta.metodo_pago:
            return False

        monto_recibido = form.cleaned_data.get("monto_recibido")
        if forma_pago == Venta.MetodoPago.EFECTIVO:
            if monto_recibido is None or monto_recibido != venta.monto_recibido:
                return False
        else:
            if (monto_recibido or Decimal("0.00")) != Decimal("0.00"):
                return False
            if venta.monto_recibido != Decimal("0.00"):
                return False

        if pos_data is not None:
            operacion_sesion = pos_data.get("operacion_uuid")
            if operacion_sesion is not None and str(operacion_sesion) != str(venta.offline_uuid):
                return False
            if str(pos_data.get("sucursal_id")) != str(venta.sucursal_id):
                return False
            try:
                recibidos = sorted(
                    (
                        int(item["variante_id"]),
                        Decimal(str(item["cantidad"])),
                        tuple(sorted(int(m) for m in item.get("modificadores_ids", []))),
                    )
                    for item in pos_data.get("items", [])
                )
                guardados = sorted(
                    (
                        detalle.variante_id,
                        detalle.cantidad,
                        tuple(
                            sorted(
                                detalle.modificadores.values_list("modificador_id", flat=True)
                            )
                        ),
                    )
                    for detalle in venta.detalles.all()
                )
                if recibidos != guardados:
                    return False
                for campo in ("subtotal", "descuento", "total"):
                    if campo in pos_data and Decimal(str(pos_data[campo])) != getattr(venta, campo):
                        return False
            except (KeyError, TypeError, ValueError, InvalidOperation):
                return False

        return True

    def _responder_venta_existente(self, request, venta, *, pos_data, es_ajax):
        if not self._venta_coincide_con_operacion(request, venta, pos_data):
            return self._responder_error_cobro(
                request,
                "El identificador de cobro ya pertenece a otra operación o los datos no coinciden.",
                status=409,
                es_ajax=es_ajax,
                reintentable=False,
            )

        if pos_data is None or pos_data.get("operacion_uuid") in (None, str(venta.offline_uuid)):
            self._limpiar_sesion_pos(request)

        return self._responder_exito_cobro(venta, es_ajax=es_ajax)

    def _registrar_venta_online(
        self,
        *,
        request,
        sucursal,
        identificador,
        calculo,
        forma_pago,
        monto_recibido,
    ):
        # Reutiliza Venta.offline_uuid como clave única de idempotencia
        # para cobros POS (online y offline) sin alterar registros históricos.
        venta = Venta.objects.create(
            offline_uuid=identificador,
            sucursal=sucursal,
            usuario=request.user,
            fecha_hora=timezone.now(),
            estado=Venta.EstadoVenta.CONFIRMADA,
            metodo_pago=forma_pago,
            subtotal=Decimal("0.00"),
            descuento=Decimal("0.00"),
            total=Decimal("0.00"),
            efectivo=Decimal("0.00"),
            tarjeta=Decimal("0.00"),
            monto_recibido=Decimal("0.00"),
            cambio=Decimal("0.00"),
            observaciones=f"Forma de pago: {forma_pago}",
        )

        for item in calculo["items"]:
            detalle = VentaDetalle.objects.create(
                venta=venta,
                variante=item["variante"],
                producto_nombre=item["producto_nombre"],
                variante_nombre=item["variante_nombre"],
                cantidad=item["cantidad"],
                precio_unitario=item["precio_unitario"],
            )

            for modificador in item["modificadores"]:
                registro = VentaDetalleModificador(
                    venta_detalle=detalle,
                    modificador=modificador["modificador"],
                    nombre=modificador["nombre"],
                    insumo=modificador["insumo"],
                    cantidad_consumida=modificador["cantidad_consumida"],
                    precio_extra=modificador["precio_extra"],
                )
                registro.full_clean()
                registro.save()

        aplicar_promociones_venta(venta)
        venta.refresh_from_db()

        if (
            venta.subtotal != calculo["subtotal"]
            or venta.descuento != calculo["descuento"]
            or venta.total != calculo["total"]
        ):
            raise ValidationError(
                "Los importes de la venta cambiaron. "
                "Vuelve a revisar el carrito antes de cobrar."
            )

        total_final = venta.total

        if forma_pago == Venta.MetodoPago.EFECTIVO:
            if monto_recibido < total_final:
                raise ValidationError(
                    "El monto recibido es menor al total definitivo."
                )
            venta.efectivo = total_final
            venta.tarjeta = Decimal("0.00")
            venta.monto_recibido = monto_recibido
            venta.cambio = monto_recibido - total_final
        elif forma_pago == Venta.MetodoPago.TARJETA:
            venta.efectivo = Decimal("0.00")
            venta.tarjeta = total_final
            venta.monto_recibido = Decimal("0.00")
            venta.cambio = Decimal("0.00")
        else:
            venta.efectivo = Decimal("0.00")
            venta.tarjeta = Decimal("0.00")
            venta.monto_recibido = Decimal("0.00")
            venta.cambio = Decimal("0.00")

        venta.full_clean(validate_unique=False, validate_constraints=False)
        venta.save(
            update_fields=[
                "efectivo",
                "tarjeta",
                "monto_recibido",
                "cambio",
                "updated_at",
            ]
        )
        return venta

    # ==========================================================
    # GET
    # ==========================================================

    def get(self, request):

        pos_data = self.get_pos_data(
            request
        )

        if not pos_data:

            messages.error(
                request,
                "No hay una venta en proceso."
            )

            return redirect(
                "ventas:pos_nueva_venta"
            )

        # ==========================================
        # RECALCULAR TOTAL REAL
        # ==========================================

        try:

            calculo = self.calcular_totales_pos(pos_data)

        except ValidationError as exc:

            request.session.pop("pos_venta", None)
            request.session.modified = True

            messages.error(
                request,
                " ".join(exc.messages),
            )

            return redirect(
                "ventas:pos_nueva_venta"
            )

        operacion_uuid = self._asegurar_operacion_uuid(request, pos_data)

        form = POSCobroForm(
            total=calculo["total"]
        )

        return render(
            request,
            self.template_name,
            self._contexto_cobro(pos_data, calculo, form, operacion_uuid),
        )

    # ==========================================================
    # POST
    # ==========================================================

    def post(self, request):
        es_ajax = self._es_peticion_ajax(request)
        pos_data = self.get_pos_data(request)

        raw_uuid_post = request.POST.get("operacion_uuid")
        if raw_uuid_post is not None and str(raw_uuid_post).strip() != "":
            identificador = self._parsear_uuid(raw_uuid_post)
            if identificador is None:
                return self._responder_error_cobro(
                    request,
                    "El identificador de la operación de cobro no es válido.",
                    status=400,
                    es_ajax=es_ajax,
                )
        elif pos_data:
            identificador = self._parsear_uuid(
                self._asegurar_operacion_uuid(request, pos_data)
            )
        else:
            identificador = None

        if identificador is not None:
            existente = self._buscar_venta_por_uuid(identificador)
            if existente is not None:
                return self._responder_venta_existente(
                    request,
                    existente,
                    pos_data=pos_data,
                    es_ajax=es_ajax,
                )

        if not pos_data:
            return self._responder_error_cobro(
                request,
                "No hay una venta en proceso.",
                status=400,
                es_ajax=es_ajax,
                redirect_url=reverse("ventas:pos_nueva_venta"),
            )

        operacion_sesion = pos_data.get("operacion_uuid")
        if operacion_sesion is not None and str(operacion_sesion) != str(identificador):
            return self._responder_error_cobro(
                request,
                "El identificador de cobro no coincide con el carrito activo.",
                status=409,
                es_ajax=es_ajax,
            )

        try:
            calculo = self.calcular_totales_pos(pos_data)
        except ValidationError as exc:
            request.session.pop("pos_venta", None)
            request.session.modified = True
            return self._responder_error_cobro(
                request,
                " ".join(exc.messages),
                status=400,
                es_ajax=es_ajax,
                redirect_url=reverse("ventas:pos_nueva_venta"),
            )

        total = calculo["total"]
        form = POSCobroForm(request.POST, total=total)

        if not form.is_valid():
            if es_ajax:
                return self._responder_error_cobro(
                    request,
                    self._primer_error_form(form),
                    status=400,
                    es_ajax=True,
                    reintentable=True,
                )
            return render(
                request,
                self.template_name,
                self._contexto_cobro(pos_data, calculo, form, str(identificador)),
            )

        forma_pago = form.cleaned_data["forma_pago"]
        monto_recibido = form.cleaned_data.get("monto_recibido") or Decimal("0.00")

        if forma_pago == Venta.MetodoPago.EFECTIVO:
            if monto_recibido < total:
                form.add_error(
                    "monto_recibido",
                    "El monto recibido es menor al total.",
                )
                if es_ajax:
                    return self._responder_error_cobro(
                        request,
                        "El monto recibido es menor al total.",
                        status=400,
                        es_ajax=True,
                        reintentable=True,
                    )
                return render(
                    request,
                    self.template_name,
                    self._contexto_cobro(pos_data, calculo, form, str(identificador)),
                )
        else:
            monto_recibido = Decimal("0.00")

        sucursal_id = pos_data.get("sucursal_id")
        sucursal = (
            self.get_sucursales_usuario()
            .filter(id=sucursal_id, activa=True)
            .first()
        )

        if not sucursal:
            return self._responder_error_cobro(
                request,
                "La sucursal de esta venta no está disponible.",
                status=400,
                es_ajax=es_ajax,
                redirect_url=reverse("ventas:pos_nueva_venta"),
            )

        try:
            with transaction.atomic():
                venta = self._registrar_venta_online(
                    request=request,
                    sucursal=sucursal,
                    identificador=identificador,
                    calculo=calculo,
                    forma_pago=forma_pago,
                    monto_recibido=monto_recibido,
                )
        except IntegrityError:
            existente = self._buscar_venta_tras_conflicto(
                identificador,
                reintentar_bloqueo=False,
            )
            if existente is not None:
                return self._responder_venta_existente(
                    request,
                    existente,
                    pos_data=pos_data,
                    es_ajax=es_ajax,
                )
            raise
        except OperationalError:
            existente = self._buscar_venta_tras_conflicto(
                identificador,
                reintentar_bloqueo=True,
            )
            if existente is not None:
                return self._responder_venta_existente(
                    request,
                    existente,
                    pos_data=pos_data,
                    es_ajax=es_ajax,
                )
            raise
        except ValidationError as exc:
            mensaje = " ".join(exc.messages)
            if es_ajax:
                return self._responder_error_cobro(
                    request,
                    mensaje,
                    status=400,
                    es_ajax=True,
                    reintentable=True,
                )
            messages.error(request, mensaje)
            return render(
                request,
                self.template_name,
                self._contexto_cobro(pos_data, calculo, form, str(identificador)),
                status=400,
            )

        self._limpiar_sesion_pos(request)
        return self._responder_exito_cobro(venta, es_ajax=es_ajax)


class POSVentaExitosaView(SucursalPermissionMixin, LoginRequiredMixin, View):
    template_name = "ventas/pos/exito.html"

    def get(self, request, venta_id):
        venta = get_object_or_404(
            Venta.objects.filter(
                sucursal__in=self.get_sucursales_usuario()
            ).select_related("sucursal", "usuario"),
            pk=venta_id
        )

        return render(
            request,
            self.template_name,
            {
                "venta": venta,
            }
        )



    
############ END POS - PUNTO DE VENTA - #############
###
###




class _TicketVentaBaseView(LoginRequiredMixin, SucursalPermissionMixin, View):
    def get_venta(self, venta_id):
        return get_object_or_404(
            Venta.objects.filter(sucursal__in=self.get_sucursales_usuario())
            .select_related("sucursal", "sucursal__empresa", "usuario")
            .prefetch_related("detalles__modificadores"),
            pk=venta_id,
        )


class POSTicketVentaView(_TicketVentaBaseView):
    template_name = "ventas/pos/ticket_venta.html"

    def get(self, request, venta_id):
        venta = self.get_venta(venta_id)
        ancho = "58" if request.GET.get("ancho") == "58" else "80"
        return render(request, self.template_name, {
            "venta": venta,
            "ticket": datos_ticket_venta(venta),
            "ancho": ancho,
        })


class POSTicketVentaJsonView(_TicketVentaBaseView):
    def get(self, request, venta_id):
        venta = self.get_venta(venta_id)
        return JsonResponse(datos_ticket_venta(venta))


class _TicketCorteBaseView(LoginRequiredMixin, SucursalPermissionMixin, View):
    def get_corte(self, corte_id):
        return get_object_or_404(
            CorteCaja.objects.filter(sucursal__in=self.get_sucursales_usuario())
            .select_related("sucursal", "sucursal__empresa", "responsable", "verificado_por"),
            pk=corte_id,
        )


class POSTicketCorteView(_TicketCorteBaseView):
    template_name = "ventas/pos/ticket_corte.html"

    def get(self, request, corte_id):
        corte = self.get_corte(corte_id)
        ancho = "58" if request.GET.get("ancho") == "58" else "80"
        return render(request, self.template_name, {
            "corte": corte,
            "ticket": datos_ticket_corte(corte),
            "ancho": ancho,
        })


class POSTicketCorteJsonView(_TicketCorteBaseView):
    def get(self, request, corte_id):
        corte = self.get_corte(corte_id)
        return JsonResponse(datos_ticket_corte(corte))


class POSAbrirCajonView(
    LoginRequiredMixin,
    SucursalActivaMixin,
    SucursalPermissionMixin,
    View,
):
    http_method_names = ["post"]

    def post(self, request):
        import logging
        from apps.core.permissions import tiene_permiso_operacion

        sucursal = request.sucursal_activa
        if not tiene_permiso_operacion(
            request.user,
            sucursal=sucursal,
            modulos=("ventas", "supervisor", "administracion"),
        ):
            raise PermissionDenied("No tienes permiso para abrir el cajón de dinero.")

        logging.getLogger(__name__).info(
            "Apertura manual de cajón solicitada: usuario=%s empresa_id=%s sucursal_id=%s fecha=%s",
            request.user.get_username(),
            sucursal.empresa_id,
            sucursal.pk,
            timezone.now().isoformat(),
        )
        return JsonResponse({
            "ok": True,
            "abrir_cajon": True,
            "sucursal_id": sucursal.pk,
            "timestamp": timezone.now().isoformat(),
        })


class POSTransaccionesView(
    LoginRequiredMixin,
    SucursalActivaMixin,
    SucursalPermissionMixin,
    View
):
    template_name = "ventas/pos/transacciones.html"

    def get(self, request):

        sucursal = request.sucursal_activa
        hoy = timezone.localdate()

        # ---------------------------------------
        # TRANSACCIONES DEL DÍA
        # ---------------------------------------

        ventas = (
            Venta.objects
            .filter(
                sucursal=sucursal,
                fecha_hora__date=hoy,
            )
            .select_related(
                "sucursal",
                "usuario",
            )
            .prefetch_related(
                "detalles__modificadores",
                "detalles__variante",
            )
            .order_by("-fecha_hora")
        )

        # ---------------------------------------
        # TOTAL DE VENTAS CONFIRMADAS
        # ---------------------------------------

        total_hoy = sum(
            (
                venta.total
                for venta in ventas
                if venta.estado == Venta.EstadoVenta.CONFIRMADA
            ),
            Decimal("0.00")
        )

        # ---------------------------------------
        # PERMISOS PARA ANULAR VENTAS
        # ---------------------------------------

        puede_anular = False

        if usuario_puede_anular(request.user, sucursal=sucursal):

            sucursales_autorizadas = (
                self.get_sucursales_usuario()
            )

            puede_anular = (
                sucursales_autorizadas.filter(
                    pk=sucursal.pk
                ).exists()
            )

        solicitudes_pendientes_ids = set(
            SolicitudAnulacionVenta.objects.filter(
                sucursal=sucursal,
                venta__in=ventas,
                estado=SolicitudAnulacionVenta.Estado.PENDIENTE,
            ).values_list("venta_id", flat=True)
        )

        # ---------------------------------------
        # CONTEXTO
        # ---------------------------------------

        context = {
            "ventas": ventas,
            "total_hoy": total_hoy,
            "fecha": hoy,
            "sucursal_activa": sucursal,
            "pos_seccion": "transacciones",
            "puede_anular": puede_anular,
            "solicitudes_pendientes_ids": solicitudes_pendientes_ids,
        }

        return render(
            request,
            self.template_name,
            context
        )





#Vista de botón de mas (Pantalla de acciones de POS)
class POSMasView(LoginRequiredMixin,SucursalActivaMixin,SucursalPermissionMixin,View):

    template_name = "ventas/pos/mas.html"

    def get(self, request):

        return render(
            request,
            self.template_name,
            {
                "sucursal_activa":
                    request.sucursal_activa,

                "pos_seccion":
                    "mas",
                "capacitacion_autorizada": bool(perfiles_capacitacion(request.user)),
            }
        )






class POSResumenDiaView(LoginRequiredMixin,SucursalActivaMixin,SucursalPermissionMixin,View):

    template_name = "ventas/pos/resumen_dia.html"

    def get(self, request):

        sucursal = request.sucursal_activa

        hoy = timezone.localdate()

        reporte = reporte_ventas_periodo(
            sucursal=sucursal,
            fecha_inicio=hoy,
            fecha_fin=hoy,
        )

        return render(
            request,
            self.template_name,
            {
                "sucursal_activa": sucursal,
                "fecha": hoy,
                "reporte": reporte,
                "pos_seccion": "mas",
            }
        )







class POSCalcularPromocionesView(
    LoginRequiredMixin,
    SucursalPermissionMixin,
    SucursalActivaMixin,
    View,
):

    def post(self, request, *args, **kwargs):

        cantidades_carrito = {}
        subtotal = Decimal("0.00")

        # 1. Leer las variantes enviadas por el carrito
        cantidades_recibidas = {}

        for campo, valor in request.POST.items():

            if not campo.startswith("cantidad_"):
                continue

            variante_id_str = campo.removeprefix("cantidad_")

            if not variante_id_str.isdigit():
                return JsonResponse(
                    {"error": "Variante inválida."},
                    status=400,
                )

            try:
                cantidad = Decimal(valor)
            except (InvalidOperation, TypeError, ValueError):
                return JsonResponse(
                    {"error": "Cantidad inválida."},
                    status=400,
                )

            if not cantidad.is_finite() or cantidad <= 0:
                return JsonResponse(
                    {"error": "Cantidad inválida."},
                    status=400,
                )

            variante_id = int(variante_id_str)
            cantidades_recibidas[variante_id] = cantidad

        # 2. Consultar precios reales en la BD
        variantes = (
            VarianteProducto.objects.filter(
                id__in=cantidades_recibidas.keys(),
                activo=True,
                producto__activo=True,
                producto__empresa_id=request.sucursal_activa.empresa_id,
            )
            .exclude(
                sucursales_deshabilitadas__sucursal=request.sucursal_activa
            )
        )

        variantes = list(variantes)

        if len(variantes) != len(cantidades_recibidas):
            return JsonResponse(
                {"error": "Hay productos no disponibles."},
                status=400,
            )

        for variante in variantes:

            cantidad = cantidades_recibidas[variante.id]

            cantidades_carrito[variante.id] = cantidad

            subtotal += cantidad * variante.precio_venta

        # 3. Utilizar el motor de promociones EXISTENTE
        # 3. Obtener sucursal activa
            sucursal = self.get_sucursal_activa()

            if sucursal is None:
                return JsonResponse(
                    {"error": "No hay una sucursal activa seleccionada."},
                    status=400,
                )

            # 4. Calcular promociones según la sucursal
            resultado = calcular_promociones_carrito(
                cantidades_carrito=cantidades_carrito,
                fecha=timezone.localdate(),
                sucursal=sucursal,
            )

        descuento = resultado["descuento_total"]

        total = max(
            subtotal - descuento,
            Decimal("0.00"),
        )

        # 4. Preparar respuesta JSON
        promociones = []

        for promo in resultado["promociones"]:

            promociones.append({
                "nombre": promo["nombre"],
                "tipo": promo["tipo"],
                "cantidad_aplicaciones": promo[
                    "cantidad_aplicaciones"
                ],
                "descuento_por_aplicacion": str(
                    promo["descuento_por_aplicacion"]
                ),
                "descuento": str(promo["descuento"]),
            })

        return JsonResponse({
            "subtotal": str(subtotal),
            "descuento": str(descuento),
            "total": str(total),
            "promociones": promociones,
        })


















#Pantallas de cierre de caja 

class CierreCajaView(
    LoginRequiredMixin,
    SucursalPermissionMixin,
    SucursalActivaMixin,
    TemplateView,
):

    template_name = "ventas/pos/cierre_caja.html"

    def get_fecha(self):
        return timezone.localdate()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        fecha = self.get_fecha()
        sucursal = self.request.sucursal_activa

        if fecha < fecha_transicion_cortes():
            context["cortes_no_iniciados"] = True
            context["fecha"] = fecha
            context["resumen"] = None
            context["cortes"] = []
            context["puede_cortar"] = False
            context["form"] = kwargs.get("form", CierreCajaForm())
            return context

        resumen = resumen_pendiente_corte(sucursal=sucursal, fecha=fecha)
        cortes = list(CorteCaja.objects.filter(
            sucursal=sucursal, fecha=fecha,
        ).select_related("responsable"))
        for numero, corte in enumerate(cortes, 1):
            corte.numero = numero
            corte.diferencia = (
                corte.efectivo_contado - corte.efectivo - corte.fondo_cambio
                if corte.efectivo_contado is not None else None
            )
            corte.efectivo_a_retirar = (
                max(corte.efectivo_contado - corte.fondo_cambio, Decimal("0.00"))
                if corte.efectivo_contado is not None else None
            )

        venta_diaria = VentaDiaria.objects.filter(
            sucursal=sucursal,
            fecha=fecha,
        ).first()

        context["fecha"] = fecha
        context["resumen"] = resumen
        context["venta_diaria"] = venta_diaria
        context["cortes"] = cortes
        context["puede_cortar"] = resumen["numero_ventas"] > 0
        context["numero_siguiente"] = len(cortes) + 1

        context["form"] = kwargs.get(
            "form",
            CierreCajaForm()
        )

        return context

    @transaction.atomic
    def post(self, request, *args, **kwargs):

        fecha = self.get_fecha()
        sucursal = request.sucursal_activa

        if fecha < fecha_transicion_cortes():
            messages.warning(request, "El nuevo flujo de cortes aún no está activo.")
            return redirect("ventas:cierre_caja")

        if not ventas_pendientes_corte(
            sucursal=sucursal, fecha=fecha,
            fecha_transicion=fecha_transicion_cortes(),
        ).exists():
            messages.warning(request, "No hay ventas pendientes de corte.")
            return redirect("ventas:cierre_caja")

        # Validar formulario
        form = CierreCajaForm(request.POST)

        if not form.is_valid():

            messages.error(
                request,
                "Revisa el monto de efectivo ingresado."
            )

            return self.render_to_response(
                self.get_context_data(form=form)
            )

        efectivo_contado = form.cleaned_data[
            "efectivo_contado"
        ]

        from django.core.exceptions import ValidationError
        try:
            corte = generar_corte_caja(
                sucursal=sucursal, usuario=request.user, fecha=fecha,
                fecha_transicion=fecha_transicion_cortes(),
                efectivo_contado=efectivo_contado,
            )
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
            return redirect("ventas:cierre_caja")

        if corte is None:
            messages.warning(request, "No hay ventas pendientes de corte.")
        else:
            diferencia = efectivo_contado - corte.efectivo - corte.fondo_cambio
            messages.success(request, f"Corte registrado. Diferencia: ${diferencia:.2f}.")

        return redirect("ventas:cierre_diario_flow")



class VentaDiariaTicketView(
    LoginRequiredMixin,
    DetailView
):
    model = VentaDiaria
    template_name = (
        "ventas/ventas_diarias/ticket.html"
    )
    context_object_name = "cierre"





class ReporteCierreDiarioView(LoginRequiredMixin,SucursalPermissionMixin,TemplateView,):
    template_name = "ventas/reportes/cierre_diario.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        sucursal = get_object_or_404(
            self.get_sucursales_usuario(),
            pk=self.kwargs["sucursal_id"],
        )

        fecha = date.fromisoformat(
            self.kwargs["fecha"]
        )

        cierre_caja = VentaDiaria.objects.filter(
            sucursal=sucursal,
            fecha=fecha,
        ).select_related("usuario").first()

        inventarios = list(
            InventarioDiario.objects.filter(
                sucursal=sucursal,
                fecha=fecha,
            )
            .select_related(
                "variante",
                "variante__producto",
            )
            .order_by(
                "variante__producto__nombre",
                "variante__nombre",
            )
        )

        faltantes = [
            inventario
            for inventario in inventarios
            if inventario.diferencia is not None
            and inventario.diferencia < 0
        ]

        sobrantes = [
            inventario
            for inventario in inventarios
            if inventario.diferencia is not None
            and inventario.diferencia > 0
        ]

        context.update({
            "sucursal": sucursal,
            "fecha": fecha,
            "cierre_caja": cierre_caja,
            "inventarios": inventarios,
            "faltantes": faltantes,
            "sobrantes": sobrantes,
            "inventario_registrado": bool(inventarios),
            "caja_registrada": cierre_caja is not None,
        })


        context["total_ventas"] = (
        (cierre_caja.efectivo or Decimal("0"))
        + (cierre_caja.tarjeta or Decimal("0"))
        + (cierre_caja.otro or Decimal("0"))
    ) if cierre_caja else Decimal("0")





        return context





class VerificarCorteAutomaticoView(LoginRequiredMixin, View):
    template_name = "ventas/pos/verificar_corte.html"

    def get_corte(self, request, corte_id):
        corte = get_object_or_404(
            CorteCaja.objects.select_related("sucursal", "responsable", "verificado_por"),
            pk=corte_id, tipo=CorteCaja.Tipo.AUTOMATICO,
        )
        if not usuario_puede_verificar_corte(usuario=request.user, sucursal=corte.sucursal):
            raise PermissionDenied("No puedes verificar cortes de esta sucursal.")
        return corte

    def get(self, request, corte_id):
        corte = self.get_corte(request, corte_id)
        return render(request, self.template_name, {
            "corte": corte, "form": CierreCajaForm(),
        })

    def post(self, request, corte_id):
        corte = self.get_corte(request, corte_id)
        form = CierreCajaForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, {"corte": corte, "form": form})
        try:
            verificar_corte_automatico(
                corte_id=corte.pk, usuario=request.user,
                efectivo_contado=form.cleaned_data["efectivo_contado"],
                observacion=request.POST.get("observacion", ""),
            )
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
            return redirect("ventas:verificar_corte_automatico", corte_id=corte.pk)
        messages.success(request, "Corte automático verificado.")
        return redirect("dashboard:home")


class CierreDiarioFlowView(
    LoginRequiredMixin,
    SucursalPermissionMixin,
    SucursalActivaMixin,
    View,
):

    template_name = "ventas/pos/cierre_diario_flow.html"

    def get_datos_cierre(self, sucursal, fecha):

        # =====================================
        # 1. VALIDAR CAJA
        # =====================================

        venta_diaria = VentaDiaria.objects.filter(
            sucursal=sucursal,
            fecha=fecha,
        ).first()

        if fecha >= fecha_transicion_cortes():
            cortes = CorteCaja.objects.filter(sucursal=sucursal, fecha=fecha)
            pendientes = ventas_pendientes_corte(
                sucursal=sucursal, fecha=fecha,
                fecha_transicion=fecha_transicion_cortes(),
            ).count()
            caja_completada = (
                cortes.exists() and pendientes == 0
                and not cortes.filter(verificado=False).exists()
            )
        else:
            pendientes = 0
            caja_completada = (
                venta_diaria is not None
                and venta_diaria.efectivo_contado is not None
                and venta_diaria.tipo_registro
                    == VentaDiaria.TipoRegistro.MANUAL
            )

        # =====================================
        # 2. VALIDAR INVENTARIO
        # =====================================

        # Usamos el mismo criterio de variantes
        # que tu formulario de inventario actual.

        variantes_obligatorias = set(
            VarianteProducto.objects.filter(
                activo=True,
                producto__activo=True,
                producto__controlar_inventario=True,
                producto__empresa_id=sucursal.empresa_id,
            )
            .exclude(
                sucursales_deshabilitadas__sucursal=sucursal
            )
            .values_list("id", flat=True)
        )




        variantes_registradas = set(
            InventarioDiario.objects.filter(
                sucursal=sucursal,
                fecha=fecha,
            ).values_list("variante_id", flat=True)
        )

        faltantes_captura = (
            variantes_obligatorias - variantes_registradas
        )

        inventario_completado = (
            bool(variantes_obligatorias)
            and not faltantes_captura
        )

        return {
            "caja_completada": caja_completada,
            "ventas_pendientes_corte": pendientes,
            "inventario_completado": inventario_completado,
            "variantes_pendientes": len(faltantes_captura),
            "puede_finalizar": (
                caja_completada
                and inventario_completado
            ),
        }

    def get(self, request):

        sucursal = request.sucursal_activa
        fecha = timezone.localdate()

        cierre, creado = CierreDiario.objects.get_or_create(
            sucursal=sucursal,
            fecha=fecha,
            defaults={
                "responsable": request.user,
            },
        )

        datos = self.get_datos_cierre(
            sucursal=sucursal,
            fecha=fecha,
        )

        if (
            cierre.estado == CierreDiario.Estado.PENDIENTE
            and not creado
            and (
                datos["caja_completada"]
                or datos["inventario_completado"]
            )
        ):
            cierre.estado = CierreDiario.Estado.EN_PROCESO
            cierre.save(update_fields=["estado"])

        return render(
            request,
            self.template_name,
            {
                "sucursal": sucursal,
                "fecha": fecha,
                "cierre": cierre,
                **datos,
            },
        )

    @transaction.atomic
    def post(self, request):

        sucursal = request.sucursal_activa
        fecha = timezone.localdate()

        cierre = CierreDiario.objects.select_for_update().get(
            sucursal=sucursal,
            fecha=fecha,
        )

        if cierre.estado in (
            CierreDiario.Estado.COMPLETADO,
            CierreDiario.Estado.REVISADO,
        ):
            messages.info(
                request,
                "Este cierre ya está finalizado.",
            )
            return redirect("ventas:cierre_diario_flow")

        datos = self.get_datos_cierre(
            sucursal=sucursal,
            fecha=fecha,
        )

        if not datos["puede_finalizar"]:

            messages.warning(
                request,
                "Debes completar el cierre de caja "
                "y el inventario antes de finalizar.",
            )

            return redirect("ventas:cierre_diario_flow")

        cierre.estado = CierreDiario.Estado.COMPLETADO
        cierre.responsable = request.user
        cierre.completado_en = timezone.now()

        cierre.save(
            update_fields=[
                "estado",
                "responsable",
                "completado_en",
            ]
        )

        messages.success(
            request,
            "Cierre diario completado correctamente.",
        )

        return redirect(
            "ventas:reporte_cierre_diario",
            sucursal_id=sucursal.id,
            fecha=fecha.isoformat(),
        )


def pos_service_worker(request):
    ruta = finders.find("ventas/pos_offline_sw.js")
    with open(ruta, encoding="utf-8") as archivo:
        respuesta = HttpResponse(archivo.read(), content_type="text/javascript")
    respuesta["Service-Worker-Allowed"] = "/ventas/pos/"
    respuesta["Cache-Control"] = "no-store"
    return respuesta


class POSManifestView(LoginRequiredMixin, SucursalPermissionMixin, SucursalActivaMixin, View):
    def get(self, request):
        clave = f"{request.user.pk}:{request.sucursal_activa.empresa_id or ''}:{request.sucursal_activa.pk}"
        return JsonResponse({
            "id": "/ventas/pos/", "name": "Helados POS", "short_name": "Helados POS",
            "lang": "es-MX", "start_url": reverse("ventas:pos_nueva_venta") + "?offline=" + clave,
            "scope": "/ventas/pos/", "display": "standalone",
            "theme_color": "#0f172a", "background_color": "#f1f5f9",
            "icons": [
                {"src": static("core/pwa/icon-192.png"), "sizes": "192x192", "type": "image/png"},
                {"src": static("core/pwa/icon-512.png"), "sizes": "512x512", "type": "image/png"},
            ],
        }, content_type="application/manifest+json")


class POSSincronizarVentaView(
    LoginRequiredMixin, SucursalPermissionMixin, SucursalActivaMixin,
    POSCalculoMixin, View,
):
    def post(self, request):
        try:
            if len(request.body) > 100_000:
                raise ValidationError("La venta excede el tamaño permitido.")
            datos = json.loads(request.body)
            if not isinstance(datos, dict):
                raise ValidationError("La venta no tiene un formato válido.")
            identificador = UUID(str(datos.get("uuid", "")))
            if str(identificador) != datos.get("uuid"):
                raise ValidationError("El identificador de la venta no es válido.")
            sucursal = request.sucursal_activa
            if (datos.get("sucursal_id") != sucursal.pk or
                    datos.get("usuario_id") != request.user.pk):
                raise ValidationError("La sucursal o el vendedor de la venta no coincide con la sesión.")
            items = datos.get("items")
            if not isinstance(items, list) or not 0 < len(items) <= 200 or any(
                not isinstance(item, dict) or type(item.get("variante_id")) is not int or
                not isinstance(item.get("modificadores_ids"), list)
                for item in items
            ):
                raise ValidationError("El carrito no es válido.")
            fecha = parse_datetime(datos.get("fecha_hora", ""))
            if fecha is None or timezone.is_naive(fecha):
                raise ValidationError("La fecha original de la venta no es válida.")
            if fecha > timezone.now() + timedelta(minutes=5):
                raise ValidationError("La fecha de la venta está en el futuro.")
            metodo = datos.get("metodo_pago")
            if metodo not in (Venta.MetodoPago.EFECTIVO, Venta.MetodoPago.TARJETA):
                raise ValidationError("El método de pago no está permitido sin conexión.")
            existente = Venta.objects.filter(offline_uuid=identificador).first()
            if existente:
                return self.responder_existente(existente, datos, request)
            calculo = self.calcular_totales_pos(
                {
                    "sucursal_id": sucursal.pk, "items": items,
                    "fecha": timezone.localtime(fecha).date(),
                },
                validar_disponibilidad_sucursal=False,
            )
            for campo in ("subtotal", "descuento", "total"):
                if Decimal(str(datos.get(campo))) != calculo[campo]:
                    raise ValidationError("Los importes cambiaron. Revisa esta venta pendiente.")
            form = POSCobroForm({
                "forma_pago": metodo, "monto_recibido": datos.get("monto_recibido", "0.00"),
            }, total=calculo["total"])
            if not form.is_valid():
                raise ValidationError("El cobro registrado no es válido.")
            try:
                with transaction.atomic():
                    venta = self.registrar_venta(
                        request, sucursal, identificador, fecha, calculo,
                        metodo, form.cleaned_data.get("monto_recibido") or Decimal("0.00"),
                    )
            except IntegrityError:
                existente = Venta.objects.filter(offline_uuid=identificador).first()
                if existente:
                    return self.responder_existente(existente, datos, request)
                raise
            return JsonResponse({"uuid": str(identificador), "venta_id": venta.pk, "estado": "sincronizada"})
        except (ValueError, TypeError, UnicodeDecodeError, InvalidOperation, ValidationError) as error:
            mensaje = " ".join(error.messages) if isinstance(error, ValidationError) else "La venta no es válida."
            return JsonResponse({"error": mensaje}, status=400)
        except Http404:
            return JsonResponse({"error": "Un producto ya no está disponible."}, status=400)

    def responder_existente(self, venta, datos, request):
        try:
            recibidos = sorted((
                item["variante_id"], Decimal(str(item["cantidad"])),
                tuple(sorted(item.get("modificadores_ids", []))),
            ) for item in datos.get("items", []))
            guardados = sorted((
                detalle.variante_id, detalle.cantidad,
                tuple(sorted(detalle.modificadores.values_list("modificador_id", flat=True))),
            ) for detalle in venta.detalles.all())
            coincide = (
                venta.usuario_id == request.user.pk and
                venta.sucursal_id == request.sucursal_activa.pk and
                venta.total == Decimal(str(datos.get("total"))) and
                venta.subtotal == Decimal(str(datos.get("subtotal"))) and
                venta.descuento == Decimal(str(datos.get("descuento"))) and
                venta.metodo_pago == datos.get("metodo_pago") and
                venta.monto_recibido == Decimal(str(datos.get("monto_recibido"))) and
                venta.fecha_hora == parse_datetime(datos.get("fecha_hora", "")) and
                recibidos == guardados
            )
        except (KeyError, TypeError, ValueError, InvalidOperation):
            coincide = False
        if not coincide:
            return JsonResponse({"error": "El identificador ya pertenece a otra venta."}, status=409)
        return JsonResponse({"uuid": str(venta.offline_uuid), "venta_id": venta.pk, "estado": "sincronizada"})

    def registrar_venta(self, request, sucursal, identificador, fecha, calculo, metodo, recibido):
        venta = Venta.objects.create(
            offline_uuid=identificador, sucursal=sucursal, usuario=request.user,
            fecha_hora=fecha, estado=Venta.EstadoVenta.CONFIRMADA, metodo_pago=metodo,
            subtotal=Decimal("0.00"), descuento=Decimal("0.00"), total=Decimal("0.00"),
            efectivo=Decimal("0.00"), tarjeta=Decimal("0.00"),
            monto_recibido=Decimal("0.00"), cambio=Decimal("0.00"),
            observaciones=f"Venta POS sin conexión · {metodo}",
        )
        for item in calculo["items"]:
            detalle = VentaDetalle.objects.create(
                venta=venta, variante=item["variante"],
                producto_nombre=item["producto_nombre"], variante_nombre=item["variante_nombre"],
                cantidad=item["cantidad"], precio_unitario=item["precio_unitario"],
            )
            for modificador in item["modificadores"]:
                registro = VentaDetalleModificador(
                    venta_detalle=detalle, modificador=modificador["modificador"],
                    nombre=modificador["nombre"], insumo=modificador["insumo"],
                    cantidad_consumida=modificador["cantidad_consumida"],
                    precio_extra=modificador["precio_extra"],
                )
                registro.full_clean()
                registro.save()
        aplicar_promociones_venta(venta)
        venta.refresh_from_db()
        if any(getattr(venta, campo) != calculo[campo] for campo in ("subtotal", "descuento", "total")):
            raise ValidationError("Los importes cambiaron. Revisa esta venta pendiente.")
        if metodo == Venta.MetodoPago.EFECTIVO:
            venta.efectivo = venta.total
            venta.monto_recibido = recibido
            venta.cambio = recibido - venta.total
        else:
            venta.tarjeta = venta.total
        venta.full_clean(validate_unique=False, validate_constraints=False)
        venta.save(update_fields=["efectivo", "tarjeta", "monto_recibido", "cambio", "updated_at"])
        return venta


class DisponibilidadVariantesSucursalView(LoginRequiredMixin, View):
    template_name = "ventas/disponibilidad_variantes.html"

    def obtener_sucursales_administrables(self, request):
        user = request.user
        perfil = getattr(user, "perfil", None)
        es_admin_global = user.is_superuser or getattr(perfil, "administracion", False)
        empresas_admin = empresas_administrables(user)

        if EMPRESA_ACTIVA in request.session:
            empresa = empresa_activa(request)
            if empresa is not None:
                if not empresas_admin.filter(pk=empresa.pk).exists():
                    raise PermissionDenied
                return sucursales_operativas(
                    Sucursal.objects.filter(empresa=empresa)
                ).order_by("nombre")
            if request.session[EMPRESA_ACTIVA] is not None:
                raise PermissionDenied
            if not es_admin_global:
                raise PermissionDenied
            return sucursales_operativas(
                sucursales_del_usuario(user).filter(empresa__isnull=True)
            ).order_by("nombre")

        if user.is_superuser:
            return sucursales_operativas(Sucursal.objects.all()).order_by("nombre")
        if not empresas_admin.exists() and not es_admin_global:
            raise PermissionDenied
        filtro = Q(empresa__in=empresas_admin)
        if es_admin_global:
            filtro |= Q(empresa__isnull=True, propietario=user) | Q(empresa__isnull=True, usuarios=user)
        return sucursales_operativas(
            Sucursal.objects.filter(filtro).distinct()
        ).order_by("nombre")

    def get_variantes_configurables(self, empresa_id):
        return (
            VarianteProducto.objects
            .filter(
                activo=True,
                producto__activo=True,
                producto__empresa_id=empresa_id,
            )
            .filter(
                Q(
                    producto__registrar_venta_diaria=True,
                    producto__tipo__in=["terminado", "ambos"],
                )
                | Q(producto__controlar_inventario=True)
                | Q(producto__tipo="insumo")
            )
            .select_related("producto")
            .order_by("producto__nombre", "nombre")
        )

    @staticmethod
    def _parsear_ids(valores):
        ids = set()
        for valor in valores:
            texto = str(valor).strip()
            if texto.isascii() and texto.isdecimal():
                ids.add(int(texto))
        return ids

    def _seleccionar_sucursal(self, request, sucursales):
        sucursal_param = request.GET.get("sucursal")
        if sucursal_param:
            if not sucursal_param.isascii() or not sucursal_param.isdecimal():
                raise Http404
            return get_object_or_404(sucursales, pk=int(sucursal_param))

        sucursal_activa_id = request.session.get("sucursal_activa_id")
        if sucursal_activa_id:
            activa = sucursales.filter(pk=sucursal_activa_id).first()
            if activa:
                return activa

        return sucursales.filter(activa=True).first() or sucursales.first()

    def get(self, request):
        sucursales = self.obtener_sucursales_administrables(request)
        sucursal_seleccionada = self._seleccionar_sucursal(request, sucursales)

        deshabilitadas_ids = (
            set(
                VarianteSucursalDeshabilitada.objects.filter(
                    sucursal=sucursal_seleccionada
                ).values_list("variante_id", flat=True)
            )
            if sucursal_seleccionada
            else set()
        )

        productos_map = {}
        total_variantes = 0
        total_habilitadas = 0

        if sucursal_seleccionada:
            for variante in self.get_variantes_configurables(sucursal_seleccionada.empresa_id):
                habilitada = variante.pk not in deshabilitadas_ids
                total_variantes += 1
                if habilitada:
                    total_habilitadas += 1
                grupo = productos_map.setdefault(
                    variante.producto_id,
                    {
                        "producto": variante.producto,
                        "variantes": [],
                        "habilitadas": 0,
                    },
                )
                grupo["variantes"].append({
                    "id": variante.pk,
                    "nombre": variante.nombre,
                    "precio_venta": variante.precio_venta,
                    "habilitada": habilitada,
                })
                if habilitada:
                    grupo["habilitadas"] += 1

        return render(
            request,
            self.template_name,
            {
                "sucursales": sucursales,
                "sucursal_seleccionada": sucursal_seleccionada,
                "productos_grupos": list(productos_map.values()),
                "total_variantes": total_variantes,
                "total_habilitadas": total_habilitadas,
                "total_deshabilitadas": total_variantes - total_habilitadas,
            },
        )

    def post(self, request):
        sucursales = self.obtener_sucursales_administrables(request)
        sucursal_param = request.POST.get("sucursal", "")
        if not sucursal_param.isascii() or not sucursal_param.isdecimal():
            raise Http404
        sucursal = get_object_or_404(sucursales, pk=int(sucursal_param))

        configurables_ids = set(self.get_variantes_configurables(sucursal.empresa_id).values_list("id", flat=True))
        if "variantes_mostradas" in request.POST:
            alcance_ids = (
                self._parsear_ids(request.POST.getlist("variantes_mostradas"))
                & configurables_ids
            )
        else:
            alcance_ids = configurables_ids

        habilitadas_ids = (
            self._parsear_ids(request.POST.getlist("variantes_habilitadas"))
            & alcance_ids
        )
        deshabilitadas_ids = alcance_ids - habilitadas_ids

        with transaction.atomic():
            if habilitadas_ids:
                VarianteSucursalDeshabilitada.objects.filter(
                    sucursal=sucursal,
                    variante_id__in=habilitadas_ids,
                ).delete()
            if deshabilitadas_ids:
                existentes = set(
                    VarianteSucursalDeshabilitada.objects.filter(
                        sucursal=sucursal,
                        variante_id__in=deshabilitadas_ids,
                    ).values_list("variante_id", flat=True)
                )
                nuevas = [
                    VarianteSucursalDeshabilitada(sucursal=sucursal, variante_id=vid)
                    for vid in (deshabilitadas_ids - existentes)
                ]
                if nuevas:
                    VarianteSucursalDeshabilitada.objects.bulk_create(
                        nuevas,
                        ignore_conflicts=True,
                    )

        messages.success(
            request,
            f"Disponibilidad actualizada para {sucursal.nombre}.",
        )
        return redirect(
            f"{reverse('ventas:disponibilidad_variantes')}?sucursal={sucursal.pk}"
        )



