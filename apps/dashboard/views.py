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
from apps.compras.models import ConfiguracionCompraInsumo
from apps.compras.services_recomendacion import sugerencia_compra_centralizada

from django.db.models import (
    Sum,
    Count,
    Avg,
)



class DashboardView(ModulePermissionMixin,SucursalPermissionMixin, LoginRequiredMixin, TemplateView):

    template_name = "dashboard/home.html"
    module_permission = "administracion"

    def get_recomendaciones_compra(self, sucursales, sucursal_seleccionada):
        permitidas = list(sucursales.filter(activa=True).select_related("empresa"))
        permitidas_ids = {s.pk for s in permitidas}
        if sucursal_seleccionada:
            seleccion = next((s for s in permitidas if str(s.pk) == str(sucursal_seleccionada)), None)
            if seleccion:
                permitidas = [s for s in permitidas if s.empresa_id == seleccion.empresa_id]

        configuraciones = (ConfiguracionCompraInsumo.objects
            .filter(sucursal__in=permitidas)
            .select_related("variante__producto", "sucursal__empresa")
            .order_by("sucursal__empresa_id", "variante__producto__nombre", "variante__nombre"))
        grupos = {}
        for configuracion in configuraciones:
            clave = (configuracion.sucursal.empresa_id, configuracion.variante_id)
            grupos[clave] = configuracion.variante

        recomendaciones = []
        for (empresa_id, _), variante in grupos.items():
            if empresa_id is None:
                recomendaciones.append({
                    "variante": variante,
                    "empresa": None,
                    "sucursales": [],
                    "motivo_revision": "Asignar las sucursales a una empresa para consolidar la compra.",
                })
                continue
            todas = list(Sucursal.objects.filter(empresa_id=empresa_id, activa=True).order_by("nombre"))
            if any(s.pk not in permitidas_ids for s in todas):
                recomendaciones.append({
                    "variante": variante,
                    "empresa": todas[0].empresa if todas else None,
                    "sucursales": [],
                    "motivo_revision": "Se requiere acceso a todas las sucursales de la empresa para consolidar.",
                })
                continue
            recomendacion = sugerencia_compra_centralizada(todas, variante)
            recomendacion["empresa"] = todas[0].empresa
            recomendaciones.append(recomendacion)
        return recomendaciones

    def dispatch(self, request, *args, **kwargs):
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

        context["recomendaciones_compra"] = self.get_recomendaciones_compra(
            sucursales, sucursal_id,
        )
        perfil = getattr(self.request.user, "perfil", None)
        context["puede_ajustar_inventario"] = (
            self.request.user.is_superuser or bool(perfil and perfil.inventario)
        )
        context["puede_registrar_cuenta"] = (
            self.request.user.is_superuser or bool(perfil and perfil.finanzas)
        )

        context["cortes_automaticos_pendientes"] = self.filtrar_por_sucursal_usuario(
            CorteCaja.objects.filter(tipo=CorteCaja.Tipo.AUTOMATICO, verificado=False)
        ).select_related("sucursal").order_by("-fecha")[:20]

        return context
