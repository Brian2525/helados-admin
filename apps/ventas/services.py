from django.core.exceptions import ValidationError
from django.db.models import Sum, Count
from decimal import Decimal
from datetime import timedelta
from apps.ventas.models import VentaDiaria, ResumenSemanal, Venta, VentaDetalle
from apps.sucursales.models import Sucursal
from apps.inventario.models import Producto
from django.db.models.functions import Coalesce
from django.db import transaction
from django.utils import timezone
from apps.promociones.services import (
    calcular_promociones_carrito,
)
from django.db.models import Q

from .models import VentaPromocion, Venta
from django.db.models import (
    Sum,
    Count,
    Avg,
)
from datetime import datetime, time, timedelta
from collections import defaultdict

from apps.ventas.models import VentaDetalleModificador







def resumen_ventas_hoy(sucursales=None):

    hoy = timezone.localdate()

    ventas = Venta.objects.filter(
        fecha_hora__date=hoy,
        estado=Venta.EstadoVenta.CONFIRMADA,
    )

    if sucursales is not None:
        ventas = ventas.filter(
            sucursal__in=sucursales
        )

    resumen = ventas.aggregate(

        total=Coalesce(
            Sum("total"),
            Decimal("0.00")
        ),

        subtotal=Coalesce(
            Sum("subtotal"),
            Decimal("0.00")
        ),

        descuentos=Coalesce(
            Sum("descuento"),
            Decimal("0.00")
        ),

        efectivo=Coalesce(
            Sum("efectivo"),
            Decimal("0.00")
        ),

        tarjeta=Coalesce(
            Sum("tarjeta"),
            Decimal("0.00")
        ),

        transacciones=Count("id"),

        ticket_promedio=Coalesce(
            Avg("total"),
            Decimal("0.00")
        ),
    )

    return resumen








def construir_resumen_semanal(sucursal, fecha):

    inicio = fecha - timedelta(days=fecha.weekday())
    fin = inicio + timedelta(days=6)

    ventas = VentaDiaria.objects.filter(
        sucursal=sucursal,
        fecha__range=[inicio, fin]
    )

    totales = ventas.aggregate(
        efectivo=Sum("efectivo"),
        tarjeta=Sum("tarjeta"),
    )

    resumen, created = ResumenSemanal.objects.update_or_create(
        sucursal=sucursal,
        fecha_inicio=inicio,
        fecha_fin=fin,
        defaults={
            "efectivo": totales["efectivo"] or Decimal("0"),
            "tarjeta": totales["tarjeta"] or Decimal("0"),
        }
    )

    return resumen




def resumen_ventas_periodo(sucursal,fecha_inicio,fecha_fin,):
    """
    Devuelve el resumen financiero de ventas confirmadas
    de una sucursal dentro de un periodo.

    fecha_inicio y fecha_fin deben ser objetos date.
    """

    ventas = Venta.objects.filter(
        sucursal=sucursal,
        fecha_hora__date__range=(
            fecha_inicio,
            fecha_fin,
        ),
        estado=Venta.EstadoVenta.CONFIRMADA,
    )


    totales = ventas.aggregate(

        efectivo=Coalesce(
            Sum("efectivo"),
            Decimal("0.00")
        ),

        tarjeta=Coalesce(
            Sum("tarjeta"),
            Decimal("0.00")
        ),

        total=Coalesce(
            Sum("total"),
            Decimal("0.00")
        ),

        transacciones=Count("id"),
    )


    numero_transacciones = (
        totales["transacciones"]
    )


    if numero_transacciones:

        ticket_promedio = (
            totales["total"]
            / numero_transacciones
        )

    else:

        ticket_promedio = Decimal("0.00")


    return {

        "efectivo":
            totales["efectivo"],

        "tarjeta":
            totales["tarjeta"],

        "total":
            totales["total"],

        "transacciones":
            numero_transacciones,

        "ticket_promedio":
            ticket_promedio,
    }


