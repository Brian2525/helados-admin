import logging
import os

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from openai import OpenAI, OpenAIError
from pydantic import ValidationError

from apps.core.models import OperacionAgente
from .herramientas import HERRAMIENTAS

Estado = OperacionAgente.Estado
logger = logging.getLogger(__name__)


def proponer(mensaje, disponibles):
    clave = os.getenv("AGENTE_API_KEY")
    modelo = os.getenv("AGENTE_MODELO")
    if not clave or not modelo:
        raise OpenAIError("Falta configuración")
    tools = [
        {"type": "function", "function": {
            "name": nombre, "description": herramienta.descripcion,
            "parameters": herramienta.esquema.model_json_schema(),
        }}
        for nombre, herramienta in disponibles.items()
    ]
    with OpenAI(api_key=clave, timeout=12, max_retries=0) as cliente:
        respuesta = cliente.chat.completions.create(
            model=modelo, tools=tools, parallel_tool_calls=False, store=False,
            messages=[
                {"role": "system", "content": (
                    "Usa una sola herramienta si el usuario la solicita y proporciona "
                    "los datos necesarios. Nunca inventes argumentos. En otro caso no llames herramientas."
                )},
                {"role": "user", "content": mensaje},
            ],
        )
    llamadas = respuesta.choices[0].message.tool_calls if respuesta.choices else None
    if not llamadas or len(llamadas) != 1 or llamadas[0].type != "function":
        return None
    return llamadas[0].function


def error(op, texto):
    op.estado = Estado.ERROR
    op.respuesta = texto
    op.save(update_fields=["estado", "respuesta"])
    return op


def procesar(usuario, sucursal, identificador, mensaje, confirmar, disponibles):
    contexto = dict(usuario=usuario, sucursal=sucursal, empresa_id=sucursal.empresa_id)
    if confirmar:
        op = OperacionAgente.objects.filter(pk=identificador, **contexto).first()
        if not op:
            raise PermissionDenied
        nueva = False
    else:
        huella = salted_hmac("agente", mensaje, algorithm="sha256").hexdigest()
        op, nueva = OperacionAgente.objects.get_or_create(
            pk=identificador, defaults={**contexto, "huella": huella},
        )
        if op.huella != huella or (op.usuario_id, op.sucursal_id, op.empresa_id) != (
            usuario.pk, sucursal.pk, sucursal.empresa_id,
        ):
            raise PermissionDenied

    if nueva:
        try:
            llamada = proponer(mensaje, disponibles)
            if not llamada or llamada.name not in disponibles:
                return error(op, "No puedo realizar esa solicitud. Prueba con una consulta de existencias.")
            herramienta = disponibles[llamada.name]
            datos = herramienta.esquema.model_validate_json(llamada.arguments, strict=True)
        except ValidationError:
            return error(op, "Datos inválidos. Revisa tu solicitud.")
        except OpenAIError:
            return error(op, "El asistente no está disponible. Intenta más tarde.")
        op.herramienta = llamada.name
        op.argumentos = datos.model_dump(mode="json")
        if herramienta.escritura:
            op.estado = Estado.PENDIENTE
        op.save()
    elif not op.herramienta:
        return op

    herramienta = disponibles.get(op.herramienta)
    if not herramienta or not herramienta.autorizada(usuario, sucursal):
        raise PermissionDenied
    if nueva and not herramienta.escritura:
        return ejecutar(op, herramienta, usuario, sucursal)
    if confirmar and herramienta.escritura and op.estado == Estado.PENDIENTE:
        return ejecutar(op, herramienta, usuario, sucursal)
    return op


@transaction.atomic
def ejecutar(op, herramienta, usuario, sucursal):
    # La reserva y los efectos de la herramienta comparten la misma transacción.
    reserva = OperacionAgente.objects.filter(pk=op.pk, estado=op.estado)
    if not reserva.update(estado=Estado.EJECUTANDO):
        op.refresh_from_db()
        return op
    if herramienta.escritura:
        op.confirmada = timezone.now()
    try:
        datos = herramienta.esquema.model_validate(op.argumentos, strict=True)
        with transaction.atomic():
            op.respuesta = herramienta.ejecutar(usuario, sucursal, datos)
    except Exception as exc:
        logger.warning("Operación %s fallida (%s)", op.pk, type(exc).__name__)
        op.estado = Estado.ERROR
        op.respuesta = "No se pudo realizar la operación."
    else:
        op.estado = Estado.COMPLETADA
    op.save(update_fields=["estado", "respuesta", "confirmada"])
    return op
