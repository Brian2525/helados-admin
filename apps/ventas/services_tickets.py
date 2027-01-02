from decimal import Decimal

from django.utils import timezone


def _fmt_money(valor):
    return f"{Decimal(valor or 0):.2f}"


def datos_ticket_venta(venta):
    """Estructura canónica de ticket de venta (independiente de la impresora)."""
    detalles = []
    for det in venta.detalles.all():
        modificadores = [
            {
                "nombre": mod.nombre,
                "precio_extra": _fmt_money(mod.precio_extra),
            }
            for mod in det.modificadores.all()
        ]
        detalles.append({
            "cantidad": str(det.cantidad.normalize()) if hasattr(det.cantidad, "normalize") else str(det.cantidad),
            "producto": det.producto_nombre,
            "variante": det.variante_nombre or "",
            "precio_unitario": _fmt_money(getattr(det, "precio_unitario", Decimal("0.00"))),
            "subtotal": _fmt_money(det.subtotal),
            "modificadores": modificadores,
        })

    fecha_local = timezone.localtime(venta.fecha_hora)
    return {
        "tipo": "venta",
        "folio": venta.pk,
        "empresa": venta.sucursal.empresa.nombre,
        "sucursal": venta.sucursal.nombre,
        "fecha_hora": fecha_local.strftime("%d/%m/%Y %H:%M"),
        "usuario": venta.usuario.get_username() if venta.usuario_id else "",
        "estado": venta.estado,
        "items": detalles,
        "subtotal": _fmt_money(venta.subtotal),
        "descuento": _fmt_money(venta.descuento),
        "total": _fmt_money(venta.total),
        "metodo_pago": venta.metodo_pago,
        "metodo_pago_display": venta.get_metodo_pago_display(),
        "efectivo": _fmt_money(venta.efectivo),
        "tarjeta": _fmt_money(venta.tarjeta),
        "monto_recibido": _fmt_money(venta.monto_recibido),
        "cambio": _fmt_money(venta.cambio),
        "abrir_cajon": Decimal(venta.efectivo or 0) > Decimal("0.00"),
    }


def datos_ticket_corte(corte):
    """Estructura canónica de recibo de corte de caja (independiente de la impresora)."""
    creado_local = timezone.localtime(corte.creado_en)
    contado = corte.efectivo_contado
    diferencia = corte.diferencia_efectivo
    retiro = (
        max(contado - corte.fondo_cambio, Decimal("0.00"))
        if contado is not None
        else None
    )
    return {
        "tipo": "corte_caja",
        "folio": corte.pk,
        "empresa": corte.sucursal.empresa.nombre,
        "sucursal": corte.sucursal.nombre,
        "fecha": corte.fecha.strftime("%d/%m/%Y"),
        "fecha_hora": creado_local.strftime("%d/%m/%Y %H:%M"),
        "tipo_corte": corte.tipo,
        "tipo_corte_display": corte.get_tipo_display(),
        "responsable": corte.responsable.get_username() if corte.responsable_id else "",
        "numero_ventas": corte.ventas.count(),
        "total_ventas": _fmt_money(corte.total),
        "efectivo": _fmt_money(corte.efectivo),
        "tarjeta": _fmt_money(corte.tarjeta),
        "otro": _fmt_money(corte.otro),
        "fondo_cambio": _fmt_money(corte.fondo_cambio),
        "efectivo_esperado": _fmt_money(corte.efectivo_esperado),
        "efectivo_contado": _fmt_money(contado) if contado is not None else None,
        "diferencia": _fmt_money(diferencia) if diferencia is not None else None,
        "retiro_estimado": _fmt_money(retiro) if retiro is not None else None,
        "verificado": corte.verificado,
        "verificado_por": corte.verificado_por.get_username() if corte.verificado_por_id else "",
        "observacion": corte.observacion_verificacion or "",
        "abrir_cajon": True,
    }
