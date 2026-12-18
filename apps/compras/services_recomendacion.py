"""Cálculo de consulta para compras manuales de insumos."""

from decimal import Decimal, ROUND_CEILING

from apps.compras.models import ConfiguracionCompraInsumo
from apps.inventario.services_cobertura import cobertura_semanal_insumo


def sugerencia_compra_insumo(sucursal, variante, *, instante=None):
    cobertura = cobertura_semanal_insumo(sucursal, variante, instante=instante)
    resultado = {
        **cobertura,
        "proveedor": None,
        "plazo_entrega_dias": None,
        "dias_cobertura_compra": None,
        "presentacion_compra": None,
        "nombre_presentacion": None,
        "pedir_hoy": None,
        "cantidad_sugerida": None,
        "cantidad_presentaciones": None,
        "necesidad_sin_redondear": None,
        "verificar_pedidos_pendientes": True,
    }
    if cobertura["motivo_revision"]:
        return resultado

    if sucursal.empresa_id is None:
        resultado["motivo_revision"] = "Asignar la sucursal a una empresa para la compra centralizada."
        return resultado

    configuracion = (ConfiguracionCompraInsumo.objects
        .filter(empresa_id=sucursal.empresa_id, variante=variante)
        .select_related("proveedor", "empresa", "variante__producto")
        .first())
    if configuracion is None:
        resultado["motivo_revision"] = "Configurar proveedor habitual, plazo, presentación y días de cobertura."
        return resultado

    propietario = sucursal.empresa.propietario_id
    if configuracion.proveedor.propietario_id != propietario or not configuracion.proveedor.activo:
        resultado["motivo_revision"] = "Verificar proveedor habitual de la empresa."
        return resultado
    resultado["proveedor"] = configuracion.proveedor
    resultado["plazo_entrega_dias"] = configuracion.plazo_entrega_dias
    resultado["dias_cobertura_compra"] = configuracion.dias_cobertura_compra
    resultado["presentacion_compra"] = configuracion.presentacion_compra
    resultado["nombre_presentacion"] = configuracion.nombre_presentacion

    if configuracion.presentacion_compra <= 0 or configuracion.dias_cobertura_compra <= 0 or not configuracion.nombre_presentacion.strip():
        resultado["motivo_revision"] = "Verificar presentación y días de cobertura de la compra."
        return resultado

    reserva = 1
    pedir_hoy = cobertura["dias_cobertura"] <= configuracion.plazo_entrega_dias + reserva
    resultado["pedir_hoy"] = pedir_hoy
    horizonte = configuracion.plazo_entrega_dias + configuracion.dias_cobertura_compra + reserva
    necesidad = max(
        Decimal("0"),
        cobertura["promedio_diario"] * horizonte - cobertura["existencia_disponible"],
    )
    resultado["necesidad_sin_redondear"] = necesidad
    if not pedir_hoy:
        resultado["cantidad_sugerida"] = Decimal("0")
        resultado["cantidad_presentaciones"] = 0
        return resultado

    presentacion = configuracion.presentacion_compra
    unidades = (necesidad / presentacion).to_integral_value(rounding=ROUND_CEILING)
    resultado["cantidad_sugerida"] = unidades * presentacion
    resultado["cantidad_presentaciones"] = int(unidades)
    return resultado


def sugerencia_compra_centralizada(sucursales, variante, *, instante=None):
    """Consolida sucursales de una empresa sin compensar faltantes con sobrantes ajenos."""
    sucursales = list(sucursales)
    resultado = {
        "variante": variante,
        "sucursales": [],
        "proveedor": None,
        "pedir_hoy": None,
        "cantidad_sugerida": None,
        "cantidad_presentaciones": None,
        "presentacion_compra": None,
        "nombre_presentacion": None,
        "motivo_revision": None,
        "verificar_pedidos_pendientes": True,
    }
    if not sucursales:
        resultado["motivo_revision"] = "No hay sucursales para la compra centralizada."
        return resultado
    empresa_id = sucursales[0].empresa_id
    if empresa_id is None or any(s.empresa_id != empresa_id for s in sucursales):
        resultado["motivo_revision"] = "Seleccionar sucursales de una misma empresa."
        return resultado

    filas = [sugerencia_compra_insumo(s, variante, instante=instante) for s in sucursales]
    resultado["sucursales"] = filas
    pendientes = [fila for fila in filas if fila["motivo_revision"]]
    if pendientes:
        resultado["motivo_revision"] = "; ".join(
            f'{fila["sucursal"].nombre}: {fila["motivo_revision"]}' for fila in pendientes
        )
        return resultado

    referencia = filas[0]
    resultado["proveedor"] = referencia["proveedor"]
    resultado["presentacion_compra"] = referencia["presentacion_compra"]
    resultado["nombre_presentacion"] = referencia["nombre_presentacion"]
    pedir_hoy = any(fila["pedir_hoy"] for fila in filas)
    resultado["pedir_hoy"] = pedir_hoy
    if not pedir_hoy:
        resultado["cantidad_sugerida"] = Decimal("0")
        resultado["cantidad_presentaciones"] = 0
        return resultado

    necesidad = sum((fila["necesidad_sin_redondear"] for fila in filas), Decimal("0"))
    presentacion = referencia["presentacion_compra"]
    unidades = (necesidad / presentacion).to_integral_value(rounding=ROUND_CEILING)
    resultado["cantidad_sugerida"] = unidades * presentacion
    resultado["cantidad_presentaciones"] = int(unidades)
    return resultado
