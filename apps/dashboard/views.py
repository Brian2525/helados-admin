from calendar import monthrange
from decimal import Decimal
from datetime import timedelta, date
from django.utils import timezone
from django.db.models import Sum
from django.views.generic import TemplateView
from apps.gastos.models import Gasto
from apps.ventas.models import ResumenSemanal, VentaDiaria, Venta, CorteCaja
from apps.sucursales.models import Sucursal
from apps.servicios.models import ServicioRecurrente, PagoServicio
from django.contrib.auth.mixins import LoginRequiredMixin
from apps.core.mixins import SucursalPermissionMixin, ModulePermissionMixin
from apps.compras.queries_recomendacion import resumen_recomendaciones, tablas_recomendacion_compra

from django.db.models import (
    Sum,
    Count,
    Avg,
)
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseBadRequest
from django.shortcuts import render, redirect
from apps.core.mobile import es_navegador_movil


class VentasHoyView(ModulePermissionMixin, SucursalPermissionMixin, LoginRequiredMixin, TemplateView):
    module_permission = "administracion"
    template_name = "dashboard/hoy.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not request.user.is_superuser:
            perfil = getattr(request.user, "perfil", None)
            if not perfil or not perfil.administracion:
                raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        sucursales = list(self.get_sucursales_usuario().order_by("nombre", "pk"))
        seleccion = request.GET.get("sucursal", "")
        if seleccion and not any(str(s.pk) == seleccion for s in sucursales):
            return HttpResponseBadRequest("Sucursal no autorizada")

        ventas = self.filtrar_por_sucursal_usuario(Venta.objects.filter(
            fecha_hora__date=timezone.localdate(),
            estado=Venta.EstadoVenta.CONFIRMADA,
        )).filter(sucursal_id__in=[s.pk for s in sucursales])
        if seleccion:
            ventas = ventas.filter(sucursal_id=seleccion)

        resumen = ventas.aggregate(
            total=Sum("total"), tickets=Count("pk"), descuentos=Sum("descuento"),
            efectivo=Sum("efectivo"), tarjeta=Sum("tarjeta"),
        )
        cero = Decimal("0.00")
        resumen = {clave: (valor or (0 if clave == "tickets" else cero)) for clave, valor in resumen.items()}
        resumen["otros"] = ventas.filter(metodo_pago=Venta.MetodoPago.OTRO).aggregate(total=Sum("total"))["total"] or cero
        resumen["promedio"] = resumen["total"] / resumen["tickets"] if resumen["tickets"] else cero

        por_sucursal = {fila["sucursal_id"]: fila["total"] for fila in
                        self.filtrar_por_sucursal_usuario(Venta.objects.filter(
                            fecha_hora__date=timezone.localdate(),
                            estado=Venta.EstadoVenta.CONFIRMADA,
                            sucursal_id__in=[s.pk for s in sucursales],
                        )).values("sucursal_id").annotate(total=Sum("total"))}
        lista = sorted(
            [{"sucursal": s, "total": por_sucursal.get(s.pk, cero)} for s in sucursales],
            key=lambda item: (-item["total"], item["sucursal"].nombre),
        )
        contexto = {"resumen": resumen, "sucursales_hoy": lista,
                    "seleccion": seleccion, "actualizado": timezone.localtime()}
        if request.GET.get("fragmento") == "1":
            return render(request, "dashboard/hoy_resumen.html", contexto)
        return render(request, self.template_name, contexto)



