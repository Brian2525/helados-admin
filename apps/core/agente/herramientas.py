from dataclasses import dataclass
from decimal import Decimal
from typing import Callable, Literal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from django.utils import timezone
from pydantic import BaseModel, ConfigDict, Field

from apps.core.permissions import tiene_permiso_operacion
from apps.inventario.models import InventarioInicialAutorizado, Producto, VarianteProducto
from apps.inventario.services import existencias_actuales_por_variante, registrar_entrada_inventario
from apps.sucursales.models import Empresa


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
        "Lista los productos activos disponibles en la sucursal activa, sin pedir nombre. "
        "Usa pagina=1 por defecto y permite consultar páginas siguientes.",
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
}
