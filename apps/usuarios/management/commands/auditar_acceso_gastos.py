from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from apps.sucursales.acceso import sucursales_del_usuario


class Command(BaseCommand):
    help = "Lista usuarios con sucursales autorizadas cuyo acceso a gastos podría cambiar. Solo lectura."

    def handle(self, *args, **options):
        usuarios = get_user_model().objects.filter(is_active=True, is_superuser=False).select_related("perfil")
        total = 0
        for usuario in usuarios.iterator():
            perfil = getattr(usuario, "perfil", None)
            if perfil is None:
                motivo = "sin perfil: módulos protegidos"
            elif not perfil.finanzas:
                motivo = "sin finanzas: alta y edición de gastos generales"
            else:
                continue
            if sucursales_del_usuario(usuario).exists():
                self.stdout.write(f"{usuario.pk}\t{usuario.get_username()}\t{motivo}")
                total += 1
        self.stdout.write(f"Total de posibles afectados: {total}")
