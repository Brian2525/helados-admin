import uuid

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import OperationalError
from django.http import HttpResponseBadRequest
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache

from apps.core.mixins import SucursalActivaMixin, SucursalPermissionMixin
from apps.sucursales.acceso import empresa_activa
from .herramientas import HERRAMIENTAS
from .services import Estado, procesar


@method_decorator(never_cache, name="dispatch")
class ChatView(LoginRequiredMixin, SucursalPermissionMixin, SucursalActivaMixin, View):
    http_method_names = ["get", "post"]

    def chat(self, request):
        sucursal = request.sucursal_activa
        empresa = empresa_activa(request)
        if not empresa or empresa.pk != sucursal.empresa_id:
            raise PermissionDenied
        disponibles = {
            nombre: h for nombre, h in HERRAMIENTAS.items()
            if h.autorizada(request.user, sucursal)
        }
        if not disponibles:
            raise PermissionDenied

        # Vincular el formulario al contexto evita operar desde una pestaña obsoleta.
        salt = f"agente:{request.user.pk}:{empresa.pk}:{sucursal.pk}"
        contexto = {
            "sucursal": sucursal, "empresa": empresa,
            "token": signing.dumps([str(uuid.uuid4()), False], salt=salt),
        }
        if request.method == "POST":
            try:
                identificador, confirmar = signing.loads(
                    request.POST.get("token", ""), salt=salt, max_age=900,
                )
            except signing.BadSignature:
                return HttpResponseBadRequest("Solicitud vencida o inválida. Vuelve a abrir el asistente.")
            mensaje = request.POST.get("mensaje", "").strip()
            if not confirmar and not 1 <= len(mensaje) <= 1000:
                return HttpResponseBadRequest("Escribe entre 1 y 1000 caracteres.")
            contexto["mensaje"] = "Confirmar operación" if confirmar else mensaje
            try:
                op = procesar(request.user, sucursal, identificador, mensaje, confirmar, disponibles)
            except OperationalError:
                contexto.update(error="Servicio ocupado. Reintenta la misma solicitud.",
                                token=request.POST["token"], reintentar=True)
                return render(request, "agente/chat.html", contexto, status=503)
            contexto["operacion"] = op
            if op.estado == Estado.PENDIENTE:
                contexto["descripcion"] = disponibles[op.herramienta].descripcion
                contexto["confirmacion"] = signing.dumps([identificador, True], salt=salt)
            elif op.estado == Estado.ERROR:
                contexto["error"] = op.respuesta
        return render(request, "agente/chat.html", contexto)

    get = post = chat