class DashboardView(ModulePermissionMixin,SucursalPermissionMixin, LoginRequiredMixin, TemplateView):

    template_name = "dashboard/home.html"
    module_permission = "administracion"

    def dispatch(self, request, *args, **kwargs):
        perfil = getattr(request.user, "perfil", None)
        if request.user.is_authenticated and es_navegador_movil(request) and (
            request.user.is_superuser or getattr(perfil, "administracion", False)
        ):
            return redirect("dashboard:hoy")
        print("Usuario:", request.user)
        print("Autenticado:", request.user.is_authenticated)

        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):

        context = super().get_context_data(**kwargs)

        hoy = timezone.localdate()

        inicio_semana = hoy - timedelta(days=hoy.weekday())

        fin_semana = inicio_semana + timedelta(days=6)



        servicios_por_vencer = []
        servicios_vencidos = []

        servicios = self.filtrar_por_sucursal_usuario(
            ServicioRecurrente.objects.filter(activo=True)
        )

        for servicio in servicios:

            pagado = PagoServicio.objects.filter(
                servicio=servicio,
                fecha_pago__year=hoy.year,
                fecha_pago__month=hoy.month,
            ).exists()

            if pagado:
                continue

            dias_restantes = servicio.dia_pago - hoy.day

            item = {
                "servicio": servicio,
                "dias_restantes": dias_restantes,
            }

            if dias_restantes < 0:
                servicios_vencidos.append(item)

            elif dias_restantes <= 5:
                servicios_por_vencer.append(item)

        anio = int(
            self.request.GET.get(
                "anio",
                hoy.year
            )
        )

        mes = int(
            self.request.GET.get(
                "mes",
                hoy.month
            )
        )

        sucursal_id = self.request.GET.get("sucursal")

        sucursales = self.get_sucursales_usuario()

        ventas_hoy = Venta.objects.filter(
            fecha_hora__date=hoy,
            estado=Venta.EstadoVenta.CONFIRMADA,
        )

        # ==========================================
        # PERMISOS DE SUCURSAL
        # ==========================================

        ventas_hoy = self.filtrar_por_sucursal_usuario(ventas_hoy)

        # ==========================================
        # FILTRO POR SUCURSAL
        # ==========================================

        if sucursal_id:

            sucursal = (
                sucursales
                .filter(
                    id=sucursal_id
                )
                .first()
            )

            if sucursal:

                ventas_hoy = ventas_hoy.filter(
                    sucursal=sucursal
                )


        # ==========================================
        # TOTALES DE HOY
        # ==========================================

        totales_hoy = ventas_hoy.aggregate(

            efectivo=Sum(
                "efectivo"
            ),

            tarjeta=Sum(
                "tarjeta"
            ),

            subtotal=Sum(
                "subtotal"
            ),

            descuentos=Sum(
                "descuento"
            ),

            total=Sum(
                "total"
            ),

            transacciones=Count(
                "id"
            ),

           
        )


        ventas_hoy_efectivo = (
            totales_hoy["efectivo"]
            or Decimal("0.00")
        )

        ventas_hoy_tarjeta = (
            totales_hoy["tarjeta"]
            or Decimal("0.00")
        )

        ventas_hoy_subtotal = (
            totales_hoy["subtotal"]
            or Decimal("0.00")
        )

        ventas_hoy_descuentos = (
            totales_hoy["descuentos"]
            or Decimal("0.00")
        )

        total_ventas_hoy = (
            totales_hoy["total"]
            or Decimal("0.00")
        )

        ventas_hoy_transacciones = (
            totales_hoy["transacciones"]
            or 0
        )

        

        





        ventas_semana = ResumenSemanal.objects.filter(
            fecha_inicio=inicio_semana,
            fecha_fin=fin_semana
        )

        ventas_semana = self.filtrar_por_sucursal_usuario(ventas_semana)

        if sucursal_id:
            sucursal = sucursales.filter(id=sucursal_id).first()

            if sucursal:
                ventas_semana = ventas_semana.filter(
                    sucursal=sucursal
                )

        totales_semana = ventas_semana.aggregate(
            efectivo=Sum("efectivo"),
            tarjeta=Sum("tarjeta")
        )

        ventas_semana_efectivo = (
            totales_semana["efectivo"]
            or Decimal("0.00")
        )

        ventas_semana_tarjeta = (
            totales_semana["tarjeta"]
            or Decimal("0.00")
        )

        total_ventas_semana = (
            ventas_semana_efectivo +
            ventas_semana_tarjeta
        )








        ultimo_dia = monthrange(
            anio,
            mes
        )[1]

        inicio_mes = date(
            anio,
            mes,
            1
        )

        fin_mes = date(
            anio,
            mes,
            ultimo_dia
        )
        #Mensual 
        ventas = VentaDiaria.objects.filter(
            fecha__range=[inicio_mes, fin_mes]
        )

        ventas = self.filtrar_por_sucursal_usuario(ventas)

        gastos = Gasto.objects.filter(
            fecha__range=[inicio_mes, fin_mes]
        )

        gastos = self.filtrar_por_sucursal_usuario(gastos)
        

        if sucursal_id:
            sucursal = sucursales.filter(id=sucursal_id).first()

            if sucursal:
                ventas = ventas.filter(sucursal=sucursal)
                gastos = gastos.filter(sucursal=sucursal)

        totales_ventas = ventas.aggregate(
            efectivo=Sum("efectivo"),
            tarjeta=Sum("tarjeta")
        )

        ventas_efectivo = (
            totales_ventas["efectivo"]
            or Decimal("0.00")
        )

        ventas_tarjeta = (
            totales_ventas["tarjeta"]
            or Decimal("0.0")
        )

        total_ventas = (
            ventas_efectivo +
            ventas_tarjeta
        )

        total_gastos = (
            gastos.aggregate(
                total=Sum("monto")
            )["total"]
            or Decimal("0")
        )

        utilidad = (
            total_ventas -
            total_gastos
        )

        margen = (
            utilidad / total_ventas * 100
        ) if total_ventas else Decimal("0.00")



        context["ventas_hoy_efectivo"] = ventas_hoy_efectivo
        context["ventas_hoy_tarjeta"] = ventas_hoy_tarjeta
        context["total_ventas_hoy"] = total_ventas_hoy





        context["ventas_semana_efectivo"] = ventas_semana_efectivo
        context["ventas_semana_tarjeta"] = ventas_semana_tarjeta
        context["total_ventas_semana"] = total_ventas_semana

        context["inicio_semana"] = inicio_semana
        context["fin_semana"] = fin_semana






        context["ventas_efectivo"] = ventas_efectivo
        context["ventas_tarjeta"] = ventas_tarjeta
        context["total_ventas"] = total_ventas
        context["total_gastos"] = total_gastos
        context["utilidad"] = utilidad
        context["margen"] = margen

        context["servicios_vencidos"] = servicios_vencidos
        context["servicios_por_vencer"] = servicios_por_vencer

        context["mes_seleccionado"] = mes
        context["anio_seleccionado"] = anio

        context["sucursales"] = sucursales

        context["sucursal_seleccionada"] = (
            int(sucursal_id)
            if sucursal_id
            else None
        )

        perfil = getattr(self.request.user, "perfil", None)
        context["mostrar_resumen_compra"] = (
            self.request.user.is_superuser or bool(perfil and perfil.administracion)
        )
        if context["mostrar_resumen_compra"]:
            tablas_compra = tablas_recomendacion_compra(sucursales, sucursal_id)
            context["resumen_compra"] = resumen_recomendaciones(tablas_compra)
            context["hay_insumos_configurados"] = bool(tablas_compra)

        context["cortes_automaticos_pendientes"] = self.filtrar_por_sucursal_usuario(
            CorteCaja.objects.filter(tipo=CorteCaja.Tipo.AUTOMATICO, verificado=False)
        ).select_related("sucursal").order_by("-fecha")[:20]

        return context
