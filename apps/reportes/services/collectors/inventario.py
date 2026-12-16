"""Costo estimado del consumo de inventario del periodo."""

from collections import defaultdict
from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Sum

from apps.inventario.models import MovimientoInventario, Receta, VarianteProducto
from apps.inventario.services import consumo_teorico_periodo
from apps.inventario.services_costos import costos_recetas_estimados, costos_referencia_para_mes
from apps.ventas.models import Venta, VentaDetalle


def obtener_costo_consumo_inventario(*, sucursales_qs, inicio, fin):
    if (inicio.year, inicio.month) != (fin.year, fin.month):
        total = Decimal("0.00")
        parcial = False
        detalle = []
        productos_receta = []
        anio, mes = inicio.year, inicio.month
        while (anio, mes) <= (fin.year, fin.month):
            fin_mes = date(anio, mes, monthrange(anio, mes)[1])
            dato = obtener_costo_consumo_inventario(
                sucursales_qs=sucursales_qs,
                inicio=max(inicio, date(anio, mes, 1)), fin=min(fin, fin_mes),
            )
            total += Decimal(dato["costo_consumo_estimado"])
            parcial |= dato["parcial"]
            detalle.extend({**fila, "mes": f"{anio}-{mes:02d}"} for fila in dato["detalle"])
            productos_receta.extend(
                {**fila, "mes": f"{anio}-{mes:02d}"} for fila in dato["productos_receta"]
            )
            anio, mes = (anio + 1, 1) if mes == 12 else (anio, mes + 1)
        return {
            "costo_consumo_estimado": format(total, ".2f"), "estimado": True,
            "parcial": parcial, "detalle": detalle, "productos_receta": productos_receta,
        }

    preparados = set(Receta.objects.filter(
        activa=True, momento_consumo=Receta.MomentoConsumo.PREPARACION,
    ).values_list("variante_vendida_id", flat=True))
    cantidades = defaultdict(lambda: {"venta": Decimal("0"), "preparacion": Decimal("0")})
    variantes = {}

    for sucursal in sucursales_qs:
        for fila in consumo_teorico_periodo(sucursal, inicio, fin):
            variante = fila["variante"]
            if variante.pk in preparados:
                continue  # Sus insumos se valoran al registrar la preparación.
            variantes[variante.pk] = variante
            cantidades[variante.pk]["venta"] += fila["cantidad"]

    salidas = (MovimientoInventario.objects.filter(
        sucursal__in=sucursales_qs,
        fecha_hora__date__range=(inicio, fin),
        tipo=MovimientoInventario.TipoMovimiento.PRODUCCION_SALIDA,
    ).values("variante_id").annotate(cantidad=Sum("cantidad")))
    for salida in salidas:
        variante_id = salida["variante_id"]
        if variante_id not in preparados:
            cantidades[variante_id]["preparacion"] += salida["cantidad"]

    faltantes = set(cantidades) - set(variantes)
    variantes.update(VarianteProducto.objects.select_related("producto").in_bulk(faltantes))
    costos_vigentes = costos_referencia_para_mes(variantes.values(), inicio)

    variantes_vendidas = VarianteProducto.objects.filter(pk__in=VentaDetalle.objects.filter(
        venta__sucursal__in=sucursales_qs,
        venta__fecha_hora__date__range=(inicio, fin),
        venta__estado=Venta.EstadoVenta.CONFIRMADA,
    ).values("variante_id"))
    productos_receta = costos_recetas_estimados(variantes_vendidas, inicio)

    total = Decimal("0.00")
    parcial = False
    detalle = []
    for variante_id in sorted(cantidades):
        variante = variantes[variante_id]
        fuentes = cantidades[variante_id]
        cantidad = fuentes["venta"] + fuentes["preparacion"]
        if cantidad <= 0:
            continue
        costo, vigencia = costos_vigentes[variante_id]
        importe = None
        if costo is None:
            parcial = True
        else:
            importe = (cantidad * costo).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            total += importe
        detalle.append({
            "variante_id": variante_id,
            "variante": str(variante),
            "unidad": variante.unidad_medida,
            "cantidad_consumida": format(cantidad, "f"),
            "costo_unitario": format(costo, "f") if costo is not None else None,
            "costo_vigente_desde": vigencia.isoformat() if vigencia else None,
            "fuente_costo": "referencia" if costo is not None else None,
            "importe": format(importe, ".2f") if importe is not None else None,
            "sin_costo": costo is None,
            "fuentes_consumo": [nombre for nombre, valor in fuentes.items() if valor],
        })

    return {
        "costo_consumo_estimado": format(total, ".2f"),
        "estimado": True,
        "parcial": parcial,
        "detalle": detalle,
        "productos_receta": [productos_receta[clave] for clave in sorted(productos_receta)],
    }
