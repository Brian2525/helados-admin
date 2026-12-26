"""
URL configuration for helados project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from apps.core.agente.views import ChatView
from apps.core.views import inicio, capacitacion
from django.conf import settings

from django.conf.urls.static import static



urlpatterns = [
    path('admin/', admin.site.urls),
    path('agente/', ChatView.as_view(), name='agente'),
    path('dashboard/', include('apps.dashboard.urls')),
    path('', inicio, name='inicio'),
    path('capacitacion/', capacitacion, name='capacitacion'),
    path('capacitacion/<slug:slug>/', capacitacion, name='capacitacion_guia'),
    path('accounts/', include("django.contrib.auth.urls")),
    path('sucursales/', include('apps.sucursales.urls', namespace='sucursales')),
    path('usuarios/', include('apps.usuarios.urls', namespace='usuarios')),
    path('gastos/', include('apps.gastos.urls', namespace='gastos')),
    path('ventas/', include('apps.ventas.urls')),
    path('servicios/', include('apps.servicios.urls')),
    path('compras/', include('apps.compras.urls', namespace='compras')),
    path('inventario/', include('apps.inventario.urls', namespace='inventario')),
    path('feedback/', include ('apps.feedback.urls', namespace='feedback')),
    path('reportes/', include('apps.reportes.urls', namespace='reportes')),
    path('nomina/', include('apps.nomina.urls', namespace='nomina')),]
    
if settings.DEBUG:
        urlpatterns += static(
            settings.MEDIA_URL,
            document_root=settings.MEDIA_ROOT,
        )

