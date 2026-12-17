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
        "pedir_hoy": None,
        "cantidad_sugerida": None,
        "necesidad_sin_redondear": None,
        "verificar_pedidos_pendientes": True,
    }
    if cobertura["motivo_revision"]:
        return resultado

    configuracion = (ConfiguracionCompraInsumo.objects
        .filter(sucursal=sucursal, variante=variante)
        .select_related("proveedor", "sucursal__empresa", "variante__producto")
        .first())
    if configuracion is None:
        resultado["motivo_revision"] = "Configurar proveedor habitual, plazo, presentación y días de cobertura."
        return resultado

    propietario = (sucursal.empresa.propietario_id if sucursal.empresa_id
                   else sucursal.propietario_id)
    if configuracion.proveedor.propietario_id != propietario or not configuracion.proveedor.activo:
        resultado["motivo_revision"] = "Verificar proveedor habitual de la sucursal."
        return resultado
    resultado["proveedor"] = configuracion.proveedor
    resultado["plazo_entrega_dias"] = configuracion.plazo_entrega_dias
    resultado["dias_cobertura_compra"] = configuracion.dias_cobertura_compra
    resultado["presentacion_compra"] = configuracion.presentacion_compra

    if configuracion.presentacion_compra <= 0 or configuracion.dias_cobertura_compra <= 0:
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
        return resultado

    presentacion = configuracion.presentacion_compra
    unidades = (necesidad / presentacion).to_integral_value(rounding=ROUND_CEILING)
    resultado["cantidad_sugerida"] = unidades * presentacion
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
    if any(
        fila["proveedor"].pk != referencia["proveedor"].pk
        or fila["presentacion_compra"] != referencia["presentacion_compra"]
        or fila["plazo_entrega_dias"] != referencia["plazo_entrega_dias"]
        or fila["dias_cobertura_compra"] != referencia["dias_cobertura_compra"]
        for fila in filas[1:]
    ):
        resultado["motivo_revision"] = "Unificar proveedor, plazo, presentación y días de cobertura entre sucursales."
        return resultado

    resultado["proveedor"] = referencia["proveedor"]
    pedir_hoy = any(fila["pedir_hoy"] for fila in filas)
    resultado["pedir_hoy"] = pedir_hoy
    if not pedir_hoy:
        resultado["cantidad_sugerida"] = Decimal("0")
        return resultado

    necesidad = sum((fila["necesidad_sin_redondear"] for fila in filas), Decimal("0"))
    presentacion = referencia["presentacion_compra"]
    unidades = (necesidad / presentacion).to_integral_value(rounding=ROUND_CEILING)
    resultado["cantidad_sugerida"] = unidades * presentacion
    return resultado
