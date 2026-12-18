from django.urls import path

from .views import (
    ProveedorListView,
    ProveedorCreateView,
    ProveedorUpdateView,
    ProveedorDeleteView,
    CuentaPorPagarListView,
    CuentaPorPagarCreateView,
    CuentaPorPagarUpdateView,
    CuentaPorPagarDeleteView,
    RegistrarPagoCuentaView,
    CuentaPorPagarDetailView,
    ProgramarPagosView,
    RecomendacionesCompraView,
)

app_name = "compras"

urlpatterns = [
    path("que-pedir-hoy/", RecomendacionesCompraView.as_view(), name="recomendaciones"),

    path(
        "proveedores/",
        ProveedorListView.as_view(),
        name="proveedor_list",
    ),

    path(
        "proveedores/nuevo/",
        ProveedorCreateView.as_view(),
        name="proveedor_create",
    ),

    path(
        "proveedores/<int:pk>/editar/",
        ProveedorUpdateView.as_view(),
        name="proveedor_update",
    ),

    path(
        "proveedores/<int:pk>/eliminar/",
        ProveedorDeleteView.as_view(),
        name="proveedor_delete",
    ),

    path("cuentas/",CuentaPorPagarListView.as_view(),name="cuenta_list",),

    path(
        "cuentas/nueva/",
        CuentaPorPagarCreateView.as_view(),
        name="cuenta_create",
    ),

    path(
    "cuentas/<int:pk>/",
    CuentaPorPagarDetailView.as_view(),
    name="cuenta_detail",
    ),


    path(
        "cuentas/<int:pk>/eliminar/",
        CuentaPorPagarDeleteView.as_view(),
        name="cuenta_delete",
    ),

    path("cuentas/<int:pk>/edit/",CuentaPorPagarUpdateView.as_view(),name="cuenta_edit",),

    path("cuentas/pagar/<int:pk>/<int:programacion_id>/",RegistrarPagoCuentaView.as_view(),name="registrar_pago_cuenta",),

    path("cuentas/pagar/<int:pk>/",RegistrarPagoCuentaView.as_view(),name="cuenta_pagar",),

    path("cuentas/<int:pk>/programar/",ProgramarPagosView.as_view(),name="programar_pagos"),









]