def productos_vendidos_periodo(
    sucursal,
    fecha_inicio,
    fecha_fin,
):
    """
    Devuelve productos vendidos agrupados por producto
    y sus variantes.

    Ejemplo:

    [
        {
            "producto_id": 1,
            "nombre": "Cono",
            "cantidad": Decimal("20"),
            "variantes": [
                {
                    "variante_id": 1,
                    "nombre": "Vainilla",
                    "cantidad": Decimal("10"),
                },
                ...
            ]
        }
    ]
    """

    detalles = (
        VentaDetalle.objects
        .filter(
            venta__sucursal=sucursal,
            venta__fecha_hora__date__range=(
                fecha_inicio,
                fecha_fin,
            ),
            venta__estado=Venta.EstadoVenta.CONFIRMADA,
        )
        .values(
            "variante__producto_id",
            "producto_nombre",
            "variante_id",
            "variante_nombre",
        )
        .annotate(
            cantidad=Sum("cantidad")
        )
        .order_by(
            "producto_nombre",
            "variante_nombre",
        )
    )


    productos = {}


    for detalle in detalles:

        producto_id = detalle[
            "variante__producto_id"
        ]

        if producto_id not in productos:

            productos[producto_id] = {

                "producto_id":
                    producto_id,

                "nombre":
                    detalle["producto_nombre"],

                "cantidad":
                    Decimal("0"),

                "variantes":
                    [],
            }


        cantidad = (
            detalle["cantidad"]
            or Decimal("0")
        )


        productos[
            producto_id
        ]["cantidad"] += cantidad


        productos[
            producto_id
        ]["variantes"].append({

            "variante_id":
                detalle["variante_id"],

            "nombre":
                detalle["variante_nombre"],

            "cantidad":
                cantidad,
        })


    return list(
        productos.values()
    )



def toppings_vendidos_periodo(
    sucursal,
    fecha_inicio,
    fecha_fin,
):

    toppings = {}

    # ==========================================
    # IDENTIFICAR PRODUCTO COMERCIAL TOPPING
    # ==========================================

    producto_topping = Producto.objects.filter(
        nombre__iexact="Topping",
        empresa_id=sucursal.empresa_id,
    ).first()
    if producto_topping is None:
        return []

    # ==========================================
    # CONFIGURACIÓN COMERCIAL DE JARABES
    # ==========================================

    jarabes = {

        19: "Hershey's fresa",

        20: "Hershey's chocolate",

    }

    # ==========================================
    # FUNCIÓN AUXILIAR
    # ==========================================

    def obtener_topping(variante, es_jarabe=False):

        variante_id = variante.id

        if variante_id not in toppings:

            nombre = (
                jarabes[variante_id]
                if es_jarabe
                else variante.nombre
            )

            toppings[variante_id] = {

                "variante_id": variante_id,

                "producto_id": producto_topping.id,

                "producto_nombre": producto_topping.nombre,

                "nombre": nombre,

                "cantidad_independiente": Decimal("0.00"),

                "cantidad_modificador": Decimal("0.00"),

                "cantidad": Decimal("0.00"),

            }

        return toppings[variante_id]

    # ==========================================
    # 1. TOPPINGS VENDIDOS INDEPENDIENTEMENTE
    # ==========================================

    detalles = (
        VentaDetalle.objects
        .filter(
            venta__sucursal=sucursal,
            venta__fecha_hora__date__range=(
                fecha_inicio,
                fecha_fin,
            ),
            venta__estado=Venta.EstadoVenta.CONFIRMADA,
            variante__producto=producto_topping,
        )
        .select_related(
            "variante",
            "variante__producto",
        )
    )

    for detalle in detalles:

        topping = obtener_topping(
            detalle.variante
        )

        topping["cantidad_independiente"] += (
            detalle.cantidad
        )

    # ==========================================
    # 2. TOPPINGS VENDIDOS COMO MODIFICADORES
    # ==========================================

    modificadores = (
        VentaDetalleModificador.objects
        .filter(
            insumo__producto__empresa_id=sucursal.empresa_id,
        )
        .filter(
            venta_detalle__venta__sucursal=sucursal,
            venta_detalle__venta__fecha_hora__date__range=(
                fecha_inicio,
                fecha_fin,
            ),
            venta_detalle__venta__estado=(
                Venta.EstadoVenta.CONFIRMADA
            ),
        )
        .filter(
            Q(insumo__producto=producto_topping)
            |
            Q(
                insumo_id__in=jarabes.keys(),
                precio_extra__gt=0,
            )

        )
        .select_related(
            "venta_detalle",
            "insumo",
            "insumo__producto",
        )
    )

    for modificador in modificadores:

        es_jarabe = (
            modificador.insumo_id in jarabes
        )

        topping = obtener_topping(
            modificador.insumo,
            es_jarabe=es_jarabe,
        )

        if es_jarabe:

            # Contabilizar porciones vendidas,
            # no cantidades de inventario.

            cantidad = (
                modificador.venta_detalle.cantidad
            )

        else:

            # Los toppings sólidos se controlan
            # por bolsas individuales.

            cantidad = (
                modificador.cantidad_consumida
            )

        topping["cantidad_modificador"] += cantidad

    # ==========================================
    # 3. CALCULAR TOTALES
    # ==========================================

    for topping in toppings.values():

        topping["cantidad"] = (

            topping["cantidad_independiente"]

            + topping["cantidad_modificador"]

        )

    return sorted(
        toppings.values(),
        key=lambda topping: topping["nombre"],
    )







