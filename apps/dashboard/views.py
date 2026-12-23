from calendar import monthrange
from decimal import Decimal
from datetime import datetime, time, timedelta, date
from django.utils import timezone
from django.db.models import Sum, Count, Avg, Q
from django.db.models.functions import TruncHour
from django.views.generic import TemplateView
from apps.gastos.models import Gasto
from apps.inventario.models import Producto
from apps.ventas.models import ResumenSemanal, VentaDiaria, Venta, CorteCaja
from apps.ventas.services import (
    integrar_toppings_reporte,
    productos_vendidos_periodo,
    toppings_vendidos_periodo,
)
from apps.sucursales.acceso import sucursales_operativas
from apps.sucursales.models import Sucursal
from apps.servicios.models import ServicioRecurrente, PagoServicio
from django.contrib.auth.mixins import LoginRequiredMixin
from apps.core.mixins import SucursalPermissionMixin, ModulePermissionMixin
from apps.compras.queries_recomendacion import resumen_recomendaciones, tablas_recomendacion_compra

from django.core.exceptions import PermissionDenied
from django.http import HttpResponseBadRequest
from django.shortcuts import render, redirect
from apps.core.mobile import es_ipad, es_navegador_movil


class VentasHoyView(ModulePermissionMixin, SucursalPermissionMixin, LoginRequiredMixin, TemplateView):
    module_permission = "administracion"
    template_name = "dashboard/hoy.html"
    SECCIONES = {
        "resumen": "dashboard/hoy_resumen.html",
        "sucursales": "dashboard/hoy_sucursales.html",
        "transacciones": "dashboard/hoy_transacciones.html",
    }

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not request.user.is_superuser:
            perfil = getattr(request.user, "perfil", None)
            if not perfil or not perfil.administracion:
                raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    @staticmethod
    def _construir_graficas_hoy(sucursales_hoy, ventas, seleccion, ahora, hay_tickets):
        cero = Decimal("0.00")
        centavos = Decimal("0.01")

        sucursales_grafica = (
            [item for item in sucursales_hoy if str(item["sucursal"].pk) == seleccion]
            if seleccion
            else sucursales_hoy
        )
        labels_sucursales = [item["sucursal"].nombre for item in sucursales_grafica]
        totales_sucursales = [
            (item["total"] or cero).quantize(centavos)
            for item in sucursales_grafica
        ]
        grafica_sucursales = {
            "type": "bar",
            "currency": "MXN",
            "datasetLabel": "Ventas hoy",
            "labels": labels_sucursales,
            "values": [float(monto) for monto in totales_sucursales],
            "has_data": any(monto > cero for monto in totales_sucursales),
        }

        tz = timezone.get_current_timezone()
        hora_actual = ahora.hour
        totales_por_hora = {hora: cero for hora in range(hora_actual + 1)}

        if hay_tickets:
            agrupado_horas = (
                ventas.annotate(hora=TruncHour("fecha_hora", tzinfo=tz))
                .values("hora")
                .annotate(total_hora=Sum("total"))
            )
            for fila in agrupado_horas:
                hora_dt = fila["hora"]
                if hora_dt is None:
                    continue
                hora_local = hora_dt.astimezone(tz) if timezone.is_aware(hora_dt) else hora_dt
                if 0 <= hora_local.hour <= hora_actual:
                    totales_por_hora[hora_local.hour] += fila["total_hora"] or cero

        labels_horas = [f"{hora:02d}:00" for hora in range(hora_actual + 1)]
        totales_horas_ordenados = [
            totales_por_hora[hora].quantize(centavos)
            for hora in range(hora_actual + 1)
        ]
        grafica_horas = {
            "type": "line",
            "currency": "MXN",
            "datasetLabel": "Ventas por hora",
            "labels": labels_horas,
            "values": [float(monto) for monto in totales_horas_ordenados],
            "has_data": any(monto > cero for monto in totales_horas_ordenados),
            "hora_hasta": f"{hora_actual:02d}:00",
        }
        return grafica_sucursales, grafica_horas

    @staticmethod
    def _productos_vendidos_hoy(sucursales, hoy):
        total_unidades = Decimal("0.00")
        productos_acumulados = {}

        for sucursal in sucursales:
            productos_suc = productos_vendidos_periodo(sucursal, hoy, hoy)
            total_unidades += sum(
                (producto["cantidad"] for producto in productos_suc),
                Decimal("0.00"),
            )
            try:
                toppings_suc = toppings_vendidos_periodo(sucursal, hoy, hoy)
            except (Producto.DoesNotExist, Producto.MultipleObjectsReturned):
                toppings_suc = []
            productos_suc = integrar_toppings_reporte(productos_suc, toppings_suc)

            for producto in productos_suc:
                clave_prod = producto["producto_id"]
                if clave_prod not in productos_acumulados:
                    productos_acumulados[clave_prod] = {
                        "producto_id": clave_prod,
                        "nombre": producto["nombre"],
                        "cantidad": Decimal("0.00"),
                        "es_topping": bool(producto.get("es_topping")),
                        "variantes": {},
                    }
                acum_prod = productos_acumulados[clave_prod]
                acum_prod["cantidad"] += producto["cantidad"]
                if producto.get("es_topping"):
                    acum_prod["es_topping"] = True

                for variante in producto["variantes"]:
                    clave_var = variante["variante_id"]
                    if clave_var not in acum_prod["variantes"]:
                        acum_prod["variantes"][clave_var] = {
                            "variante_id": clave_var,
                            "nombre": variante["nombre"],
                            "cantidad": Decimal("0.00"),
                            "cantidad_independiente": Decimal("0.00"),
                            "cantidad_modificador": Decimal("0.00"),
                        }
                    acum_var = acum_prod["variantes"][clave_var]
                    acum_var["cantidad"] += variante["cantidad"]
                    acum_var["cantidad_independiente"] += variante.get("cantidad_independiente", Decimal("0.00"))
                    acum_var["cantidad_modificador"] += variante.get("cantidad_modificador", Decimal("0.00"))

        productos = []
        for producto in productos_acumulados.values():
            producto["variantes"] = sorted(
                producto["variantes"].values(),
                key=lambda item: (-item["cantidad"], item["nombre"]),
            )
            productos.append(producto)
        productos.sort(key=lambda item: (-item["cantidad"], item["nombre"]))
        return productos, total_unidades

    def get(self, request, *args, **kwargs):
        if es_ipad(request) and request.GET.get("fragmento") != "1":
            return redirect("dashboard:home")

        seccion = request.GET.get("seccion") or "resumen"
        if seccion not in self.SECCIONES:
            seccion = "resumen"

        sucursales = list(
            sucursales_operativas(self.get_sucursales_usuario()).order_by("nombre", "pk")
        )
        sucursal_ids = [s.pk for s in sucursales]
        seleccion = request.GET.get("sucursal", "")
        if seleccion and not any(str(s.pk) == seleccion for s in sucursales):
            return HttpResponseBadRequest("Sucursal no autorizada")

        ahora = timezone.localtime()
        hoy = ahora.date()
        inicio_dia = timezone.make_aware(datetime.combine(hoy, time.min))
        fin_dia = timezone.make_aware(datetime.combine(hoy + timedelta(days=1), time.min))

        ventas_dia = self.filtrar_por_sucursal_usuario(
            Venta.objects.filter(
                fecha_hora__gte=inicio_dia,
                fecha_hora__lt=fin_dia,
                sucursal_id__in=sucursal_ids,
            )
        )
        ventas_confirmadas = ventas_dia.filter(estado=Venta.EstadoVenta.CONFIRMADA)

        cero = Decimal("0.00")
        agregados_sucursal = {
            fila["sucursal_id"]: fila
            for fila in ventas_confirmadas.values("sucursal_id").annotate(
                total_neto=Sum("total"),
                tickets=Count("pk"),
                total_efectivo=Sum("efectivo"),
                total_tarjeta=Sum("tarjeta"),
                total_otros=Sum("total", filter=Q(metodo_pago=Venta.MetodoPago.OTRO)),
            )
        }
        lista = []
        for s in sucursales:
            fila = agregados_sucursal.get(s.pk) or {}
            total = fila.get("total_neto") or cero
            tickets = fila.get("tickets") or 0
            lista.append({
                "sucursal": s,
                "total": total,
                "efectivo": fila.get("total_efectivo") or cero,
                "tarjeta": fila.get("total_tarjeta") or cero,
                "otros": fila.get("total_otros") or cero,
                "tickets": tickets,
                "promedio": total / tickets if tickets else cero,
            })
        lista.sort(key=lambda item: (-item["total"], item["sucursal"].nombre))

        contenido_template = self.SECCIONES[seccion]
        contexto = {
            "seccion": seccion,
            "contenido_template": contenido_template,
            "sucursales_hoy": lista,
            "seleccion": seleccion,
            "actualizado": ahora,
        }

        if seccion == "resumen":
            ventas = ventas_confirmadas.filter(sucursal_id=seleccion) if seleccion else ventas_confirmadas
            agregado = ventas.aggregate(
                total_neto=Sum("total"),
                tickets=Count("pk"),
                descuentos=Sum("descuento"),
                total_efectivo=Sum("efectivo"),
                total_tarjeta=Sum("tarjeta"),
                total_otros=Sum("total", filter=Q(metodo_pago=Venta.MetodoPago.OTRO)),
            )
            tickets = agregado["tickets"] or 0
            total = agregado["total_neto"] or cero
            contexto["resumen"] = {
                "total": total,
                "tickets": tickets,
                "descuentos": agregado["descuentos"] or cero,
                "efectivo": agregado["total_efectivo"] or cero,
                "tarjeta": agregado["total_tarjeta"] or cero,
                "otros": agregado["total_otros"] or cero,
                "promedio": total / tickets if tickets else cero,
            }
            grafica_sucursales, grafica_horas = self._construir_graficas_hoy(
                sucursales_hoy=lista,
                ventas=ventas,
                seleccion=seleccion,
                ahora=ahora,
                hay_tickets=tickets > 0,
            )
            contexto["grafica_sucursales"] = grafica_sucursales
            contexto["grafica_horas"] = grafica_horas
        elif seccion == "sucursales":
            sucursales_consulta = (
                [s for s in sucursales if str(s.pk) == seleccion]
                if seleccion
                else sucursales
            )
            productos_hoy, total_unidades = self._productos_vendidos_hoy(sucursales_consulta, hoy)
            contexto["productos_hoy"] = productos_hoy
            contexto["total_unidades"] = total_unidades
        elif seccion == "transacciones":
            ventas_tx = ventas_dia.filter(sucursal_id=seleccion) if seleccion else ventas_dia
            contexto["transacciones"] = list(
                ventas_tx.select_related("sucursal")
                .prefetch_related("detalles__modificadores")
                .order_by("-fecha_hora", "-pk")
            )

        if request.GET.get("fragmento") == "1":
            return render(request, contenido_template, contexto)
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



        sucursales_todas = self.get_sucursales_usuario()
        sucursales = sucursales_operativas(sucursales_todas)

        sucursal_servicio_id = self.request.GET.get("sucursal_servicio")
        sucursal_servicio = (
            sucursales_todas.filter(id=sucursal_servicio_id).first()
            if sucursal_servicio_id and str(sucursal_servicio_id).isdigit()
            else None
        )

        servicios_por_vencer = []
        servicios_vencidos = []

        servicios = (
            ServicioRecurrente.objects.filter(
                activo=True,
                sucursal__in=sucursales_todas,
            )
            .select_related("sucursal")
        )
        if sucursal_servicio:
            servicios = servicios.filter(sucursal=sucursal_servicio)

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
        sucursal_filtro = (
            sucursales.filter(id=sucursal_id).first()
            if sucursal_id and str(sucursal_id).isdigit()
            else None
        )

        ventas_hoy = Venta.objects.filter(
            fecha_hora__date=hoy,
            estado=Venta.EstadoVenta.CONFIRMADA,
            sucursal__in=sucursales,
        )

        # ==========================================
        # FILTRO POR SUCURSAL
        # ==========================================

        if sucursal_filtro:
            ventas_hoy = ventas_hoy.filter(
                sucursal=sucursal_filtro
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
            fecha_fin=fin_semana,
            sucursal__in=sucursales,
        )

        if sucursal_filtro:
            ventas_semana = ventas_semana.filter(
                sucursal=sucursal_filtro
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
            fecha__range=[inicio_mes, fin_mes],
            sucursal__in=sucursales,
        )

        gastos = Gasto.objects.filter(
            fecha__range=[inicio_mes, fin_mes],
            sucursal__in=sucursales,
        )

        if sucursal_filtro:
            ventas = ventas.filter(sucursal=sucursal_filtro)
            gastos = gastos.filter(sucursal=sucursal_filtro)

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
        context["sucursales_servicios"] = sucursales_todas

        context["sucursal_seleccionada"] = (
            sucursal_filtro.id
            if sucursal_filtro
            else None
        )
        context["sucursal_servicio_seleccionada"] = (
            sucursal_servicio.id
            if sucursal_servicio
            else None
        )

        perfil = getattr(self.request.user, "perfil", None)
        context["mostrar_resumen_compra"] = (
            self.request.user.is_superuser or bool(perfil and perfil.administracion)
        )
        if context["mostrar_resumen_compra"]:
            tablas_compra = tablas_recomendacion_compra(
                sucursales,
                sucursal_filtro.id if sucursal_filtro else None,
            )
            context["resumen_compra"] = resumen_recomendaciones(tablas_compra)
            context["hay_insumos_configurados"] = bool(tablas_compra)

        context["cortes_automaticos_pendientes"] = (
            CorteCaja.objects.filter(
                tipo=CorteCaja.Tipo.AUTOMATICO,
                verificado=False,
                sucursal__in=sucursales,
            )
            .select_related("sucursal")
            .order_by("-fecha")[:20]
        )

        return context
