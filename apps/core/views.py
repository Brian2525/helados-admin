from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


@login_required
def inicio(request):

    user = request.user

    if user.is_superuser:
        return redirect("dashboard:home")

    perfil = getattr(user, "perfil", None)

    if getattr(perfil, "administracion", False):
        return redirect(
            "dashboard:home"
        )

    if getattr(perfil, "ventas", False):
        return redirect(
            "ventas:pos_nueva_venta"
        )

    if getattr(perfil, "gastos", False):
        return redirect(
            "gastos:create"
        )

    if getattr(perfil, "inventario", False):
        return redirect(
            "inventario:producto_list"
        )

    if getattr(perfil, "nomina", False):
        return redirect(
            "nomina:historial"
        )

    return redirect("sucursales:empresas")
# Create your views here.
