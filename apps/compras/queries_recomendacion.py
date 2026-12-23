"""Recomendaciones visibles para las sucursales autorizadas."""

from apps.compras.models import ConfiguracionCompraInsumo
from apps.compras.services_recomendacion import sugerencia_compra_centralizada
from apps.sucursales.models import Sucursal


def tablas_recomendacion_compra(sucursales, sucursal_seleccionada=None):
    permitidas = list(
        sucursales.filter(activa=True, tipo=Sucursal.Tipo.OPERATIVA).select_related("empresa")
    )
    permitidas_ids = {s.pk for s in permitidas}
    if sucursal_seleccionada:
        seleccion = next((s for s in permitidas if str(s.pk) == str(sucursal_seleccionada)), None)
        if seleccion:
            permitidas = [s for s in permitidas if s.empresa_id == seleccion.empresa_id]

    configuraciones = (ConfiguracionCompraInsumo.objects
        .filter(empresa_id__in={s.empresa_id for s in permitidas if s.empresa_id})
        .select_related("variante__producto", "empresa")
        .order_by("empresa_id", "variante__producto__nombre", "variante__nombre"))

    tablas = []
    tabla_actual = None
    for configuracion in configuraciones:
        empresa_id = configuracion.empresa_id
        variante = configuracion.variante
        if tabla_actual is None or tabla_actual["empresa"].pk != empresa_id:
            todas = list(
                Sucursal.objects.filter(
                    empresa_id=empresa_id,
                    activa=True,
                    tipo=Sucursal.Tipo.OPERATIVA,
                ).order_by("nombre")
            )
            tabla_actual = {
                "empresa": configuracion.empresa,
                "sucursales": [s for s in todas if s.pk in permitidas_ids],
                "acceso_completo": all(s.pk in permitidas_ids for s in todas),
                "todas": todas,
                "filas": [],
            }
            tablas.append(tabla_actual)
        if not tabla_actual["acceso_completo"]:
            recomendacion = {
                "variante": variante,
                "motivo_revision": "Se requiere acceso a todas las sucursales de la empresa para consolidar.",
                "celdas": [None] * len(tabla_actual["sucursales"]),
            }
        else:
            recomendacion = sugerencia_compra_centralizada(tabla_actual["todas"], variante)
            recomendacion["celdas"] = recomendacion["sucursales"]
        tabla_actual["filas"].append(recomendacion)
    return tablas


def resumen_recomendaciones(tablas):
    filas = (fila for tabla in tablas for fila in tabla["filas"])
    resumen = {"pedir": 0, "pendientes": 0}
    for fila in filas:
        if fila.get("motivo_revision"):
            resumen["pendientes"] += 1
        elif fila.get("pedir_hoy"):
            resumen["pedir"] += 1
    return resumen
