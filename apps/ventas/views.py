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

from .models import ResumenSemanal, VentaDiaria
from django.views import View
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db import transaction
from django.db.models import Prefetch
from django.core.exceptions import ValidationError
from datetime import date
from django.http import JsonResponse
from django.core.exceptions import PermissionDenied
from apps.ventas.services_anulacion import (
    anular_venta,
    usuario_puede_anular,
)



from .forms import ResumenSemanalForm, VentaDiariaForm, VentaDetalleFormSet, VentaForm, CierreCajaForm 
from decimal import Decimal, InvalidOperation
from apps.sucursales.models import Sucursal
from django.contrib.auth.mixins import LoginRequiredMixin
from apps.core.mixins import SucursalQuerysetMixin, SucursalFormMixin,ModulePermissionMixin, SucursalPermissionMixin, SucursalActivaMixin
from apps.core.capacitacion import perfiles_capacitacion
from .services import construir_resumen_semanal
from .models import Venta, VentaDetalle, CierreDiario, CorteCaja
from .services_cortes import (
    fecha_transicion_cortes, resumen_pendiente_corte,
    generar_corte_caja, ventas_pendientes_corte,
    verificar_corte_automatico, usuario_puede_verificar_corte,
)
from django.utils import timezone
from apps.inventario.models import VarianteProducto, Producto, InventarioDiario, VarianteModificador
from apps.inventario.presentacion import formatear_existencia
from apps.inventario.services import existencias_actuales_por_variante
from .forms import POSCobroForm
from .services import reporte_ventas_periodo, resumen_ventas_dia, generar_venta_diaria, aplicar_promociones_venta, calcular_promociones_carrito


from apps.inventario.services_modificadores import (
    validar_modificadores,
)

from apps.ventas.models import VentaDetalleModificador

from decimal import InvalidOperation, ROUND_HALF_UP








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




class VentaCreateView(SucursalPermissionMixin, LoginRequiredMixin, View):
    template_name = "ventas/venta_form.html"

    def get(self, request):
        form = VentaForm()
        form.fields["sucursal"].queryset = self.get_sucursales_usuario()
        formset = VentaDetalleFormSet()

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

        if form.is_valid() and formset.is_valid():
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