def integrar_toppings_reporte(productos, toppings):

    productos_por_id = {
        producto["producto_id"]: producto
        for producto in productos
    }

    for topping in toppings:

        producto_id = topping["producto_id"]

        if producto_id not in productos_por_id:

            producto = {

                "producto_id": producto_id,

                "nombre": topping["producto_nombre"],

                "cantidad": Decimal("0.00"),

                "variantes": [],

            }

            productos.append(producto)

            productos_por_id[producto_id] = producto

        producto = productos_por_id[producto_id]

        producto["es_topping"] = True

        producto["variantes"] = [
            variante
            for variante in producto["variantes"]
            if variante["variante_id"] != topping["variante_id"]
        ]

        producto["variantes"].append({

            "variante_id": topping["variante_id"],

            "nombre": topping["nombre"],

            "cantidad": topping["cantidad"],

            "cantidad_independiente": (
                topping["cantidad_independiente"]
            ),

            "cantidad_modificador": (
                topping["cantidad_modificador"]
            ),

        })

    # ==========================================
    # RECALCULAR TOTALES DE TOPPINGS
    # ==========================================

    for producto in productos:

        if not producto.get("es_topping"):
            continue

        producto["cantidad"] = sum(
            (
                variante["cantidad"]
                for variante in producto["variantes"]
            ),
            Decimal("0.00"),
        )

        producto["variantes"].sort(
            key=lambda variante: variante["nombre"]
        )

    return sorted(
        productos,
        key=lambda producto: producto["nombre"],
    )



def reporte_ventas_periodo(
    sucursal,
    fecha_inicio,
    fecha_fin,
):

    resumen = resumen_ventas_periodo(
        sucursal,
        fecha_inicio,
        fecha_fin,
    )

    productos = productos_vendidos_periodo(
        sucursal,
        fecha_inicio,
        fecha_fin,
    )

    # ==========================================
    # UNIDADES VENDIDAS DIRECTAMENTE
    # ==========================================

    total_unidades = sum(
        (
            producto["cantidad"]
            for producto in productos
        ),
        Decimal("0.00"),
    )

    # ==========================================
    # TOPPINGS INDEPENDIENTES Y MODIFICADORES
    # ==========================================

    toppings = toppings_vendidos_periodo(
        sucursal,
        fecha_inicio,
        fecha_fin,
    )

    total_toppings_modificadores = sum(
        (
            topping["cantidad_modificador"]
            for topping in toppings
        ),
        Decimal("0.00"),
    )

    productos = integrar_toppings_reporte(
        productos,
        toppings,
    )

    # ==========================================
    # REPORTE FINAL
    # ==========================================

    return {

        **resumen,

        "total_unidades": total_unidades,

        "total_toppings_modificadores": (
            total_toppings_modificadores
        ),

        "productos": productos,

        "toppings": toppings,

    }







@transaction.atomic
def generar_venta_diaria(
    *,
    sucursal,
    usuario,
    fecha=None,
    efectivo_contado=None,
    tipo_registro=VentaDiaria.TipoRegistro.MANUAL,
):

    if fecha is None:
        fecha = timezone.localdate()

    # Evitar modificar cierres existentes
    venta_existente = VentaDiaria.objects.filter(
        sucursal=sucursal,
        fecha=fecha,
    ).first()

    if venta_existente:
        return venta_existente, False

    # Obtener ventas confirmadas del POS
    ventas = Venta.objects.filter(
        sucursal=sucursal,
        fecha_hora__date=fecha,
        estado=Venta.EstadoVenta.CONFIRMADA,
    )

    totales = ventas.aggregate(
        efectivo=Sum("efectivo"),
        tarjeta=Sum("tarjeta"),
        total=Sum("total"),
    )

    efectivo = totales["efectivo"] or Decimal("0.00")
    tarjeta = totales["tarjeta"] or Decimal("0.00")
    total = totales["total"] or Decimal("0.00")

    otro = total - efectivo - tarjeta

    # Crear registro sin sobrescribir cierres anteriores
    venta_diaria, creada = VentaDiaria.objects.get_or_create(
        sucursal=sucursal,
        fecha=fecha,
        defaults={
            "usuario": usuario,
            "efectivo": efectivo,
            "tarjeta": tarjeta,
            "otro": otro,
            "efectivo_contado": efectivo_contado,
            "tipo_registro": tipo_registro,
        },
    )

    if creada:
        construir_resumen_semanal(
            sucursal,
            fecha
        )

    return venta_diaria, creada





