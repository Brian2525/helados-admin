from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.http import FileResponse, Http404
from django.core.exceptions import PermissionDenied
from .capacitacion import guias_disponibles, perfiles_capacitacion
from .mobile import es_navegador_movil


@login_required
def inicio(request):

    user = request.user

    perfil = getattr(user, "perfil", None)
    if es_navegador_movil(request) and (user.is_superuser or getattr(perfil, "administracion", False)):
        return redirect("dashboard:hoy")

    if user.is_superuser:
        return redirect("dashboard:home")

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


@login_required
def capacitacion(request, slug=None):
    if not perfiles_capacitacion(request.user):
        raise PermissionDenied
    guias = guias_disponibles(request.user)
    if slug is not None:
        guia = guias.get(slug)
        if guia is None:
            raise Http404
        archivo = guia.get("archivo")
        contenido = archivo.open("rb") if archivo else guia["ruta"].open("rb")
        respuesta = FileResponse(contenido, content_type="application/pdf")
        respuesta["Content-Disposition"] = "inline"
        respuesta["X-Content-Type-Options"] = "nosniff"
        respuesta["X-Frame-Options"] = "SAMEORIGIN"
        return respuesta
    return render(request, "core/capacitacion.html", {
        "guias": guias.values(),
        "perfil_ventas": request.user.is_superuser or getattr(
            getattr(request.user, "perfil", None), "ventas", False
        ),
    })
# Create your views here.