class VentaUpdateView(SucursalPermissionMixin, LoginRequiredMixin, View):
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

        if form.is_valid() and formset.is_valid():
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

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            if not usuario_puede_anular(request.user):
                raise PermissionDenied(
                    "No tienes permiso para anular ventas."
                )

        return super().dispatch(request, *args, **kwargs)

    def get_object(self):
        return get_object_or_404(
            Venta.objects.filter(
                sucursal__in=self.get_sucursales_usuario()
            ),
            pk=self.kwargs["pk"],
        )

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
        motivo = request.POST.get(
            "motivo_anulacion", ""
        )

        try:
            venta = anular_venta(
                venta_id=pk,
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









####


class POSCalculoMixin: 

    
    def calcular_totales_pos(self, pos_data):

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

        # ==========================================
        # LEER PRODUCTOS
        # ==========================================

        for item in pos_data.get("items", []):

            variante = get_object_or_404(
                VarianteProducto.objects.select_related(
                    "producto"
                ),
                pk=item["variante_id"],
                activo=True,
                producto__activo=True,
                producto__tipo__in=["terminado", "ambos"],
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
            fecha=timezone.localdate(),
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

        return (
            VarianteProducto.objects
            .filter(
                activo=True,
                producto__activo=True,
                producto__registrar_venta_diaria=True,
                producto__tipo__in=["terminado", "ambos"],
            )
            .select_related("producto")
            .order_by("nombre")
        )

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

        variantes_activas = (
            self.get_variantes()
            .prefetch_related(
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
                variantes_producto__activo=True,
            )
            .distinct()
            .prefetch_related(
                Prefetch(
                    "variantes_producto",
                    queryset=variantes_activas,
                    to_attr="variantes_pos",
                )
            )
            .order_by("nombre")
        )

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

            for variante in producto.variantes_pos:

                grupos = {}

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

                    "grupos": list(grupos.values()),

                })

            catalogo[str(producto.id)] = {

                "nombre": producto.nombre,

                "variantes": variantes,

                "existencia": self.etiqueta_existencia_producto(producto, variantes, existencias),

            }

        return catalogo

    # ==========================================
    # GET
    # ==========================================

    def get(self, request):

        productos = list(self.get_productos())
        existencias = existencias_actuales_por_variante(request.sucursal_activa)
        catalogo = self.construir_catalogo_pos(productos, existencias)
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

        return render(
            request,
            self.template_name,
            {
                "tarjetas_pos": [(producto, catalogo[str(producto.pk)]["existencia"]) for producto in productos],
                "catalogo_pos": catalogo,
                "por_preparar": por_preparar,
                "sucursal_activa": request.sucursal_activa,
                "pos_seccion": "venta",
            }
        )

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


    # ==========================================================
    # CALCULAR TOTALES REALES DESDE EL SERVIDOR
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

            messages.error(
                request,
                " ".join(exc.messages),
            )

            return redirect(
                "ventas:pos_nueva_venta"
            )

        total = calculo["total"]

        form = POSCobroForm(
            total=total
        )

        return render(
            request,
            self.template_name,
            {
                "pos_data": pos_data,

                "items":
                    calculo["items"],

                "subtotal":
                    calculo["subtotal"],

                "descuento":
                    calculo["descuento"],

                "total":
                    total,

                "promociones":
                    calculo["promociones"],

                "form": form,
            }
        )


    # ==========================================================
    # POST
    # ==========================================================

    @transaction.atomic
    def post(self, request):

        # ==========================================
        # VENTA TEMPORAL
        # ==========================================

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
        # RECALCULAR TODO EN SERVIDOR
        # ==========================================

        try:

            calculo = self.calcular_totales_pos(pos_data)

        except ValidationError as exc:

            messages.error(
                request,
                " ".join(exc.messages),
            )

            return redirect(
                "ventas:pos_nueva_venta"
            )

        subtotal = calculo["subtotal"]
        descuento = calculo["descuento"]
        total = calculo["total"]


        # ==========================================
        # VALIDAR COBRO
        # ==========================================

        form = POSCobroForm(
            request.POST,
            total=total
        )

        if not form.is_valid():

            return render(
                request,
                self.template_name,
                {
                    "pos_data": pos_data,

                    "items":
                        calculo["items"],

                    "subtotal":
                        subtotal,

                    "descuento":
                        descuento,

                    "total":
                        total,

                    "promociones":
                        calculo["promociones"],

                    "form": form,
                }
            )


        forma_pago = (
            form.cleaned_data[
                "forma_pago"
            ]
        )

        monto_recibido = (
            form.cleaned_data.get(
                "monto_recibido"
            )
            or Decimal("0.00")
        )


        # ==========================================
        # VALIDACIONES DE EFECTIVO
        # ==========================================

        if (
            forma_pago
            == Venta.MetodoPago.EFECTIVO
        ):

            if monto_recibido < total:

                form.add_error(
                    "monto_recibido",
                    (
                        "El monto recibido es "
                        "menor al total."
                    )
                )

                return render(
                    request,
                    self.template_name,
                    {
                        "pos_data": pos_data,

                        "items":
                            calculo["items"],

                        "subtotal":
                            subtotal,

                        "descuento":
                            descuento,

                        "total":
                            total,

                        "promociones":
                            calculo[
                                "promociones"
                            ],

                        "form": form,
                    }
                )

            cambio = (
                monto_recibido
                - total
            )

        else:

            monto_recibido = (
                Decimal("0.00")
            )

            cambio = Decimal("0.00")


        # ==========================================
        # SUCURSAL DE LA VENTA
        # ==========================================

        sucursal_id = pos_data.get(
            "sucursal_id"
        )

        sucursal = (
            self.get_sucursales_usuario()
            .filter(
                id=sucursal_id,
                activa=True,
            )
            .first()
        )

        if not sucursal:

            messages.error(
                request,
                (
                    "La sucursal de esta venta "
                    "no está disponible."
                )
            )

            return redirect(
                "ventas:pos_nueva_venta"
            )


        # ==========================================
        # CREAR VENTA
        # ==========================================

        venta = Venta.objects.create(

            sucursal=sucursal,

            usuario=request.user,

            fecha_hora=timezone.now(),

            estado=(
                Venta.EstadoVenta.CONFIRMADA
            ),

            metodo_pago=forma_pago,

            # Estos valores todavía serán
            # recalculados después de crear
            # los detalles.
            subtotal=Decimal("0.00"),

            descuento=Decimal("0.00"),

            total=Decimal("0.00"),

            efectivo=Decimal("0.00"),

            tarjeta=Decimal("0.00"),

            monto_recibido=Decimal("0.00"),

            cambio=Decimal("0.00"),

            observaciones=(
                f"Forma de pago: {forma_pago}"
            ),
        )


        # ==========================================
        # CREAR DETALLES
        # ==========================================

        # ==========================================
        # CREAR DETALLES Y MODIFICADORES
        # ==========================================

        for item in calculo["items"]:

            detalle = VentaDetalle.objects.create(

                venta=venta,

                variante=item["variante"],

                producto_nombre=item["producto_nombre"],

                variante_nombre=item["variante_nombre"],

                cantidad=item["cantidad"],

                precio_unitario=item["precio_unitario"],

            )

            # ======================================
            # GUARDAR MODIFICADORES HISTÓRICOS
            # ======================================

            for modificador in item["modificadores"]:

                registro = VentaDetalleModificador(

                    venta_detalle=detalle,

                    modificador=modificador["modificador"],

                    nombre=modificador["nombre"],

                    insumo=modificador["insumo"],

                    cantidad_consumida=(
                        modificador["cantidad_consumida"]
                    ),

                    precio_extra=modificador["precio_extra"],

                )

                registro.full_clean()
                registro.save()





        # ==========================================
        # APLICAR PROMOCIONES
        # ==========================================

        aplicar_promociones_venta(
            venta
        )

        # IMPORTANTE:
        # Desde aquí venta.total,
        # venta.subtotal y venta.descuento
        # contienen los valores definitivos.

        venta.refresh_from_db()

        if (
            venta.subtotal != subtotal
            or venta.descuento != descuento
            or venta.total != total
        ):
            raise ValidationError(
                "Los importes de la venta cambiaron. "
                "Vuelve a revisar el carrito antes de cobrar."
            )


        # ==========================================
        # PROTECCIÓN ADICIONAL
        # ==========================================
        # El resultado debería ser el mismo
        # que mostramos antes del cobro.
        #
        # Sin embargo usamos venta.total como
        # fuente definitiva.

        total_final = venta.total


        # ==========================================
        # FORMA DE PAGO DEFINITIVA
        # ==========================================

        if (
            forma_pago
            == Venta.MetodoPago.EFECTIVO
        ):

            if monto_recibido < total_final:

                # Normalmente no debería ocurrir,
                # pero protege contra un cambio
                # inesperado en precios/promociones.

                raise ValidationError(
                    "El monto recibido es menor "
                    "al total definitivo."
                )

            venta.efectivo = (
                total_final
            )

            venta.tarjeta = (
                Decimal("0.00")
            )

            venta.monto_recibido = (
                monto_recibido
            )

            venta.cambio = (
                monto_recibido
                - total_final
            )


        elif (
            forma_pago
            == Venta.MetodoPago.TARJETA
        ):

            venta.efectivo = (
                Decimal("0.00")
            )

            venta.tarjeta = (
                total_final
            )

            venta.monto_recibido = (
                Decimal("0.00")
            )

            venta.cambio = (
                Decimal("0.00")
            )


        else:

            venta.efectivo = (
                Decimal("0.00")
            )

            venta.tarjeta = (
                Decimal("0.00")
            )

            venta.monto_recibido = (
                Decimal("0.00")
            )

            venta.cambio = (
                Decimal("0.00")
            )


        # ==========================================
        # VALIDAR VENTA
        # ==========================================

        venta.full_clean()

        venta.save(
            update_fields=[
                "efectivo",
                "tarjeta",
                "monto_recibido",
                "cambio",
                "updated_at",
            ]
        )


        # ==========================================
        # LIMPIAR SESIÓN
        # ==========================================

        request.session.pop(
            "pos_venta",
            None
        )

        request.session.pop(
            "pos_pago",
            None
        )

        request.session.modified = True


        # ==========================================
        # ÉXITO
        # ==========================================

        return redirect(
            "ventas:pos_exito",
            venta_id=venta.id
        )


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

        if usuario_puede_anular(request.user):

            sucursales_autorizadas = (
                self.get_sucursales_usuario()
            )

            puede_anular = (
                sucursales_autorizadas.filter(
                    pk=sucursal.pk
                ).exists()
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
        variantes = VarianteProducto.objects.filter(
            id__in=cantidades_recibidas.keys(),
            activo=True,
            producto__activo=True,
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
        ).values_list("id", flat=True)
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