def resumen_ventas_dia(
    *,
    sucursal,
    fecha,
):

    ventas = Venta.objects.filter(
        sucursal=sucursal,
        fecha_hora__date=fecha,
        estado=Venta.EstadoVenta.CONFIRMADA,
    )

    efectivo = (
        ventas
        .filter(
            metodo_pago=Venta.MetodoPago.EFECTIVO
        )
        .aggregate(total=Sum("total"))
        ["total"]
        or Decimal("0.00")
    )

    tarjeta = (
        ventas
        .filter(
            metodo_pago=Venta.MetodoPago.TARJETA
        )
        .aggregate(total=Sum("total"))
        ["total"]
        or Decimal("0.00")
    )

    otro = (
        ventas
        .filter(
            metodo_pago=Venta.MetodoPago.OTRO
        )
        .aggregate(total=Sum("total"))
        ["total"]
        or Decimal("0.00")
    )

    numero_ventas = ventas.count()

    total = (
        efectivo
        + tarjeta
        + otro
    )

    ticket_promedio = (
        total / numero_ventas
        if numero_ventas
        else Decimal("0.00")
    )

    return {
        "efectivo": efectivo,
        "tarjeta": tarjeta,
        "otro": otro,
        "total": total,
        "numero_ventas": numero_ventas,
        "ticket_promedio": ticket_promedio,
    }






@transaction.atomic
def aplicar_promociones_venta(venta):

    # ============================================
    # 1. OBTENER DETALLES
    # ============================================

    detalles = list(
        venta.detalles.select_related(
            "variante",
            "variante__producto",
        )
    )

    # ============================================
    # 2. CONSTRUIR CANTIDADES DEL CARRITO
    # ============================================

    cantidades_carrito = {}

    for detalle in detalles:

        cantidades_carrito[
            detalle.variante_id
        ] = (
            cantidades_carrito.get(
                detalle.variante_id,
                Decimal("0.00")
            )
            + detalle.cantidad
        )

    # ============================================
    # 3. FECHA LOCAL DE LA VENTA
    # ============================================

    fecha_venta = timezone.localtime(
        venta.fecha_hora
    ).date()

    # ============================================
    # 4. CALCULAR PROMOCIONES
    # ============================================

    resultado = calcular_promociones_carrito(
        cantidades_carrito=cantidades_carrito,
        fecha=fecha_venta,
        sucursal=venta.sucursal,
    )

    # ============================================
    # 5. ELIMINAR PROMOCIONES PREVIAS
    # ============================================

    venta.promociones_aplicadas.all().delete()

    # ============================================
    # 6. GUARDAR PROMOCIONES APLICADAS
    # ============================================

    for promo in resultado["promociones"]:

        VentaPromocion.objects.create(

            venta=venta,

            promocion=promo["promocion"],

            nombre=promo["nombre"],

            tipo=promo["tipo"],

            cantidad_aplicaciones=(
                promo["cantidad_aplicaciones"]
            ),

            descuento_por_aplicacion=(
                promo["descuento_por_aplicacion"]
            ),

            descuento=promo["descuento"],
        )

    # ============================================
    # 7. CALCULAR SUBTOTAL
    # ============================================

    subtotal = sum(
        (
            detalle.subtotal
            for detalle in detalles
        ),
        Decimal("0.00")
    )

    # ============================================
    # 8. DESCUENTO
    # ============================================

    descuento_total = resultado[
        "descuento_total"
    ]

    # ============================================
    # 9. TOTAL
    # ============================================

    total = (
        subtotal
        - descuento_total
    )

    if descuento_total < 0 or descuento_total > subtotal:
        raise ValidationError(
            "El descuento calculado no es válido."
    )


    # ============================================
    # 10. ACTUALIZAR VENTA
    # ============================================

    venta.subtotal = subtotal
    venta.descuento = descuento_total
    venta.total = total

    venta.save(
        update_fields=[
            "subtotal",
            "descuento",
            "total",
            "updated_at",
        ]
    )

    return resultado





def calcular_totales_pos(sucursal, fecha):

    inicio = timezone.make_aware(
        datetime.combine(fecha, time.min)
    )

    fin = timezone.make_aware(
        datetime.combine(
            fecha + timedelta(days=1),
            time.min
        )
    )

    ventas = Venta.objects.filter(
        sucursal=sucursal,
        estado=Venta.EstadoVenta.CONFIRMADA,
        fecha_hora__gte=inicio,
        fecha_hora__lt=fin,
    )

    totales = ventas.aggregate(
        efectivo=Sum("efectivo"),
        tarjeta=Sum("tarjeta"),
        total=Sum("total"),
    )

    efectivo = totales["efectivo"] or Decimal("0.00")
    tarjeta = totales["tarjeta"] or Decimal("0.00")
    total = totales["total"] or Decimal("0.00")

    return {
        "efectivo": efectivo,
        "tarjeta": tarjeta,
        "otro": total - efectivo - tarjeta,
        "total": total,
    }
