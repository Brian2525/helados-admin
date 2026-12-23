"""Recomendaciones visibles para las sucursales autorizadas."""

from apps.compras.models import ConfiguracionCompraInsumo
from apps.compras.services_recomendacion import sugerencia_compra_centralizada
from apps.sucursales.models import Sucursal
from apps.sucursales.acceso import sucursales_operativas


def tablas_recomendacion_compra(sucursales, sucursal_seleccionada=None):
    permitidas = list(sucursales_operativas(sucursales).select_related("empresa"))
    permitidas_ids = {s.pk for s in permitidas}
    if sucursal_seleccionada:
        seleccion = next((s for s in permitidas if str(s.pk) == str(sucursal_seleccionada)), None)
        if seleccion:
            permitidas = [s for s in permitidas if s.empresa_id == seleccion.empresa_id]

    configuraciones = (ConfiguracionCompraInsumo.objects
        .filter(empresa_id__in={s.empresa_id for s in permitidas if s.empresa_id})
        .select_related("variante__producto", "empresa", "proveedor")
        .order_by("empresa_id", "variante__producto__nombre", "variante__nombre"))

    tablas = []
    tabla_actual = None
    for configuracion in configuraciones:
        empresa_id = configuracion.empresa_id
        variante = configuracion.variante
        if tabla_actual is None or tabla_actual["empresa"].pk != empresa_id:
            todas = list(sucursales_operativas(Sucursal.objects.filter(empresa_id=empresa_id)).order_by("nombre"))
            tabla_actual = {
                "empresa": configuracion.empresa,
                "sucursales": [s for s in todas if s.pk in permitidas_ids],
                "acceso_completo": all(s.pk in permitidas_ids for s in todas),
                "todas": todas,
                "filas": [],
                "proveedores": [],
                "proveedores_sucursal": [],
                "sin_proveedor": [],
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
        recomendacion["configuracion_id"] = configuracion.pk
        tabla_actual["filas"].append(recomendacion)
        proveedor = configuracion.proveedor
        if not proveedor.activo or proveedor.propietario_id != configuracion.empresa.propietario_id:
            tabla_actual["sin_proveedor"].append(recomendacion)
        elif recomendacion.get("pedir_hoy") and recomendacion.get("cantidad_presentaciones", 0) > 0:
            grupo = next((g for g in tabla_actual["proveedores"] if g["proveedor"].pk == proveedor.pk), None)
            if grupo is None:
                grupo = {"proveedor": proveedor, "filas": []}
                tabla_actual["proveedores"].append(grupo)
            grupo["filas"].append(recomendacion)
        if proveedor.activo and proveedor.propietario_id == configuracion.empresa.propietario_id and not recomendacion.get("motivo_revision"):
            for fila_sucursal in recomendacion["celdas"]:
                if not fila_sucursal or not fila_sucursal.get("pedir_hoy") or fila_sucursal.get("cantidad_presentaciones", 0) <= 0:
                    continue
                sucursal = fila_sucursal["sucursal"]
                grupo = next((g for g in tabla_actual["proveedores_sucursal"] if g["proveedor"].pk == proveedor.pk and g["sucursal"].pk == sucursal.pk), None)
                if grupo is None:
                    grupo = {"proveedor": proveedor, "sucursal": sucursal, "filas": []}
                    tabla_actual["proveedores_sucursal"].append(grupo)
                grupo["filas"].append({"variante": variante, "cantidad_presentaciones": fila_sucursal["cantidad_presentaciones"], "nombre_presentacion": fila_sucursal["nombre_presentacion"]})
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
