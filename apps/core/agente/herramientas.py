from dataclasses import dataclass
from typing import Callable

from pydantic import BaseModel, ConfigDict, Field

from apps.core.permissions import tiene_permiso_operacion
from apps.inventario.models import VarianteProducto
from apps.inventario.services import existencias_actuales_por_variante


class ConsultaExistencias(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    producto: str = Field(min_length=1, max_length=100)


def consultar_existencias(usuario, sucursal, datos):
    variantes = list(
        VarianteProducto.objects.select_related("producto").filter(
            activo=True, producto__activo=True, producto__empresa_id=sucursal.empresa_id,
            producto__controlar_inventario=True, producto__nombre__icontains=datos.producto,
        ).exclude(sucursales_deshabilitadas__sucursal=sucursal).order_by("pk")[:11]
    )
    if not variantes:
        return "No encontré productos con ese nombre en esta sucursal."
    if len(variantes) > 10:
        return "Hay más de diez coincidencias. Escribe un nombre más específico."
    filas = existencias_actuales_por_variante(sucursal)
    lineas = []
    for variante in variantes:
        cantidad = filas.get(variante.pk, {}).get("cantidad_teorica")
        valor = "sin datos" if cantidad is None else f"{cantidad} {variante.get_unidad_medida_display()}"
        lineas.append(f"{variante} — {valor}")
    return "Existencias teóricas\n" + "\n".join(lineas)


@dataclass(frozen=True)
class Herramienta:
    descripcion: str
    esquema: type[BaseModel]
    ejecutar: Callable
    modulos: tuple[str, ...]
    permiso: str | None = None
    escritura: bool = False

    def autorizada(self, usuario, sucursal):
        return tiene_permiso_operacion(usuario, self.permiso, sucursal, self.modulos)


HERRAMIENTAS = {
    "consultar_existencias": Herramienta(
        "Consulta existencias por nombre de producto en la sucursal activa.",
        ConsultaExistencias, consultar_existencias, ("inventario",),
    ),
}
