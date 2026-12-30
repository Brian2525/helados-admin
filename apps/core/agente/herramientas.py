from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher
from typing import Callable, Literal
import unicodedata

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from django.utils import timezone
from pydantic import BaseModel, ConfigDict, Field

from apps.compras.models import CuentaPorPagar, Proveedor
from apps.core.permissions import tiene_permiso_operacion
from apps.gastos.categorias import categorias_para_sucursales
from apps.gastos.models import CajaChica, CategoriaGasto, Gasto
from apps.gastos.services import registrar_gasto_caja_chica as ejecutar_gasto_caja_chica
from apps.inventario.models import (
    InventarioDiario, InventarioInicialAutorizado, MovimientoInventario,
    Producto, Receta, VarianteProducto,
)
from apps.inventario.services import (
    existencia_teorica_diaria, existencias_actuales_por_variante, registrar_entrada_inventario,
    registrar_merma as ejecutar_merma_inventario, registrar_preparacion,
)
from apps.servicios.models import ServicioRecurrente
from apps.sucursales.models import Empresa, Sucursal
from apps.ventas.models import CierreDiario, CorteCaja
from apps.ventas.services_cortes import (
    fecha_transicion_cortes, generar_corte_caja, resumen_pendiente_corte,
)


class ConsultaExistencias(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    producto: str = Field(
        min_length=1, max_length=100,
        description="Nombre específico del producto, conservando todas las palabras que lo identifican.",
    )


class ConsultaCatalogo(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    pagina: int = Field(default=1, ge=1, le=1000)


class EntradaExistencias(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    producto: str = Field(min_length=1, max_length=200, description="Nombre exacto del producto existente")
    variante: str = Field(min_length=1, max_length=200, description="Nombre exacto de la variante existente")
    cantidad: Decimal = Field(gt=0, max_digits=12, decimal_places=4, allow_inf_nan=False)
    unidad: Literal["unidad", "g", "ml", "kg", "l"] | None = None


class AltaProducto(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    producto: str = Field(min_length=1, max_length=200, description="Nombre del nuevo producto")
    variante: str = Field(min_length=1, max_length=200, description="Nombre de su primera variante")
    unidad: Literal["unidad", "g", "ml", "kg", "l"] = Field(description="Unidad de inventario")
    cantidad: Decimal = Field(gt=0, max_digits=12, decimal_places=4, allow_inf_nan=False)
    precio_venta: Decimal = Field(gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False)


class RegistroGasto(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    categoria: str = Field(min_length=1, max_length=100, description="Nombre de la categoría de gasto")
    descripcion: str = Field(min_length=1, max_length=255, description="Concepto o descripción del gasto")
    monto: Decimal = Field(gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
    fecha: date | None = Field(default=None, description="Fecha del gasto en formato YYYY-MM-DD")


class RegistroGastosLote(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    gastos: list[RegistroGasto] = Field(
        min_length=1, max_length=25,
        description="Lista de gastos a registrar en una sola operación (1 a 25 elementos).",
    )


class PreparacionMercancia(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    producto: str = Field(min_length=1, max_length=200, description="Nombre del producto con receta de preparación")
    variante: str = Field(min_length=1, max_length=200, description="Nombre de la variante a preparar")
    cantidad: Decimal = Field(gt=0, max_digits=12, decimal_places=4, allow_inf_nan=False)


class RegistroMerma(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    producto: str = Field(min_length=1, max_length=200, description="Nombre del producto")
    variante: str = Field(min_length=1, max_length=200, description="Nombre de la variante")
    cantidad: Decimal = Field(gt=0, max_digits=12, decimal_places=4, allow_inf_nan=False)
    motivo: Literal[
        "roto", "caducidad", "traslado_sucursal", "robo", "preparacion_fallida", "otro",
    ] = Field(description="Motivo de la merma")
    observaciones: str = Field(default="", max_length=500, description="Detalle opcional")


class GastoCajaChica(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    categoria: str = Field(min_length=1, max_length=100, description="Nombre de categoría activa (distinta de Nómina)")
    descripcion: str = Field(min_length=1, max_length=255, description="Concepto del gasto de caja chica")
    monto: Decimal = Field(gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False)


class RegistroCuentaPorPagar(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    proveedor: str = Field(min_length=1, max_length=200, description="Nombre del proveedor activo")
    categoria: str = Field(min_length=1, max_length=100, description="Nombre de categoría de gasto activa")
    descripcion: str = Field(min_length=1, max_length=255, description="Concepto del pendiente de pago")
    monto_total: Decimal = Field(gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
    fecha_vencimiento: date = Field(description="Fecha de vencimiento en formato YYYY-MM-DD")
    fecha: date | None = Field(default=None, description="Fecha del documento en formato YYYY-MM-DD")
    observaciones: str = Field(default="", max_length=500, description="Notas opcionales")


class RegistroServicioRecurrente(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    nombre: str = Field(min_length=1, max_length=100, description="Nombre del servicio (ej. Luz, Internet, Renta)")
    categoria: str = Field(min_length=1, max_length=100, description="Nombre de categoría de gasto activa")
    monto_estimado: Decimal = Field(gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
    dia_pago: int = Field(ge=1, le=31, description="Día del mes en que vence (1 a 31)")
    intervalo_meses: Literal[1, 2, 3, 6, 12] = Field(
        default=1, description="1=Mensual, 2=Bimestral, 3=Trimestral, 6=Semestral, 12=Anual",
    )
    fecha_primer_vencimiento: date | None = Field(
        default=None,
        description="Fecha YYYY-MM-DD del primer vencimiento (obligatoria si intervalo_meses != 1)",
    )
    proveedor: str = Field(default="", max_length=100, description="Nombre del proveedor (opcional)")
    observaciones: str = Field(default="", max_length=500, description="Notas opcionales")


class ConsultaCierreInventario(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ItemConteoInventario(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    producto: str = Field(min_length=1, max_length=200, description="Nombre del producto o variante contada")
    variante: str = Field(default="", max_length=200, description="Nombre de variante (opcional si el producto la identifica)")
    cantidad_fisica: Decimal = Field(ge=0, max_digits=12, decimal_places=4, allow_inf_nan=False)


class RegistroCierreInventarioLote(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    conteos: list[ItemConteoInventario] = Field(
        min_length=1, max_length=50,
        description="Lista de conteos físicos del día (1 a 50 productos/variantes).",
    )


class ConsultaCierreCaja(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class RegistroCorteCaja(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    efectivo_contado: Decimal = Field(
        ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False,
        description="Total de efectivo físico contado en caja (incluye fondo de cambio).",
    )


class ConsultaCuentasPorPagar(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    limite: int = Field(default=10, ge=1, le=25, description="Cantidad máxima de cuentas a mostrar (1 a 25)")


class ConsultaCategoriasGasto(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def filtro_nombre(termino, campos):
    fragmentos = {termino}
    if len(termino) > 5 and termino.endswith("es"):
        fragmentos.add(termino[:-2])
    elif len(termino) > 4 and termino.endswith("s"):
        fragmentos.add(termino[:-1])
    filtro = Q()
    for fragmento in fragmentos:
        for campo in campos:
            filtro |= Q(**{f"{campo}__icontains": fragmento})
    return filtro


def _norm_catalogo(texto):
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFKD", texto or "")
        if not unicodedata.combining(c)
    )
    return " ".join(sin_acentos.lower().split())


def _stem_basico(texto):
    palabras = []
    for palabra in _norm_catalogo(texto).split():
        if len(palabra) > 5 and palabra.endswith("es"):
            palabras.append(palabra[:-2])
        elif len(palabra) > 4 and palabra.endswith("s"):
            palabras.append(palabra[:-1])
        else:
            palabras.append(palabra)
    return " ".join(palabras)


def buscar_variante_difusa(catalogo, consulta, permitir_auto=True):
    q = _stem_basico(consulta)
    if len(q) < 3:
        return None, []
    puntajes = []
    for variante in catalogo[:200]:
        completo = _stem_basico(f"{variante.producto.nombre} {variante.nombre}")
        solo_prod = _stem_basico(variante.producto.nombre)
        solo_var = _stem_basico(variante.nombre)
        ratio = max(
            SequenceMatcher(None, q, completo).ratio(),
            SequenceMatcher(None, q, solo_prod).ratio(),
            SequenceMatcher(None, q, solo_var).ratio(),
        )
        if ratio >= 0.65:
            puntajes.append((ratio, variante))
    puntajes.sort(key=lambda item: item[0], reverse=True)
    if not puntajes:
        return None, []
    mejor_ratio, mejor_variante = puntajes[0]
    segundo_ratio = puntajes[1][0] if len(puntajes) > 1 else 0.0
    if permitir_auto and mejor_ratio >= 0.85 and (len(puntajes) == 1 or mejor_ratio - segundo_ratio >= 0.12):
        return mejor_variante, []
    return None, [v for _, v in puntajes[:3]]


def contexto_catalogo_inventario_para_llm(sucursal):
    variantes = list(
        VarianteProducto.objects.select_related("producto")
        .filter(
            activo=True, producto__activo=True, producto__empresa_id=sucursal.empresa_id,
        )
        .exclude(sucursales_deshabilitadas__sucursal=sucursal)
        .order_by("producto__nombre", "nombre", "pk")[:80]
    )
    if not variantes:
        return None
    return {
        "catalogo_inventario": [
            {
                "producto": v.producto.nombre,
                "variante": v.nombre,
                "unidad": v.get_unidad_medida_display(),
                "controlar_inventario": v.producto.controlar_inventario,
            }
            for v in variantes
        ]
    }


def resolver_entrada(sucursal, datos):
    catalogo = VarianteProducto.objects.select_related("producto").filter(
        activo=True, producto__activo=True, producto__controlar_inventario=True,
        producto__empresa_id=sucursal.empresa_id,
    ).exclude(sucursales_deshabilitadas__sucursal=sucursal)
    variantes = list(catalogo.filter(
        producto__nombre__iexact=datos.producto, nombre__iexact=datos.variante,
    )[:2])
    if not variantes:
        terminos = [palabra for palabra in f"{datos.producto} {datos.variante}".split() if len(palabra) > 2]
        if terminos:
            coincidencia = Q()
            for termino in terminos:
                coincidencia &= filtro_nombre(termino, ("producto__nombre", "nombre"))
            variantes = list(catalogo.filter(coincidencia).distinct()[:3])
    if not variantes:
        _, sugerencias = buscar_variante_difusa(
            catalogo, f"{datos.producto} {datos.variante}", permitir_auto=False,
        )
        if sugerencias:
            opciones = ", ".join(str(v) for v in sugerencias)
            raise DjangoValidationError(
                f"Especifica un producto y variante únicos y activos de esta sucursal. "
                f"¿Quisiste decir: {opciones}?"
            )
    if len(variantes) != 1:
        raise DjangoValidationError("Especifica un producto y variante únicos y activos de esta sucursal.")
    variante = variantes[0]
    if existencias_actuales_por_variante(sucursal).get(variante.pk, {}).get("cantidad_teorica") is None:
        raise DjangoValidationError("Esta variante no tiene inventario inicial para registrar la recepción.")
    return variante


def preparar_entrada(usuario, sucursal, datos):
    variante = resolver_entrada(sucursal, datos)
    if datos.unidad and datos.unidad != variante.unidad_medida:
        raise DjangoValidationError(
            f"La unidad de inventario de {variante} es {variante.get_unidad_medida_display()}. "
            "Revisa la cantidad y vuelve a solicitar la recepción."
        )
    return datos.model_copy(update={
        "producto": variante.producto.nombre, "variante": variante.nombre,
        "unidad": variante.unidad_medida,
    })


def recibir_existencias(usuario, sucursal, datos):
    variante = resolver_entrada(sucursal, datos)
    saldo_anterior = existencias_actuales_por_variante(sucursal).get(variante.pk, {}).get("cantidad_teorica")
    registrar_entrada_inventario(
        sucursal=sucursal, variante=variante, cantidad=datos.cantidad, usuario=usuario,
        observaciones="[AURORA] Recepción confirmada desde AURORA.",
    )
    unidad = variante.get_unidad_medida_display()
    resumen = f"Recibidas {datos.cantidad} {unidad} de {variante} en {sucursal.nombre}."
    if saldo_anterior is not None:
        saldo_nuevo = saldo_anterior + datos.cantidad
        resumen += f" Saldo anterior: {saldo_anterior} {unidad} · Nuevo saldo: {saldo_nuevo} {unidad}."
    return resumen


def preparar_alta_producto(usuario, sucursal, datos):
    if not InventarioInicialAutorizado.objects.filter(
        sucursal=sucursal, estado=InventarioInicialAutorizado.Estado.AUTORIZADO,
        fecha_corte__lt=timezone.now(),
    ).exists():
        raise DjangoValidationError(
            "La sucursal necesita un inventario inicial autorizado antes de recibir existencias."
        )
    if Producto.objects.filter(empresa_id=sucursal.empresa_id, nombre__iexact=datos.producto).exists():
        raise DjangoValidationError("Ya existe un producto con ese nombre en la empresa.")
    return datos


def crear_producto_con_existencias(usuario, sucursal, datos):
    Empresa.objects.select_for_update().get(pk=sucursal.empresa_id)
    if not InventarioInicialAutorizado.objects.filter(
        sucursal=sucursal, estado=InventarioInicialAutorizado.Estado.AUTORIZADO,
        fecha_corte__lt=timezone.now(),
    ).exists():
        raise DjangoValidationError("La sucursal necesita un inventario inicial autorizado antes de recibir existencias.")
    if Producto.objects.filter(empresa_id=sucursal.empresa_id, nombre__iexact=datos.producto).exists():
        raise DjangoValidationError("Ya existe un producto con ese nombre en la empresa.")
    producto = Producto.objects.create(
        empresa_id=sucursal.empresa_id, nombre=datos.producto,
        tipo=Producto.TipoProducto.TERMINADO, controlar_inventario=True,
    )
    variante = VarianteProducto.objects.create(
        producto=producto, nombre=datos.variante,
        unidad_medida=datos.unidad, precio_venta=datos.precio_venta,
    )
    registrar_entrada_inventario(
        sucursal=sucursal, variante=variante, cantidad=datos.cantidad, usuario=usuario,
        observaciones="[AURORA] Recepción inicial confirmada desde AURORA.",
    )
    return f"Creado {variante} con precio {datos.precio_venta} y recibidas {datos.cantidad} {variante.get_unidad_medida_display()}."


def listar_productos(usuario, sucursal, datos):
    productos = (
        VarianteProducto.objects.filter(
            activo=True, producto__activo=True, producto__empresa_id=sucursal.empresa_id,
        )
        .exclude(sucursales_deshabilitadas__sucursal=sucursal)
        .values_list("producto_id", "producto__nombre")
        .distinct()
        .order_by("producto__nombre", "producto_id")
    )
    total = productos.count()
    if not total:
        return "No hay productos activos disponibles en esta sucursal."
    inicio = (datos.pagina - 1) * 20
    nombres = [nombre for _, nombre in productos[inicio:inicio + 20]]
    if not nombres:
        return "No hay más productos en esa página."
    fin = min(inicio + len(nombres), total)
    return f"Productos disponibles ({inicio + 1}-{fin} de {total}) — {sucursal.nombre}\n" + "\n".join(nombres)


def variantes_por_nombre(sucursal, nombre):
    terminos = [termino for termino in nombre.split() if len(termino) > 2]
    if not terminos:
        terminos = [nombre]
    coincidencia = Q()
    for termino in terminos:
        coincidencia &= filtro_nombre(termino, ("producto__nombre", "nombre"))
    return VarianteProducto.objects.select_related("producto").filter(
        activo=True, producto__activo=True, producto__empresa_id=sucursal.empresa_id,
    ).filter(coincidencia).exclude(sucursales_deshabilitadas__sucursal=sucursal)


def consultar_existencias(usuario, sucursal, datos):
    catalogo = variantes_por_nombre(sucursal, datos.producto)
    variantes = list(catalogo.filter(producto__controlar_inventario=True).order_by("pk")[:11])
    if not variantes:
        if catalogo.filter(producto__controlar_inventario=False).exists():
            return "Encontré el producto, pero no tiene activado Controlar inventario; no hay existencias teóricas para consultar."
        catalogo_sucursal = VarianteProducto.objects.select_related("producto").filter(
            activo=True, producto__activo=True, producto__controlar_inventario=True,
            producto__empresa_id=sucursal.empresa_id,
        ).exclude(sucursales_deshabilitadas__sucursal=sucursal)
        unica, sugerencias = buscar_variante_difusa(catalogo_sucursal, datos.producto)
        if unica:
            variantes = [unica]
        elif sugerencias:
            opciones = ", ".join(str(v) for v in sugerencias)
            return f"No encontré «{datos.producto}» exacto en esta sucursal. ¿Quisiste decir: {opciones}?"
        else:
            return "No encontré productos con ese nombre en esta sucursal."
    if len(variantes) > 10:
        return "Hay más de diez coincidencias. Escribe un nombre más específico."
    filas = existencias_actuales_por_variante(sucursal)
    lineas = []
    for variante in variantes:
        cantidad = filas.get(variante.pk, {}).get("cantidad_teorica")
        valor = "sin datos" if cantidad is None else f"{cantidad} {variante.get_unidad_medida_display()}"
        lineas.append(f"{variante} — {valor}")
    return f"Existencias teóricas — {sucursal.nombre}\n" + "\n".join(lineas)


def listar_variantes(usuario, sucursal, datos):
    terminos = [termino for termino in datos.producto.split() if len(termino) > 2]
    if not terminos:
        terminos = [datos.producto]
    variantes = VarianteProducto.objects.select_related("producto").filter(
        activo=True, producto__activo=True, producto__empresa_id=sucursal.empresa_id,
    ).exclude(sucursales_deshabilitadas__sucursal=sucursal)
    for termino in terminos:
        variantes = variantes.filter(filtro_nombre(termino, ("producto__nombre",)))
    coincidencias = list(variantes.order_by("pk")[:11])
    if not coincidencias:
        return "No encontré variantes de ese producto en esta sucursal."
    if len(coincidencias) > 10:
        return "Hay más de diez variantes. Escribe un nombre de producto más específico."
    if len({variante.producto_id for variante in coincidencias}) > 1:
        nombres = sorted({variante.producto.nombre for variante in coincidencias})
        return "Encontré varios productos: " + ", ".join(nombres) + ". Especifica uno."
    return f"Variantes disponibles — {sucursal.nombre}\n" + "\n".join(str(variante) for variante in coincidencias)


def categorias_gasto_disponibles(sucursal):
    return (
        categorias_para_sucursales(Sucursal.objects.filter(pk=sucursal.pk))
        .filter(activa=True)
        .select_related("empresa")
    )


def resolver_categoria_gasto(sucursal, nombre):
    qs = categorias_gasto_disponibles(sucursal)
    exactas = list(qs.filter(nombre__iexact=nombre)[:3])
    if len(exactas) == 1:
        return exactas[0]
    if len(exactas) > 1:
        empresa = [c for c in exactas if c.empresa_id == sucursal.empresa_id]
        if len(empresa) == 1:
            return empresa[0]
        raise DjangoValidationError(
            "Hay varias categorías con ese nombre. Especifica una distinta."
        )
    parciales = list(qs.filter(filtro_nombre(nombre, ("nombre",))).distinct()[:4])
    if len(parciales) == 1:
        return parciales[0]
    if len(parciales) > 1:
        opciones = ", ".join(c.nombre for c in parciales)
        raise DjangoValidationError(
            f"Encontré varias categorías parecidas: {opciones}. Indica cuál usar."
        )
    disponibles = list(qs.values_list("nombre", flat=True)[:10])
    if disponibles:
        raise DjangoValidationError(
            "No encontré esa categoría de gasto. Disponibles: " + ", ".join(disponibles) + "."
        )
    raise DjangoValidationError("No hay categorías de gasto activas para esta sucursal.")


def ejemplos_gastos_empresa(sucursal, limite=25):
    filas = (
        Gasto.objects.filter(
            sucursal__empresa_id=sucursal.empresa_id,
            estado=Gasto.Estado.REGISTRADO,
            categoria__activa=True,
        )
        .exclude(descripcion__isnull=True)
        .exclude(descripcion="")
        .order_by("-created_at", "-id")
        .values_list("descripcion", "categoria__nombre")[:80]
    )
    vistos = set()
    ejemplos = []
    for concepto, categoria in filas:
        clave = concepto.strip().casefold()
        if not clave or clave in vistos:
            continue
        vistos.add(clave)
        ejemplos.append({"concepto": concepto.strip(), "categoria": categoria})
        if len(ejemplos) >= limite:
            break
    return ejemplos


def contexto_gastos_para_llm(sucursal):
    categorias = list(
        categorias_gasto_disponibles(sucursal)
        .order_by("nombre", "pk")
        .values_list("nombre", flat=True)[:60]
    )
    if not categorias:
        return None
    return {
        "categorias_disponibles": categorias,
        "ejemplos_recientes_empresa": ejemplos_gastos_empresa(sucursal),
    }


def listar_categorias_gasto(usuario, sucursal, datos):
    nombres = list(
        categorias_gasto_disponibles(sucursal)
        .order_by("nombre", "pk")
        .values_list("nombre", flat=True)
    )
    if not nombres:
        return f"No hay categorías de gasto activas en {sucursal.nombre}."
    return f"Categorías de gasto disponibles — {sucursal.nombre}\n" + "\n".join(nombres)


def preparar_gasto(usuario, sucursal, datos):
    categoria = resolver_categoria_gasto(sucursal, datos.categoria)
    fecha = datos.fecha or timezone.localdate()
    return datos.model_copy(update={"categoria": categoria.nombre, "fecha": fecha})


def registrar_gasto(usuario, sucursal, datos):
    if not tiene_permiso_operacion(usuario, sucursal=sucursal, modulos=("finanzas",)):
        raise DjangoValidationError("No tienes permiso para registrar gastos en esta sucursal.")
    categoria = resolver_categoria_gasto(sucursal, datos.categoria)
    fecha = datos.fecha or timezone.localdate()
    gasto = Gasto(
        sucursal=sucursal,
        categoria=categoria,
        descripcion=datos.descripcion,
        monto=datos.monto,
        fecha=fecha,
        usuario=usuario,
        estado=Gasto.Estado.REGISTRADO,
    )
    gasto.full_clean()
    gasto.save()
    return (
        f"Gasto registrado (#{gasto.pk}) en {sucursal.nombre}: "
        f"{categoria.nombre} — {datos.descripcion} por ${datos.monto} ({fecha.isoformat()})."
    )


def preparar_gastos_lote(usuario, sucursal, datos):
    hoy = timezone.localdate()
    items = []
    for indice, item in enumerate(datos.gastos, start=1):
        try:
            categoria = resolver_categoria_gasto(sucursal, item.categoria)
        except DjangoValidationError as exc:
            raise DjangoValidationError(f"Gasto #{indice} («{item.descripcion}»): {exc.messages[0]}")
        items.append(item.model_copy(update={"categoria": categoria.nombre, "fecha": item.fecha or hoy}))
    return RegistroGastosLote(gastos=items)


def registrar_gastos_lote(usuario, sucursal, datos):
    if not tiene_permiso_operacion(usuario, sucursal=sucursal, modulos=("finanzas",)):
        raise DjangoValidationError("No tienes permiso para registrar gastos en esta sucursal.")
    hoy = timezone.localdate()
    total = Decimal("0.00")
    lineas = []
    for item in datos.gastos:
        categoria = resolver_categoria_gasto(sucursal, item.categoria)
        fecha = item.fecha or hoy
        gasto = Gasto(
            sucursal=sucursal,
            categoria=categoria,
            descripcion=item.descripcion,
            monto=item.monto,
            fecha=fecha,
            usuario=usuario,
            estado=Gasto.Estado.REGISTRADO,
        )
        gasto.full_clean()
        gasto.save()
        total += item.monto
        lineas.append(f"#{gasto.pk} · {item.descripcion} ({categoria.nombre}) — ${item.monto}")
    return (
        f"Se registraron {len(lineas)} gastos en {sucursal.nombre} (Total: ${total}):\n"
        + "\n".join(lineas)
    )


def resolver_preparacion(sucursal, datos):
    catalogo = VarianteProducto.objects.select_related("producto").filter(
        activo=True, producto__activo=True, producto__empresa_id=sucursal.empresa_id,
        receta__activa=True, receta__momento_consumo=Receta.MomentoConsumo.PREPARACION,
    ).exclude(sucursales_deshabilitadas__sucursal=sucursal)
    variantes = list(catalogo.filter(
        producto__nombre__iexact=datos.producto, nombre__iexact=datos.variante,
    )[:2])
    if not variantes:
        terminos = [palabra for palabra in f"{datos.producto} {datos.variante}".split() if len(palabra) > 2]
        if not terminos:
            raise DjangoValidationError("Especifica un producto y variante únicos con receta de preparación.")
        coincidencia = Q()
        for termino in terminos:
            coincidencia &= filtro_nombre(termino, ("producto__nombre", "nombre"))
        variantes = list(catalogo.filter(coincidencia).distinct()[:3])
    if len(variantes) != 1:
        raise DjangoValidationError(
            "Especifica un producto y variante únicos con receta activa de preparación en esta sucursal."
        )
    return variantes[0]


def validar_insumos_preparacion(sucursal, variante, cantidad):
    receta = (
        Receta.objects.prefetch_related("detalles__insumo__producto")
        .filter(
            variante_vendida=variante, activa=True,
            momento_consumo=Receta.MomentoConsumo.PREPARACION,
        )
        .first()
    )
    if not receta:
        raise DjangoValidationError("Este producto no tiene una receta activa de preparación.")
    filas = existencias_actuales_por_variante(sucursal)
    faltantes = []
    for detalle in receta.detalles.all():
        insumo = detalle.insumo
        if not insumo.producto.controlar_inventario:
            continue
        necesaria = cantidad * detalle.cantidad
        unidad = insumo.get_unidad_medida_display()
        disponible = filas.get(insumo.pk, {}).get("cantidad_teorica")
        if disponible is None:
            faltantes.append(
                f"• {insumo}: sin inventario inicial registrado (necesitas {necesaria} {unidad})."
            )
        elif disponible < necesaria:
            falta = necesaria - disponible
            faltantes.append(
                f"• {insumo}: disponible {disponible} {unidad}, necesitas {necesaria} {unidad} (faltan {falta} {unidad})."
            )
    if faltantes:
        raise DjangoValidationError(
            f"No hay suficiente existencia para preparar {cantidad} de {variante}:\n"
            + "\n".join(faltantes)
            + "\nRegistra primero la llegada de material antes de continuar."
        )


def aviso_recepcion_duplicada_hoy(sucursal, variante, cantidad):
    hoy = timezone.localdate()
    previo = (
        MovimientoInventario.objects.select_related("usuario")
        .filter(
            sucursal=sucursal, variante=variante,
            tipo=MovimientoInventario.TipoMovimiento.COMPRA,
            cantidad=cantidad,
            fecha_hora__date=hoy,
        )
        .order_by("-fecha_hora", "-id")
        .first()
    )
    if not previo:
        return None
    hora = timezone.localtime(previo.fecha_hora).strftime("%H:%M")
    autor = previo.usuario.get_full_name() or previo.usuario.username if previo.usuario_id else "otro usuario"
    unidad = variante.get_unidad_medida_display()
    return (
        f"Posible duplicado: hoy a las {hora} ya se registró una recepción de "
        f"{cantidad} {unidad} (por {autor}). Confirma solo si es una entrega distinta."
    )


def preparar_mercancia_validar(usuario, sucursal, datos):
    variante = resolver_preparacion(sucursal, datos)
    validar_insumos_preparacion(sucursal, variante, datos.cantidad)
    return datos.model_copy(update={
        "producto": variante.producto.nombre, "variante": variante.nombre,
    })


def ejecutar_preparacion_mercancia(usuario, sucursal, datos):
    variante = resolver_preparacion(sucursal, datos)
    validar_insumos_preparacion(sucursal, variante, datos.cantidad)
    registrar_preparacion(
        sucursal=sucursal, variante=variante, cantidad=datos.cantidad, usuario=usuario,
        prefijo_observaciones="[AURORA] ",
    )
    return (
        f"Preparación registrada en {sucursal.nombre}: {datos.cantidad} "
        f"{variante.get_unidad_medida_display()} de {variante}."
    )


def preparar_merma(usuario, sucursal, datos):
    variante = resolver_entrada(sucursal, datos)
    return datos.model_copy(update={
        "producto": variante.producto.nombre, "variante": variante.nombre,
    })


def registrar_merma_agente(usuario, sucursal, datos):
    variante = resolver_entrada(sucursal, datos)
    saldo_anterior = existencias_actuales_por_variante(sucursal).get(variante.pk, {}).get("cantidad_teorica")
    ejecutar_merma_inventario(
        sucursal=sucursal,
        variante=variante,
        cantidad=datos.cantidad,
        usuario=usuario,
        motivo=datos.motivo,
        observaciones=f"[AURORA] {datos.observaciones}" if datos.observaciones else "[AURORA] Merma confirmada desde AURORA.",
    )
    unidad = variante.get_unidad_medida_display()
    resumen = f"Merma registrada en {sucursal.nombre}: {datos.cantidad} {unidad} de {variante} (motivo: {datos.motivo})."
    if saldo_anterior is not None:
        resumen += f" Saldo anterior: {saldo_anterior} {unidad} · Nuevo saldo: {saldo_anterior - datos.cantidad} {unidad}."
    return resumen


def resolver_categoria_caja_chica(sucursal, nombre):
    qs = categorias_gasto_disponibles(sucursal).exclude(codigo_sistema=CategoriaGasto.CODIGO_NOMINA)
    exactas = list(qs.filter(nombre__iexact=nombre)[:3])
    if len(exactas) == 1:
        return exactas[0]
    if len(exactas) > 1:
        empresa = [c for c in exactas if c.empresa_id == sucursal.empresa_id]
        if len(empresa) == 1:
            return empresa[0]
        raise DjangoValidationError("Hay varias categorías con ese nombre. Especifica una distinta.")
    parciales = list(qs.filter(filtro_nombre(nombre, ("nombre",))).distinct()[:4])
    if len(parciales) == 1:
        return parciales[0]
    if len(parciales) > 1:
        opciones = ", ".join(c.nombre for c in parciales)
        raise DjangoValidationError(f"Encontré varias categorías parecidas: {opciones}. Indica cuál usar.")
    disponibles = list(qs.values_list("nombre", flat=True)[:10])
    if disponibles:
        raise DjangoValidationError(
            "No encontré esa categoría para caja chica. Disponibles: " + ", ".join(disponibles) + "."
        )
    raise DjangoValidationError("No hay categorías activas disponibles para caja chica.")


def aviso_gasto_caja_chica_duplicado_hoy(sucursal, monto, descripcion):
    hoy = timezone.localdate()
    previo = (
        Gasto.objects.select_related("usuario", "categoria")
        .filter(
            sucursal=sucursal,
            origen_fondos=Gasto.OrigenFondos.CAJA_CHICA,
            estado=Gasto.Estado.REGISTRADO,
            fecha=hoy,
            monto=monto,
        )
        .order_by("-created_at", "-id")
        .first()
    )
    if not previo:
        return None
    autor = previo.usuario.get_full_name() or previo.usuario.username if previo.usuario_id else "otro usuario"
    return (
        f"Posible duplicado: hoy ya se registró un gasto de caja chica por ${monto} "
        f"(«{previo.descripcion or previo.categoria.nombre}», por {autor}). "
        "Confirma solo si es un gasto distinto."
    )


def preparar_gasto_caja_chica(usuario, sucursal, datos):
    categoria = resolver_categoria_caja_chica(sucursal, datos.categoria)
    caja = CajaChica.objects.filter(sucursal=sucursal, activa=True).first()
    if not caja:
        raise DjangoValidationError("Esta sucursal no tiene una caja chica activa.")
    if caja.saldo_actual < datos.monto:
        raise DjangoValidationError(
            f"Saldo insuficiente en caja chica (disponible: ${caja.saldo_actual})."
        )
    return datos.model_copy(update={"categoria": categoria.nombre})


def registrar_gasto_caja_chica_agente(usuario, sucursal, datos):
    categoria = resolver_categoria_caja_chica(sucursal, datos.categoria)
    gasto = ejecutar_gasto_caja_chica(
        sucursal=sucursal,
        categoria=categoria,
        monto=datos.monto,
        descripcion=datos.descripcion,
        usuario=usuario,
    )
    caja = CajaChica.objects.filter(sucursal=sucursal).first()
    saldo_txt = f" · Saldo restante: ${caja.saldo_actual}" if caja else ""
    return (
        f"Gasto de caja chica registrado (#{gasto.pk}) en {sucursal.nombre}: "
        f"{categoria.nombre} — {datos.descripcion} por ${datos.monto}{saldo_txt}."
    )


def proveedores_disponibles(sucursal):
    if not sucursal.empresa_id:
        return Proveedor.objects.none()
    return Proveedor.objects.filter(
        activo=True,
        propietario_id=sucursal.empresa.propietario_id,
    ).order_by("nombre", "pk")


def cierre_diario_finalizado_hoy(sucursal, fecha):
    return CierreDiario.objects.filter(
        sucursal=sucursal,
        fecha=fecha,
        estado__in=[CierreDiario.Estado.COMPLETADO, CierreDiario.Estado.REVISADO],
    ).exists()


def variantes_controladas_cierre(sucursal):
    return (
        VarianteProducto.objects.select_related("producto")
        .filter(
            activo=True,
            producto__activo=True,
            producto__controlar_inventario=True,
            producto__empresa_id=sucursal.empresa_id,
        )
        .exclude(sucursales_deshabilitadas__sucursal=sucursal)
        .order_by("producto__nombre", "nombre", "pk")
    )


def contexto_cierre_inventario_para_llm(sucursal):
    variantes = list(variantes_controladas_cierre(sucursal)[:80])
    if not variantes:
        return None
    return {
        "variantes_controladas": [
            {"producto": v.producto.nombre, "variante": v.nombre, "unidad": v.get_unidad_medida_display()}
            for v in variantes
        ]
    }


def resolver_variante_cierre(sucursal, item):
    catalogo = variantes_controladas_cierre(sucursal)
    if item.variante:
        exactas = list(catalogo.filter(
            producto__nombre__iexact=item.producto, nombre__iexact=item.variante,
        )[:2])
        if len(exactas) == 1:
            return exactas[0]
    else:
        exactas = list(catalogo.filter(
            Q(producto__nombre__iexact=item.producto) | Q(nombre__iexact=item.producto),
        )[:2])
        if len(exactas) == 1:
            return exactas[0]
    texto = f"{item.producto} {item.variante}".strip()
    terminos = [p for p in texto.split() if len(p) > 2]
    if not terminos:
        raise DjangoValidationError(f"No se pudo identificar «{texto}» como variante controlada única.")
    coincidencia = Q()
    for termino in terminos:
        coincidencia &= filtro_nombre(termino, ("producto__nombre", "nombre"))
    halladas = list(catalogo.filter(coincidencia).distinct()[:3])
    if not halladas:
        _, sugerencias = buscar_variante_difusa(catalogo, texto, permitir_auto=False)
        if sugerencias:
            opciones = ", ".join(str(v) for v in sugerencias)
            raise DjangoValidationError(
                f"No encontré «{texto}» exacto en {sucursal.nombre}. ¿Quisiste decir: {opciones}?"
            )
    if len(halladas) != 1:
        raise DjangoValidationError(
            f"«{texto}» no coincide con una única variante controlada activa en {sucursal.nombre}."
        )
    return halladas[0]


def consultar_pendientes_cierre_inventario(usuario, sucursal, datos):
    hoy = timezone.localdate()
    existencias = existencia_teorica_diaria(sucursal=sucursal, fecha=hoy)
    if not existencias:
        return f"No hay variantes con control de inventario en {sucursal.nombre}."
    contados = set(
        InventarioDiario.objects.filter(sucursal=sucursal, fecha=hoy)
        .values_list("variante_id", flat=True)
    )
    pendientes = [e for e in existencias if e["variante"].pk not in contados]
    lineas = [
        f"Cierre de inventario — {sucursal.nombre} ({hoy.isoformat()})",
        f"Contados hoy: {len(existencias) - len(pendientes)} de {len(existencias)}",
    ]
    if cierre_diario_finalizado_hoy(sucursal, hoy):
        lineas.append("El cierre diario ya fue finalizado; no se pueden modificar conteos.")
        return "\n".join(lineas)
    if not pendientes:
        lineas.append("Todas las variantes controladas ya tienen conteo registrado hoy.")
        return "\n".join(lineas)
    lineas.append("Pendientes de contar:")
    for item in pendientes[:20]:
        v = item["variante"]
        teorico = item["cantidad_teorica"]
        txt = "sin base" if teorico is None else f"{teorico} {v.get_unidad_medida_display()}"
        lineas.append(f"• {v} (teórico: {txt})")
    if len(pendientes) > 20:
        lineas.append(f"…y {len(pendientes) - 20} más.")
    return "\n".join(lineas)


def preparar_cierre_inventario_lote(usuario, sucursal, datos):
    hoy = timezone.localdate()
    if cierre_diario_finalizado_hoy(sucursal, hoy):
        raise DjangoValidationError(
            "El cierre diario ya fue finalizado. No puedes modificar el inventario."
        )
    resueltos = []
    vistos = set()
    for indice, item in enumerate(datos.conteos, start=1):
        try:
            variante = resolver_variante_cierre(sucursal, item)
        except DjangoValidationError as exc:
            raise DjangoValidationError(f"Conteo #{indice}: {exc.messages[0]}")
        if variante.pk in vistos:
            raise DjangoValidationError(
                f"La variante «{variante}» aparece repetida en la lista. Consolídala en una sola línea."
            )
        vistos.add(variante.pk)
        resueltos.append(ItemConteoInventario(
            producto=variante.producto.nombre,
            variante=variante.nombre,
            cantidad_fisica=item.cantidad_fisica,
        ))
    return RegistroCierreInventarioLote(conteos=resueltos)


def ejecutar_cierre_inventario_lote(usuario, sucursal, datos):
    hoy = timezone.localdate()
    if cierre_diario_finalizado_hoy(sucursal, hoy):
        raise DjangoValidationError(
            "El cierre diario ya fue finalizado. No puedes modificar el inventario."
        )
    existencias = existencia_teorica_diaria(sucursal=sucursal, fecha=hoy)
    por_id = {item["variante"].pk: item for item in existencias}
    lineas = []
    for conteo in datos.conteos:
        variante = resolver_variante_cierre(sucursal, conteo)
        info = por_id.get(variante.pk, {})
        teorico = info.get("cantidad_teorica")
        consumo = info.get("consumo_teorico")
        InventarioDiario.objects.update_or_create(
            sucursal=sucursal,
            fecha=hoy,
            variante=variante,
            defaults={
                "cantidad": conteo.cantidad_fisica,
                "cantidad_teorica": teorico,
                "consumo_teorico": consumo,
                "usuario": usuario,
            },
        )
        unidad = variante.get_unidad_medida_display()
        if teorico is not None:
            dif = conteo.cantidad_fisica - teorico
            lineas.append(f"• {variante}: físico {conteo.cantidad_fisica} {unidad} (dif: {dif:+} {unidad})")
        else:
            lineas.append(f"• {variante}: físico {conteo.cantidad_fisica} {unidad}")
    contados_total = InventarioDiario.objects.filter(sucursal=sucursal, fecha=hoy).count()
    faltantes = max(len(existencias) - contados_total, 0)
    resumen = (
        f"Cierre de inventario registrado ({len(lineas)} variantes) en {sucursal.nombre}:\n"
        + "\n".join(lineas)
    )
    if faltantes:
        resumen += f"\nAún faltan {faltantes} variante(s) por contar hoy."
    else:
        resumen += "\nTodas las variantes controladas de hoy quedaron contadas."
    return resumen


def consultar_estado_cierre_caja(usuario, sucursal, datos):
    hoy = timezone.localdate()
    if hoy < fecha_transicion_cortes():
        return f"El flujo de cortes de caja aún no está activo para {sucursal.nombre}."
    resumen = resumen_pendiente_corte(sucursal=sucursal, fecha=hoy)
    cortes = list(CorteCaja.objects.filter(sucursal=sucursal, fecha=hoy).order_by("pk"))
    lineas = [
        f"Estado de cierre de caja — {sucursal.nombre} ({hoy.isoformat()})",
        f"Cortes registrados hoy: {len(cortes)}",
        f"Ventas pendientes de corte: {resumen['numero_ventas']}",
    ]
    if resumen["numero_ventas"] > 0:
        lineas.extend([
            f"Total pendiente: ${resumen['total']:.2f} (Efectivo: ${resumen['efectivo']:.2f} · "
            f"Tarjeta: ${resumen['tarjeta']:.2f} · Otro: ${resumen['otro']:.2f})",
            f"Fondo de cambio: ${resumen['fondo_cambio']:.2f}",
            f"Efectivo esperado en caja: ${resumen['efectivo_esperado']:.2f}",
            "Para registrar el corte escribe: «Cierre de caja, conté $[monto]».",
        ])
    else:
        lineas.append("No hay ventas pendientes de corte en este momento.")
    return "\n".join(lineas)


def preparar_corte_caja(usuario, sucursal, datos):
    hoy = timezone.localdate()
    if hoy < fecha_transicion_cortes():
        raise DjangoValidationError("El flujo de cortes de caja aún no está activo.")
    resumen = resumen_pendiente_corte(sucursal=sucursal, fecha=hoy)
    if resumen["numero_ventas"] == 0:
        raise DjangoValidationError("No hay ventas pendientes de corte en esta sucursal.")
    return datos


def ejecutar_corte_caja(usuario, sucursal, datos):
    hoy = timezone.localdate()
    corte = generar_corte_caja(
        sucursal=sucursal,
        usuario=usuario,
        fecha=hoy,
        fecha_transicion=fecha_transicion_cortes(),
        efectivo_contado=datos.efectivo_contado,
    )
    if corte is None:
        raise DjangoValidationError("No hay ventas pendientes de corte en esta sucursal.")
    esperado = corte.efectivo + corte.fondo_cambio
    diferencia = datos.efectivo_contado - esperado
    retiro = max(datos.efectivo_contado - corte.fondo_cambio, Decimal("0.00"))
    etiqueta_dif = "exacto" if diferencia == 0 else ("sobrante" if diferencia > 0 else "faltante")
    return (
        f"Corte de caja registrado (#{corte.pk}) en {sucursal.nombre}:\n"
        f"Efectivo esperado: ${esperado:.2f} · Contado: ${datos.efectivo_contado:.2f}\n"
        f"Diferencia: ${diferencia:.2f} ({etiqueta_dif}) · Efectivo a retirar: ${retiro:.2f}."
    )


def preparar_servicio_recurrente(usuario, sucursal, datos):
    categoria = resolver_categoria_gasto(sucursal, datos.categoria)
    servicio = ServicioRecurrente(
        sucursal=sucursal,
        categoria=categoria,
        nombre=datos.nombre,
        proveedor=datos.proveedor,
        monto_estimado=datos.monto_estimado,
        dia_pago=datos.dia_pago,
        intervalo_meses=datos.intervalo_meses,
        fecha_primer_vencimiento=datos.fecha_primer_vencimiento,
        activo=True,
    )
    servicio.full_clean()
    return datos.model_copy(update={"categoria": categoria.nombre})


def registrar_servicio_recurrente_agente(usuario, sucursal, datos):
    if not tiene_permiso_operacion(usuario, sucursal=sucursal, modulos=("finanzas",)):
        raise DjangoValidationError("No tienes permiso para registrar servicios recurrentes.")
    categoria = resolver_categoria_gasto(sucursal, datos.categoria)
    observaciones = (
        f"[AURORA] {datos.observaciones}"
        if datos.observaciones
        else "[AURORA] Servicio recurrente registrado desde AURORA."
    )
    servicio = ServicioRecurrente(
        sucursal=sucursal,
        categoria=categoria,
        nombre=datos.nombre,
        proveedor=datos.proveedor,
        monto_estimado=datos.monto_estimado,
        dia_pago=datos.dia_pago,
        intervalo_meses=datos.intervalo_meses,
        fecha_primer_vencimiento=datos.fecha_primer_vencimiento,
        activo=True,
        observaciones=observaciones,
    )
    servicio.full_clean()
    servicio.save()
    frecuencia = dict(ServicioRecurrente.Frecuencia.choices).get(datos.intervalo_meses, "Mensual")
    return (
        f"Servicio recurrente registrado (#{servicio.pk}) en {sucursal.nombre}: "
        f"{servicio.nombre} ({categoria.nombre}) — ${datos.monto_estimado} {frecuencia}, día {datos.dia_pago}."
    )


def listar_cuentas_por_pagar(usuario, sucursal, datos):
    cuentas = list(
        CuentaPorPagar.objects.select_related("proveedor", "categoria")
        .filter(sucursal=sucursal)
        .order_by("-created_at", "-id")[:datos.limite]
    )
    if not cuentas:
        return f"No hay cuentas por pagar registradas en {sucursal.nombre}."
    lineas = [
        f"#{c.pk} · {c.proveedor.nombre} — {c.descripcion} ({c.categoria.nombre}) "
        f"| Total: ${c.monto_total} | Saldo: ${c.saldo} | Vence: {c.fecha_vencimiento.isoformat()} | {c.estatus}"
        for c in cuentas
    ]
    return f"Cuentas por pagar recientes ({len(cuentas)}) — {sucursal.nombre}\n" + "\n".join(lineas)


def resolver_proveedor(sucursal, nombre):
    qs = proveedores_disponibles(sucursal)
    exactos = list(qs.filter(nombre__iexact=nombre)[:3])
    if len(exactos) == 1:
        return exactos[0]
    if len(exactos) > 1:
        raise DjangoValidationError("Hay varios proveedores con ese nombre. Especifica uno distinto.")
    parciales = list(qs.filter(filtro_nombre(nombre, ("nombre",))).distinct()[:4])
    if len(parciales) == 1:
        return parciales[0]
    if len(parciales) > 1:
        opciones = ", ".join(p.nombre for p in parciales)
        raise DjangoValidationError(f"Encontré varios proveedores parecidos: {opciones}. Indica cuál usar.")
    disponibles = list(qs.values_list("nombre", flat=True)[:10])
    if disponibles:
        raise DjangoValidationError(
            "No encontré ese proveedor activo. Disponibles: " + ", ".join(disponibles) + "."
        )
    raise DjangoValidationError("No hay proveedores activos registrados para esta empresa.")


def contexto_cxp_para_llm(sucursal):
    proveedores = list(proveedores_disponibles(sucursal).values_list("nombre", flat=True)[:60])
    return {"proveedores_disponibles": proveedores} if proveedores else None


def aviso_cuenta_duplicada_hoy(sucursal, proveedor_nombre, monto_total, fecha_vencimiento):
    previa = (
        CuentaPorPagar.objects.select_related("proveedor")
        .filter(
            sucursal=sucursal,
            proveedor__nombre__iexact=proveedor_nombre,
            monto_total=monto_total,
            fecha_vencimiento=fecha_vencimiento,
        )
        .order_by("-created_at", "-id")
        .first()
    )
    if not previa:
        return None
    return (
        f"Posible duplicado: ya existe una cuenta por pagar a {previa.proveedor.nombre} "
        f"por ${monto_total} con vencimiento {fecha_vencimiento} («{previa.descripcion}»). "
        "Confirma solo si es un compromiso distinto."
    )


def preparar_cuenta_por_pagar(usuario, sucursal, datos):
    proveedor = resolver_proveedor(sucursal, datos.proveedor)
    categoria = resolver_categoria_gasto(sucursal, datos.categoria)
    fecha = datos.fecha or timezone.localdate()
    return datos.model_copy(update={
        "proveedor": proveedor.nombre,
        "categoria": categoria.nombre,
        "fecha": fecha,
    })


def registrar_cuenta_por_pagar_agente(usuario, sucursal, datos):
    if not tiene_permiso_operacion(usuario, sucursal=sucursal, modulos=("finanzas",)):
        raise DjangoValidationError("No tienes permiso para registrar cuentas por pagar.")
    proveedor = resolver_proveedor(sucursal, datos.proveedor)
    categoria = resolver_categoria_gasto(sucursal, datos.categoria)
    fecha = datos.fecha or timezone.localdate()
    observaciones = (
        f"[AURORA] {datos.observaciones}"
        if datos.observaciones
        else "[AURORA] Cuenta por pagar confirmada desde AURORA."
    )
    cuenta = CuentaPorPagar(
        sucursal=sucursal,
        proveedor=proveedor,
        categoria=categoria,
        fecha=fecha,
        fecha_vencimiento=datos.fecha_vencimiento,
        descripcion=datos.descripcion,
        monto_total=datos.monto_total,
        observaciones=observaciones,
    )
    cuenta.full_clean()
    cuenta.save()
    return (
        f"Cuenta por pagar registrada (#{cuenta.pk}) en {sucursal.nombre} (estado: Pendiente, sin pago ejecutado): "
        f"{proveedor.nombre} — {datos.descripcion} ({categoria.nombre}) por ${datos.monto_total}, "
        f"vence {datos.fecha_vencimiento.isoformat()}."
    )


def etiqueta_unidad(codigo):
    return dict(VarianteProducto.UnidadMedida.choices).get(codigo, codigo or "")


def resumen_operacion(op, sucursal):
    args = op.argumentos or {}
    if op.herramienta == "recibir_existencias":
        unidad = etiqueta_unidad(args.get("unidad"))
        filas = [
            ("Acción", "Recepción de mercancía (Compra)"),
            ("Sucursal", sucursal.nombre),
            ("Producto", args.get("producto", "")),
            ("Variante", args.get("variante", "")),
            ("Cantidad a sumar", f"{args.get('cantidad', '')} {unidad}".strip()),
        ]
        variante = VarianteProducto.objects.filter(
            activo=True, producto__activo=True, producto__empresa_id=sucursal.empresa_id,
            producto__nombre__iexact=args.get("producto", ""),
            nombre__iexact=args.get("variante", ""),
        ).exclude(sucursales_deshabilitadas__sucursal=sucursal).first()
        if variante:
            saldo_actual = existencias_actuales_por_variante(sucursal).get(variante.pk, {}).get("cantidad_teorica")
            if saldo_actual is not None:
                cantidad = Decimal(str(args["cantidad"]))
                filas.append(("Saldo actual", f"{saldo_actual} {unidad}".strip()))
                filas.append(("Saldo estimado al confirmar", f"{saldo_actual + cantidad} {unidad}".strip()))
            aviso = aviso_recepcion_duplicada_hoy(sucursal, variante, Decimal(str(args["cantidad"])))
            if aviso:
                filas.append(("Aviso de posible duplicado", aviso))
        return filas
    if op.herramienta == "crear_producto_con_existencias":
        unidad = etiqueta_unidad(args.get("unidad"))
        return [
            ("Acción", "Alta de producto terminado y recepción inicial (Compra)"),
            ("Empresa / Sucursal", f"{sucursal.empresa.nombre} · {sucursal.nombre}"),
            ("Producto nuevo", args.get("producto", "")),
            ("Variante", args.get("variante", "")),
            ("Precio de venta", f"${args.get('precio_venta', '')}"),
            ("Cantidad inicial a recibir", f"{args.get('cantidad', '')} {unidad}".strip()),
        ]
    if op.herramienta == "registrar_gasto":
        return [
            ("Acción", "Registro de gasto"),
            ("Empresa / Sucursal", f"{sucursal.empresa.nombre} · {sucursal.nombre}"),
            ("Categoría", args.get("categoria", "")),
            ("Concepto", args.get("descripcion", "")),
            ("Monto", f"${args.get('monto', '')}"),
            ("Fecha", args.get("fecha", "")),
        ]
    if op.herramienta == "preparar_mercancia":
        return [
            ("Acción", "Preparación de mercancía (receta)"),
            ("Sucursal", sucursal.nombre),
            ("Producto", args.get("producto", "")),
            ("Variante", args.get("variante", "")),
            ("Cantidad a preparar", args.get("cantidad", "")),
        ]
    if op.herramienta == "registrar_merma":
        motivos = dict(MovimientoInventario.MotivoMerma.choices)
        filas = [
            ("Acción", "Registro de merma"),
            ("Sucursal", sucursal.nombre),
            ("Producto", args.get("producto", "")),
            ("Variante", args.get("variante", "")),
            ("Cantidad a descontar", args.get("cantidad", "")),
            ("Motivo", motivos.get(args.get("motivo"), args.get("motivo", ""))),
        ]
        if args.get("observaciones"):
            filas.append(("Observaciones", args["observaciones"]))
        variante = VarianteProducto.objects.filter(
            activo=True, producto__activo=True, producto__empresa_id=sucursal.empresa_id,
            producto__nombre__iexact=args.get("producto", ""),
            nombre__iexact=args.get("variante", ""),
        ).exclude(sucursales_deshabilitadas__sucursal=sucursal).first()
        if variante:
            saldo_actual = existencias_actuales_por_variante(sucursal).get(variante.pk, {}).get("cantidad_teorica")
            if saldo_actual is not None:
                unidad = variante.get_unidad_medida_display()
                cantidad = Decimal(str(args["cantidad"]))
                filas.append(("Saldo actual", f"{saldo_actual} {unidad}"))
                filas.append(("Saldo estimado tras merma", f"{saldo_actual - cantidad} {unidad}"))
        return filas
    if op.herramienta == "registrar_gasto_caja_chica":
        filas = [
            ("Acción", "Gasto de caja chica"),
            ("Sucursal", sucursal.nombre),
            ("Categoría", args.get("categoria", "")),
            ("Concepto", args.get("descripcion", "")),
            ("Monto", f"${args.get('monto', '')}"),
        ]
        caja = CajaChica.objects.filter(sucursal=sucursal, activa=True).first()
        if caja:
            monto = Decimal(str(args.get("monto", "0")))
            filas.append(("Saldo actual caja chica", f"${caja.saldo_actual}"))
            filas.append(("Saldo estimado al confirmar", f"${caja.saldo_actual - monto}"))
        aviso = aviso_gasto_caja_chica_duplicado_hoy(
            sucursal, Decimal(str(args.get("monto", "0"))), args.get("descripcion", ""),
        )
        if aviso:
            filas.append(("Aviso de posible duplicado", aviso))
        return filas
    if op.herramienta == "registrar_cuenta_por_pagar":
        filas = [
            ("Acción", "Registro de cuenta por pagar (Pendiente, sin pago)"),
            ("Empresa / Sucursal", f"{sucursal.empresa.nombre} · {sucursal.nombre}"),
            ("Proveedor", args.get("proveedor", "")),
            ("Categoría", args.get("categoria", "")),
            ("Concepto", args.get("descripcion", "")),
            ("Monto total", f"${args.get('monto_total', '')}"),
            ("Fecha", args.get("fecha", "")),
            ("Vencimiento", args.get("fecha_vencimiento", "")),
        ]
        if args.get("observaciones"):
            filas.append(("Observaciones", args["observaciones"]))
        aviso = aviso_cuenta_duplicada_hoy(
            sucursal, args.get("proveedor", ""),
            Decimal(str(args.get("monto_total", "0"))),
            args.get("fecha_vencimiento", ""),
        )
        if aviso:
            filas.append(("Aviso de posible duplicado", aviso))
        return filas
    if op.herramienta == "registrar_servicio_recurrente":
        frecuencia = dict(ServicioRecurrente.Frecuencia.choices).get(args.get("intervalo_meses", 1), "Mensual")
        filas = [
            ("Acción", "Alta de servicio recurrente"),
            ("Empresa / Sucursal", f"{sucursal.empresa.nombre} · {sucursal.nombre}"),
            ("Servicio", args.get("nombre", "")),
            ("Categoría", args.get("categoria", "")),
            ("Monto estimado", f"${args.get('monto_estimado', '')}"),
            ("Frecuencia", frecuencia),
            ("Día de pago", str(args.get("dia_pago", ""))),
        ]
        if args.get("fecha_primer_vencimiento"):
            filas.append(("Primer vencimiento", args["fecha_primer_vencimiento"]))
        if args.get("proveedor"):
            filas.append(("Proveedor", args["proveedor"]))
        if args.get("observaciones"):
            filas.append(("Observaciones", args["observaciones"]))
        if ServicioRecurrente.objects.filter(
            sucursal=sucursal, activo=True, nombre__iexact=args.get("nombre", ""),
        ).exists():
            filas.append((
                "Aviso de posible duplicado",
                f"Ya existe un servicio activo llamado «{args.get('nombre', '')}» en {sucursal.nombre}.",
            ))
        return filas
    if op.herramienta == "registrar_corte_caja":
        hoy = timezone.localdate()
        resumen = resumen_pendiente_corte(sucursal=sucursal, fecha=hoy)
        contado = Decimal(str(args.get("efectivo_contado", "0")))
        esperado = resumen["efectivo_esperado"]
        diferencia = contado - esperado
        retiro = max(contado - resumen["fondo_cambio"], Decimal("0.00"))
        etiqueta_dif = "exacto" if diferencia == 0 else ("sobrante" if diferencia > 0 else "faltante")
        return [
            ("Acción", "Corte de caja manual"),
            ("Sucursal / Fecha", f"{sucursal.nombre} · {hoy.isoformat()}"),
            ("Ventas a cortar", str(resumen["numero_ventas"])),
            ("Efectivo en ventas", f"${resumen['efectivo']:.2f}"),
            ("Fondo de cambio", f"${resumen['fondo_cambio']:.2f}"),
            ("Efectivo esperado en caja", f"${esperado:.2f}"),
            ("Efectivo contado", f"${contado:.2f}"),
            ("Diferencia", f"${diferencia:.2f} ({etiqueta_dif})"),
            ("Efectivo a retirar", f"${retiro:.2f}"),
        ]
    return [(campo, valor) for campo, valor in args.items()]


def referencia_operacion(op, sucursal):
    if op.herramienta in ("recibir_existencias", "crear_producto_con_existencias"):
        return {"producto": op.argumentos["producto"], "variante": op.argumentos["variante"],
                "unidad": op.argumentos.get("unidad")}
    if op.herramienta == "consultar_existencias":
        variantes = list(variantes_por_nombre(sucursal, op.argumentos["producto"])
                         .filter(producto__controlar_inventario=True)[:2])
        if len(variantes) == 1:
            return {"producto": variantes[0].producto.nombre, "variante": variantes[0].nombre,
                    "unidad": variantes[0].unidad_medida}
    if op.herramienta == "listar_variantes":
        productos = list(VarianteProducto.objects.filter(
            activo=True, producto__activo=True, producto__empresa_id=sucursal.empresa_id,
            producto__nombre__iexact=op.argumentos["producto"],
        ).exclude(sucursales_deshabilitadas__sucursal=sucursal)
            .values_list("producto__nombre", flat=True).distinct()[:2])
        if len(productos) == 1:
            return {"producto": productos[0]}
    return None


@dataclass(frozen=True)
class Herramienta:
    descripcion: str
    esquema: type[BaseModel]
    ejecutar: Callable
    modulos: tuple[str, ...]
    permiso: str | None = None
    escritura: bool = False
    modulos_adicionales: tuple[str, ...] = ()
    preparar: Callable | None = None

    def autorizada(self, usuario, sucursal):
        return (tiene_permiso_operacion(usuario, self.permiso, sucursal, self.modulos)
                and all(tiene_permiso_operacion(usuario, sucursal=sucursal, modulos=(modulo,))
                        for modulo in self.modulos_adicionales))


HERRAMIENTAS = {
    "crear_producto_con_existencias": Herramienta(
        "Crea un producto terminado listo para venta, su primera variante y recibe cantidad inicial. "
        "Exige nombre, variante, unidad, cantidad y precio de venta explícitos; requiere confirmación.",
        AltaProducto, crear_producto_con_existencias, ("administracion",),
        escritura=True, modulos_adicionales=("inventario",),
        preparar=preparar_alta_producto,
    ),
    "recibir_existencias": Herramienta(
        "Suma cantidad a una variante existente mediante recepción de mercancía (Compra); "
        "nunca la uses para establecer, reemplazar ni autorizar un inventario inicial. "
        "Requiere confirmación. Exige nombre de producto, variante y cantidad; "
        "resuelve una coincidencia única antes de confirmar.",
        EntradaExistencias, recibir_existencias, ("ventas", "inventario", "supervisor"), escritura=True,
        preparar=preparar_entrada,
    ),
    "preparar_mercancia": Herramienta(
        "Registra la preparación de una variante con receta activa de preparación (descuenta insumos "
        "y suma producto preparado). Requiere confirmación. Exige producto, variante y cantidad.",
        PreparacionMercancia, ejecutar_preparacion_mercancia, ("ventas", "inventario", "supervisor"),
        escritura=True, preparar=preparar_mercancia_validar,
    ),
    "registrar_merma": Herramienta(
        "Registra una merma (salida por producto roto, caducidad, robo, preparación fallida, "
        "traslado a sucursal u otro) en la sucursal activa. Solo para Administración; requiere confirmación.",
        RegistroMerma, registrar_merma_agente, ("administracion",),
        escritura=True, preparar=preparar_merma,
    ),
    "registrar_gasto_caja_chica": Herramienta(
        "Registra un gasto pagado con caja chica de la sucursal activa (descuenta saldo de caja chica). "
        "Requiere confirmación. Exige categoría, concepto/descripción y monto explícitos.",
        GastoCajaChica, registrar_gasto_caja_chica_agente, ("ventas", "finanzas", "supervisor"),
        escritura=True, preparar=preparar_gasto_caja_chica,
    ),
    "listar_productos": Herramienta(
        "Solo para consultar el catálogo de productos activos de la sucursal activa (nunca la uses "
        "si el mensaje incluye montos en dinero, compras o listas de gastos).",
        ConsultaCatalogo, listar_productos, ("ventas", "inventario", "supervisor"),
    ),
    "consultar_existencias": Herramienta(
        "Consulta existencias por nombre de producto en la sucursal activa.",
        ConsultaExistencias, consultar_existencias, ("ventas", "inventario", "supervisor"),
    ),
    "listar_variantes": Herramienta(
        "Lista variantes activas de un producto en la sucursal activa, incluso sin control de inventario.",
        ConsultaExistencias, listar_variantes, ("ventas", "inventario", "supervisor"),
    ),
    "registrar_gasto": Herramienta(
        "Registra un solo gasto en la sucursal activa (sin descontar caja chica ni ejecutar pagos); "
        "requiere confirmación. Exige categoría, concepto/descripción y monto explícitos; "
        "fecha opcional en YYYY-MM-DD (por defecto hoy).",
        RegistroGasto, registrar_gasto, ("finanzas",), escritura=True,
        preparar=preparar_gasto,
    ),
    "registrar_gastos_lote": Herramienta(
        "Clasifica y registra varios gastos en una sola operación (1 a 25 elementos) en la sucursal activa; "
        "requiere confirmación donde el usuario puede corregir categorías. Úsala cuando el usuario pegue "
        "o mencione 2 o más conceptos con montos o precios en dinero (ej. '$2600' o '- 7000'), "
        "en una o varias líneas, aunque no escriba la palabra 'gasto'.",
        RegistroGastosLote, registrar_gastos_lote, ("finanzas",), escritura=True,
        preparar=preparar_gastos_lote,
    ),
    "listar_categorias_gasto": Herramienta(
        "Lista las categorías de gasto activas disponibles en la sucursal activa.",
        ConsultaCategoriasGasto, listar_categorias_gasto, ("finanzas",),
    ),
    "registrar_cuenta_por_pagar": Herramienta(
        "Registra una cuenta por pagar como Pendiente (sin ejecutar pago ni duplicar gasto) en la sucursal activa; "
        "requiere confirmación. Exige proveedor, categoría, descripción, monto_total y fecha_vencimiento (YYYY-MM-DD).",
        RegistroCuentaPorPagar, registrar_cuenta_por_pagar_agente, ("finanzas",),
        escritura=True, preparar=preparar_cuenta_por_pagar,
    ),
    "listar_cuentas_por_pagar": Herramienta(
        "Lista las cuentas por pagar más recientes de la sucursal activa (proveedor, concepto, total, saldo, vencimiento y estatus).",
        ConsultaCuentasPorPagar, listar_cuentas_por_pagar, ("finanzas",),
    ),
    "registrar_servicio_recurrente": Herramienta(
        "Registra un servicio recurrente (mensual, bimestral, trimestral, semestral o anual) en la sucursal activa; "
        "requiere confirmación. Exige nombre, categoría, monto_estimado y dia_pago (1–31); "
        "si no es mensual exige fecha_primer_vencimiento (YYYY-MM-DD).",
        RegistroServicioRecurrente, registrar_servicio_recurrente_agente, ("finanzas",),
        escritura=True, preparar=preparar_servicio_recurrente,
    ),
    "consultar_estado_cierre_caja": Herramienta(
        "Consulta el estado del cierre/corte de caja del día en la sucursal activa: "
        "ventas pendientes, efectivo esperado, tarjeta, fondo de cambio y cortes realizados.",
        ConsultaCierreCaja, consultar_estado_cierre_caja, ("ventas", "supervisor", "administracion"),
    ),
    "registrar_corte_caja": Herramienta(
        "Registra un corte de caja manual para las ventas pendientes del día en la sucursal activa; "
        "requiere confirmación. Exige efectivo_contado (>= 0).",
        RegistroCorteCaja, ejecutar_corte_caja, ("ventas", "supervisor", "administracion"),
        escritura=True, preparar=preparar_corte_caja,
    ),
    "consultar_pendientes_cierre_inventario": Herramienta(
        "Consulta qué variantes controladas faltan por contar en el cierre de inventario de hoy en la sucursal activa.",
        ConsultaCierreInventario, consultar_pendientes_cierre_inventario,
        ("ventas", "inventario", "supervisor", "administracion"),
    ),
    "registrar_cierre_inventario_lote": Herramienta(
        "Registra el conteo físico de cierre de inventario de hoy (1 a 50 variantes en una sola operación) "
        "en la sucursal activa; requiere confirmación con tabla de diferencias.",
        RegistroCierreInventarioLote, ejecutar_cierre_inventario_lote,
        ("ventas", "inventario", "supervisor", "administracion"),
        escritura=True, preparar=preparar_cierre_inventario_lote,
    ),
}
