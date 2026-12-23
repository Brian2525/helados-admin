from django.urls import path

from .views import formulario_usuario, lista_usuarios

app_name = "usuarios"

urlpatterns = [
    path("", lista_usuarios, name="lista"),
    path("nuevo/", formulario_usuario, name="nuevo"),
    path("<int:empresa_id>/<int:pk>/editar/", formulario_usuario, name="editar"),
]
