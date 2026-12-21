
from apps.sucursales.acceso import sucursales_del_usuario


def tiene_permiso_operacion(user, permiso=None, sucursal=None, modulos=()):
    """
    Valida permisos de operaciones del ERP.
    """

    if not user.is_authenticated or not user.is_active:
        return False

    if sucursal is None or not sucursal.activa:
        return False

    if permiso is None and not modulos:
        return False

    # Primero validar acceso a sucursal.
    # Esta función debe usar las mismas reglas
    # que SucursalPermissionMixin.
    if not sucursales_del_usuario(user).filter(pk=sucursal.pk).exists():
        return False

    if modulos and not user.is_superuser:
        perfil = getattr(user, "perfil", None)
        if perfil is None or not any(getattr(perfil, modulo, False) for modulo in modulos):
            return False

    return permiso is None or user.has_perm(permiso)
