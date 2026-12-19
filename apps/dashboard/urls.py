# apps/dashboard/urls.py

from django.urls import path

from .views import DashboardView, VentasHoyView

app_name = "dashboard"

urlpatterns = [path("", DashboardView.as_view(), name="home"),
               path("hoy/", VentasHoyView.as_view(), name="hoy")]
