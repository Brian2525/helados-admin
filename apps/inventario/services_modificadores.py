from django.core.exceptions import ValidationError
from django.db.models import Q

from .models import VarianteModificador
from collections import defaultdict


def obtener_modificadores_disponibles(variante_id):

    return (
        VarianteModificador.objects.filter(
            variante_id=variante_id,
            variante__activo=True,
            variante__producto__activo=True,
            activo=True,
            modificador__activo=True,
            modificador__grupo__activo=True,
        )
        .filter(
            Q(modificador__insumo__isnull=True)
            | Q(
                modificador__insumo__activo=True,
                modificador__insumo__producto__activo=True,
            )
        )
        .select_related(
            "modificador",
            "modificador__grupo",
            "modificador__insumo",
            "modificador__insumo__producto",
        )
        .order_by(
            "modificador__grupo__nombre",
            "modificador__nombre",
        )
    )




def validar_modificadores(variante_id, modificadores_ids):

    if not isinstance(modificadores_ids, (list, tuple)):
        raise ValidationError(
            "El formato de los modificadores no es válido."
        )

    if any(
        type(modificador_id) is not int or modificador_id <= 0
        for modificador_id in modificadores_ids
    ):
        raise ValidationError(
            "Los IDs de modificadores no son válidos."
        )

    ids = list(modificadores_ids)

    if len(ids) != len(set(ids)):
        raise ValidationError(
            "No puedes seleccionar el mismo modificador dos veces."
        )

    disponibles = list(
        obtener_modificadores_disponibles(variante_id)
    )

    disponibles_por_id = {
        config.modificador_id: config
        for config in disponibles
    }

    # ==========================================
    # VALIDAR MODIFICADORES DISPONIBLES
    # ==========================================

    if any(
        modificador_id not in disponibles_por_id
        for modificador_id in ids
    ):
        raise ValidationError(
            "Uno o más modificadores no están disponibles "
            "para este producto."
        )

    configuraciones = [
        disponibles_por_id[modificador_id]
        for modificador_id in ids
    ]

    # ==========================================
    # IDENTIFICAR GRUPOS DISPONIBLES
    # ==========================================

    grupos = {}

    for config in disponibles:

        grupo = config.modificador.grupo

        grupos[grupo.id] = grupo

    # ==========================================
    # CONTAR SELECCIONES POR GRUPO
    # ==========================================

    selecciones_por_grupo = defaultdict(int)

    for config in configuraciones:

        grupo_id = config.modificador.grupo_id

        selecciones_por_grupo[grupo_id] += 1

        # Validar también la configuración del insumo.
        config.full_clean()

    # ==========================================
    # VALIDAR MÍNIMOS Y MÁXIMOS
    # ==========================================

    for grupo_id, grupo in grupos.items():

        cantidad = selecciones_por_grupo[grupo_id]

        if cantidad < grupo.minimo_selecciones:

            raise ValidationError(
                f"Debes seleccionar al menos "
                f"{grupo.minimo_selecciones} "
                f"opción(es) de {grupo.nombre}."
            )

        if cantidad > grupo.maximo_selecciones:

            raise ValidationError(
                f"Puedes seleccionar como máximo "
                f"{grupo.maximo_selecciones} "
                f"opción(es) de {grupo.nombre}."
            )

    return configuraciones