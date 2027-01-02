from django.urls import path

from .views import (
    ResumenSemanalListView,
    ResumenSemanalCreateView,
    ResumenSemanalUpdateView,
    ResumenSemanalDeleteView,
    VentaDiariaListView,
    VentaDiariaCreateView,
    VentaDiariaUpdateView,
    VentaDiariaDeleteView,
    VentaDiariaCompletadaView,
    #Ventas 
    SolicitudAnulacionResolverView,
    VentaAnularView,
    VentaSolicitarAnulacionView,
    VentaCreateView, 
    VentaDetailView, 
    VentaListView, 
    VentaUpdateView,
    #POS - Punto de venta
    POSNuevaVentaView,
    POSCobroView,
    VerificarCorteAutomaticoView,
    POSVentaExitosaView,
    POSAbrirCajonView,
    POSMasView,
    POSTicketCorteJsonView,
    POSTicketCorteView,
    POSTicketVentaJsonView,
    POSTicketVentaView,
    POSTransaccionesView,
    POSResumenDiaView,
    CierreCajaView,
    POSCalcularPromocionesView,
    pos_service_worker,
    POSManifestView,
    POSSincronizarVentaView,
    DisponibilidadVariantesSucursalView,

    #Reportes
    ReporteCierreDiarioView,
    CierreDiarioFlowView,
   
)

app_name = "ventas"


urlpatterns = [

    path("lista",ResumenSemanalListView.as_view(),name="resumen_list"),
    path("nuevo/",ResumenSemanalCreateView.as_view(),name="resumen_create"),
    path("<int:pk>/editar/",ResumenSemanalUpdateView.as_view(),name="resumen_update"),
    path("<int:pk>/eliminar/",ResumenSemanalDeleteView.as_view(),name="resumen_delete"),
    #Ventas diarios que regitran los ingresos de cada sucursal
    path("ventas-diarias/",VentaDiariaListView.as_view(),name="venta_diaria_list",),
    path("ventas-diarias/nueva/",VentaDiariaCreateView.as_view(),name="venta_diaria_create",),
    #Venta diaria completada
    path("ventas-diarias/completada/", VentaDiariaCompletadaView.as_view(), name="venta_diaria_completada"),
    path("ventas-diarias/<int:pk>/editar/",VentaDiariaUpdateView.as_view(),name="venta_diaria_update",),
    path("ventas-diarias/<int:pk>/eliminar/",VentaDiariaDeleteView.as_view(),name="venta_diaria_delete",),

    #Ventas

    path("", VentaListView.as_view(), name="venta_list"),
    path("nueva/", VentaCreateView.as_view(), name="venta_create"),
    path("<int:pk>/", VentaDetailView.as_view(), name="venta_detail"),
    path("<int:pk>/editar/", VentaUpdateView.as_view(), name="venta_update"),
    path("<int:pk>/anular/", VentaAnularView.as_view(), name="venta_anular"),
    path("<int:pk>/solicitar-anulacion/", VentaSolicitarAnulacionView.as_view(), name="venta_solicitar_anulacion"),
    path("solicitudes-anulacion/<int:pk>/resolver/", SolicitudAnulacionResolverView.as_view(), name="solicitud_anulacion_resolver"),

 


    #POS 
    path("pos/", POSNuevaVentaView.as_view(), name="pos_nueva_venta"),
    path("pos/offline-sw.js", pos_service_worker, name="pos_offline_sw"),
    path("pos/manifest.webmanifest", POSManifestView.as_view(), name="pos_manifest"),
    path("pos/sincronizar/", POSSincronizarVentaView.as_view(), name="pos_sincronizar"),
    path("pos/cobro/", POSCobroView.as_view(), name="pos_cobro"),
    path("pos/exito/<int:venta_id>/", POSVentaExitosaView.as_view(), name="pos_exito"),
    path("pos/ticket/<int:venta_id>/", POSTicketVentaView.as_view(), name="pos_ticket_venta"),
    path("pos/ticket/<int:venta_id>/json/", POSTicketVentaJsonView.as_view(), name="pos_ticket_venta_json"),
    path("pos/transacciones/",POSTransaccionesView.as_view(),name="pos_transacciones"),
    path("pos/mas/",POSMasView.as_view(),name="pos_mas"),
    path("pos/resumen-dia/",POSResumenDiaView.as_view(),name="pos_resumen_dia"),
    path("pos/cierre-caja/",CierreCajaView.as_view(),name="cierre_caja",),
    path("pos/cortes/<int:corte_id>/verificar/", VerificarCorteAutomaticoView.as_view(), name="verificar_corte_automatico"),
    path("pos/cortes/<int:corte_id>/ticket/", POSTicketCorteView.as_view(), name="pos_ticket_corte"),
    path("pos/cortes/<int:corte_id>/ticket/json/", POSTicketCorteJsonView.as_view(), name="pos_ticket_corte_json"),
    path("pos/cajon/abrir/", POSAbrirCajonView.as_view(), name="pos_abrir_cajon"),
    path("pos/calcular-promociones/",POSCalcularPromocionesView.as_view(),name="pos_calcular_promociones",
),
    path("pos/disponibilidad/", DisponibilidadVariantesSucursalView.as_view(), name="disponibilidad_variantes"),


    #Reportes

    path("reportes/cierre-diario/<int:sucursal_id>/<str:fecha>/",ReporteCierreDiarioView.as_view(),name="reporte_cierre_diario",),
    path("pos/cierre-diario/", CierreDiarioFlowView.as_view(), name="cierre_diario_flow"),
    


 

]
