"""Guías disponibles para cada permiso del perfil."""

from django.conf import settings
from .models import GuiaCapacitacion


GUIAS_POR_PERFIL = {
    "ventas": (
        ("software", "Software: registrar ventas, cobrar y hacer el cierre", "manual_ventas.pdf"),
        ("lavado", "Lavado de máquinas", None),
        ("operacion", "Operación del lugar", None),
    ),
    "administracion": (),
    "dashboard": (),
    "supervisor": (),
    "gastos": (),
    "compras": (),
    "finanzas": (),
    "inventario": (),
    "nomina": (),
}


def perfiles_capacitacion(usuario):
    perfil = getattr(usuario, "perfil", None)
    if usuario.is_superuser:
        return tuple(GUIAS_POR_PERFIL)
    return tuple(
        nombre for nombre in GUIAS_POR_PERFIL
        if getattr(perfil, nombre, False)
    )


def guias_disponibles(usuario):
    guias = {}
    archivos_admin = {
        guia.tema: guia.archivo
        for guia in GuiaCapacitacion.objects.all()
    }
    for perfil in perfiles_capacitacion(usuario):
        for slug, titulo, archivo in GUIAS_POR_PERFIL[perfil]:
            archivo_admin = archivos_admin.get(slug)
            if archivo_admin and archivo_admin.storage.exists(archivo_admin.name):
                guias[slug] = {"slug": slug, "titulo": titulo, "archivo": archivo_admin}
            elif archivo:
                ruta = settings.BASE_DIR / "docs" / "capacitacion" / archivo
                if ruta.is_file():
                    guias[slug] = {"slug": slug, "titulo": titulo, "ruta": ruta}
    return guias
