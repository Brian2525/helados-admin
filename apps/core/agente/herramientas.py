from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Callable, Literal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from django.utils import timezone
from pydantic import BaseModel, ConfigDict, Field

from apps.core.permissions import tiene_permiso_operacion
from apps.gastos.categorias import categorias_para_sucursales
from apps.gastos.models import CategoriaGasto, Gasto
from apps.inventario.models import InventarioInicialAutorizado, Producto, VarianteProducto
from apps.inventario.services import existencias_actuales_por_variante, registrar_entrada_inventario
from apps.sucursales.models import Empresa, Sucursal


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
        if not terminos:
            raise DjangoValidationError("Especifica un producto y variante únicos y activos de esta sucursal.")
        coincidencia = Q()
        for termino in terminos:
            coincidencia &= filtro_nombre(termino, ("producto__nombre", "nombre"))
        variantes = list(catalogo.filter(coincidencia).distinct()[:3])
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
        observaciones="Recepción confirmada desde el agente.",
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
        observaciones="Recepción inicial confirmada desde el agente.",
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
        EntradaExistencias, recibir_existencias, ("inventario",), escritura=True,
        preparar=preparar_entrada,
    ),
    "listar_productos": Herramienta(
        "Solo para consultar el catálogo de productos activos de la sucursal activa (nunca la uses "
        "si el mensaje incluye montos en dinero, compras o listas de gastos).",
        ConsultaCatalogo, listar_productos, ("inventario",),
    ),
    "consultar_existencias": Herramienta(
        "Consulta existencias por nombre de producto en la sucursal activa.",
        ConsultaExistencias, consultar_existencias, ("inventario",),
    ),
    "listar_variantes": Herramienta(
        "Lista variantes activas de un producto en la sucursal activa, incluso sin control de inventario.",
        ConsultaExistencias, listar_variantes, ("inventario",),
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
}
