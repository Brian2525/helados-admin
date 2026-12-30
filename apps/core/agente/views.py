import uuid

from decimal import Decimal

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import OperationalError
from django.http import HttpResponseBadRequest
from django.shortcuts import render
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_sameorigin

from apps.core.mixins import SucursalActivaMixin, SucursalPermissionMixin
from apps.sucursales.acceso import empresa_activa
from .herramientas import (
    HERRAMIENTAS, categorias_gasto_disponibles, referencia_operacion, resumen_operacion,
)
from apps.inventario.models import VarianteProducto
from apps.inventario.services import existencia_teorica_diaria
from .services import Estado, procesar


CLAVE_CONTEXTO = "agente_referencia"
VIGENCIA_CONTEXTO = 900


HERRAMIENTAS_MODO = {
    "gastos": {"registrar_gastos_lote", "registrar_gasto", "listar_categorias_gasto"},
    "cuentas_por_pagar": {"registrar_cuenta_por_pagar", "listar_cuentas_por_pagar"},
    "servicios": {"registrar_servicio_recurrente"},
    "cierre_caja": {"consultar_estado_cierre_caja", "registrar_corte_caja"},
    "cierre_inventario": {"consultar_pendientes_cierre_inventario", "registrar_cierre_inventario_lote"},
    "caja_chica": {"registrar_gasto_caja_chica"},
    "inventario": {
        "listar_productos", "consultar_existencias", "listar_variantes",
        "recibir_existencias", "preparar_mercancia", "registrar_merma",
        "crear_producto_con_existencias",
    },
}


def modos_disponibles(disponibles):
    opciones = [(
        "auto",
        "Automático",
        "Escribe una consulta o instrucción. Ej.: ¿Cuántos mordiscones quedan? o Hielo $80",
    )]
    if set(disponibles) & HERRAMIENTAS_MODO["caja_chica"]:
        opciones.append((
            "caja_chica",
            "Caja chica",
            "¿Qué gasto de caja chica quieres registrar? Ej.: Hielo $80 bolsa de hielo",
        ))
    if set(disponibles) & HERRAMIENTAS_MODO["gastos"]:
        opciones.append((
            "gastos",
            "Gastos (uno o varios)",
            "Registra los gastos de sucursal: compra de mercancía, pago de nómina, pago de servicios, etc.",
        ))
    if set(disponibles) & HERRAMIENTAS_MODO["cuentas_por_pagar"]:
        opciones.append((
            "cuentas_por_pagar",
            "Cuentas por pagar",
            "Registra un pendiente de pago: proveedor, categoría, concepto, monto y fecha de vencimiento.",
        ))
    if set(disponibles) & HERRAMIENTAS_MODO["servicios"]:
        opciones.append((
            "servicios",
            "Servicios recurrentes",
            "Ej.: Servicio Internet mensual, categoría Telecomunicaciones, $600, día de pago 15",
        ))
    if set(disponibles) & HERRAMIENTAS_MODO["cierre_caja"]:
        opciones.append((
            "cierre_caja",
            "Cierre de caja",
            "Ej.: ¿Cómo va el cierre de caja? o Cierre de caja, conté $4250 en efectivo",
        ))
    if set(disponibles) & HERRAMIENTAS_MODO["cierre_inventario"]:
        opciones.append((
            "cierre_inventario",
            "Cierre de inventario",
            "Ej.: ¿Qué falta por contar hoy? o pega conteos: Mordiscon vainilla 12, Barquillos 8",
        ))
    if set(disponibles) & HERRAMIENTAS_MODO["inventario"]:
        placeholder_inv = (
            "Agrega o prepara inventario, consulta existencias o crea un producto nuevo."
            if "crear_producto_con_existencias" in disponibles
            else "Agrega inventario o prepara inventario. Ej.: Recibe 5 unidades de Mordiscon vainilla"
        )
        opciones.append(("inventario", "Inventario", placeholder_inv))
    return opciones


def filtrar_por_modo(disponibles, modo):
    if modo in HERRAMIENTAS_MODO:
        return {
            nombre: herramienta
            for nombre, herramienta in disponibles.items()
            if nombre in HERRAMIENTAS_MODO[modo]
        }
    return disponibles


def referencia_reciente(request, sucursal):
    referencia = request.session.get(CLAVE_CONTEXTO)
    if (not isinstance(referencia, dict)
            or referencia.get("usuario_id") != request.user.pk
            or referencia.get("empresa_id") != sucursal.empresa_id
            or referencia.get("sucursal_id") != sucursal.pk
            or not isinstance(referencia.get("creada"), (int, float))
            or not 0 <= timezone.now().timestamp() - referencia["creada"] <= VIGENCIA_CONTEXTO):
        request.session.pop(CLAVE_CONTEXTO, None)
        return None
    return {clave: referencia[clave] for clave in ("producto", "variante", "unidad") if referencia.get(clave)}


