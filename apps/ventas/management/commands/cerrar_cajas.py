from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone
from django.db import transaction

from apps.sucursales.models import Sucursal
from apps.sucursales.acceso import sucursales_operativas
from apps.ventas.models import CorteCaja
from django.contrib.auth import get_user_model



# Ajusta el import a la ubicación real de tu servicio
from apps.ventas.services_cortes import generar_corte_caja, fecha_transicion_cortes


class Command(BaseCommand):

    help = "Genera cierres de caja faltantes del día anterior"

    def handle(self, *args, **options):

        fecha = timezone.localdate() - timedelta(days=1)
        if fecha < fecha_transicion_cortes():
            self.stdout.write("Fecha anterior a la transición; no se generan cortes.")
            return

        User = get_user_model()

        usuario_sistema = User.objects.get(
            username="sistema_cierres"
        )

        sucursales = sucursales_operativas(Sucursal.objects.all())

        creados = 0
        existentes = 0

        for sucursal in sucursales:

            try:
                corte = generar_corte_caja(
                    sucursal=sucursal,
                    usuario=usuario_sistema,
                    fecha=fecha,
                    fecha_transicion=fecha_transicion_cortes(),
                    tipo=CorteCaja.Tipo.AUTOMATICO,
                )

                if corte:

                    creados += 1

                    self.stdout.write(
                        self.style.SUCCESS(
                            f"Corte automático creado: {sucursal.nombre} - {fecha}"
                        )
                    )

                else:

                    existentes += 1

                    self.stdout.write(
                        f"Sin ventas pendientes: {sucursal.nombre} - {fecha}"
                    )

            except Exception as error:

                self.stderr.write(
                    self.style.ERROR(
                        f"Error en {sucursal.nombre}: {error}"
                    )
                )

        self.stdout.write(
            f"Cierres creados: {creados} | "
            f"Existentes: {existentes}"
        )