@method_decorator(xframe_options_sameorigin, name="dispatch")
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
        referencia = referencia_reciente(request, sucursal)
        opciones_modo = modos_disponibles(disponibles)
        modos_validos = {codigo for codigo, _, _ in opciones_modo}
        modo_actual = request.POST.get("modo", "auto") if request.method == "POST" else "auto"
        if modo_actual not in modos_validos:
            modo_actual = "auto"
        placeholder_actual = next(
            placeholder for codigo, _, placeholder in opciones_modo if codigo == modo_actual
        )

        # Vincular el formulario al contexto evita operar desde una pestaña obsoleta.
        embed = (request.GET.get("embed") == "1") or (request.POST.get("embed") == "1")
        salt = f"agente:{request.user.pk}:{empresa.pk}:{sucursal.pk}"
        contexto = {
            "sucursal": sucursal, "empresa": empresa,
            "token": signing.dumps([str(uuid.uuid4()), False], salt=salt),
            "referencia": referencia,
            "modos": opciones_modo,
            "modo_actual": modo_actual,
            "placeholder_actual": placeholder_actual,
            "embed": embed,
            "base_template": "agente/base_embed.html" if embed else "core/base_dashboard.html",
        }
        if request.method == "POST" and request.POST.get("olvidar_referencia") == "1":
            request.session.pop(CLAVE_CONTEXTO, None)
            contexto["referencia"] = None
            return render(request, "agente/chat.html", contexto)
        if request.method == "POST":
            try:
                identificador, confirmar = signing.loads(
                    request.POST.get("token", ""), salt=salt, max_age=900,
                )
            except signing.BadSignature:
                return HttpResponseBadRequest("Solicitud vencida o inválida. Vuelve a abrir el asistente.")
            mensaje = request.POST.get("mensaje", "").strip()
            if not confirmar and not 1 <= len(mensaje) <= 2000:
                return HttpResponseBadRequest("Escribe entre 1 y 2000 caracteres.")
            overrides_gastos = {
                clave[len("categoria_"):]: valor
                for clave, valor in request.POST.items()
                if clave.startswith("categoria_") and clave[len("categoria_"):].isdigit()
            } if confirmar else None
            contexto["mensaje"] = "Confirmar operación" if confirmar else mensaje
            disponibles_solicitud = (
                disponibles if confirmar else filtrar_por_modo(disponibles, modo_actual)
            )
            referencia_solicitud = None if modo_actual == "gastos" else referencia
            try:
                op = procesar(
                    request.user, sucursal, identificador, mensaje, confirmar,
                    disponibles_solicitud, referencia_solicitud, overrides_gastos=overrides_gastos,
                )
            except OperationalError:
                contexto.update(error="Servicio ocupado. Reintenta la misma solicitud.",
                                token=request.POST["token"], reintentar=True)
                return render(request, "agente/chat.html", contexto, status=503)
            contexto["operacion"] = op
            if op.estado == Estado.COMPLETADA:
                nueva_referencia = referencia_operacion(op, sucursal)
                previa = request.session.get(CLAVE_CONTEXTO, {})
                if op.creada.timestamp() >= previa.get("operacion_creada", 0):
                    if nueva_referencia:
                        request.session[CLAVE_CONTEXTO] = {
                            **nueva_referencia, "usuario_id": request.user.pk,
                            "empresa_id": empresa.pk, "sucursal_id": sucursal.pk,
                            "creada": timezone.now().timestamp(),
                            "operacion_creada": op.creada.timestamp(),
                        }
                    else:
                        request.session.pop(CLAVE_CONTEXTO, None)
                contexto["referencia"] = referencia_reciente(request, sucursal)
            if op.estado == Estado.PENDIENTE:
                contexto["descripcion"] = disponibles[op.herramienta].descripcion
                contexto["confirmacion"] = signing.dumps([identificador, True], salt=salt)
                if op.herramienta == "registrar_gastos_lote":
                    gastos = op.argumentos.get("gastos") or []
                    contexto["lote_gastos"] = [
                        {
                            "indice": indice,
                            "descripcion": item.get("descripcion", ""),
                            "categoria": item.get("categoria", ""),
                            "monto": item.get("monto", "0.00"),
                            "fecha": item.get("fecha", ""),
                        }
                        for indice, item in enumerate(gastos)
                    ]
                    contexto["lote_total"] = sum(
                        (Decimal(str(item.get("monto", "0"))) for item in gastos),
                        Decimal("0.00"),
                    )
                    contexto["categorias_gasto"] = list(
                        categorias_gasto_disponibles(sucursal).order_by("nombre", "pk")
                    )
                elif op.herramienta == "registrar_cierre_inventario_lote":
                    hoy = timezone.localdate()
                    existencias = {
                        item["variante"].pk: item
                        for item in existencia_teorica_diaria(sucursal=sucursal, fecha=hoy)
                    }
                    variantes_map = {
                        (v.producto.nombre.casefold(), v.nombre.casefold()): v
                        for v in VarianteProducto.objects.select_related("producto").filter(
                            activo=True, producto__activo=True,
                            producto__controlar_inventario=True,
                            producto__empresa_id=sucursal.empresa_id,
                        ).exclude(sucursales_deshabilitadas__sucursal=sucursal)
                    }
                    filas_cierre = []
                    for conteo in op.argumentos.get("conteos") or []:
                        v = variantes_map.get((conteo["producto"].casefold(), conteo["variante"].casefold()))
                        fisico = Decimal(str(conteo["cantidad_fisica"]))
                        teorico = existencias.get(v.pk, {}).get("cantidad_teorica") if v else None
                        unidad = v.get_unidad_medida_display() if v else ""
                        diferencia = (fisico - teorico) if teorico is not None else None
                        filas_cierre.append({
                            "etiqueta": str(v) if v else f"{conteo['producto']} - {conteo['variante']}",
                            "unidad": unidad,
                            "teorico": teorico,
                            "fisico": fisico,
                            "diferencia": diferencia,
                        })
                    contexto["lote_cierre"] = filas_cierre
                else:
                    contexto["resumen"] = resumen_operacion(op, sucursal)
            elif op.estado == Estado.ERROR:
                contexto["error"] = op.respuesta
        return render(request, "agente/chat.html", contexto)

    get = post = chat
