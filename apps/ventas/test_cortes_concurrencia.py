from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import OperationalError, close_old_connections
from django.test import TransactionTestCase
from django.utils import timezone

from apps.sucursales.models import Empresa, Sucursal
from apps.ventas.models import CorteCaja, Venta, VentaDiaria
from apps.ventas.services_cortes import generar_corte_caja


class CortesConcurrentesSQLiteTests(TransactionTestCase):
    def test_dos_solicitudes_no_asignan_venta_dos_veces(self):
        usuario = get_user_model().objects.create_user(username="cajero_concurrente")
        empresa = Empresa.objects.create(nombre="Empresa concurrente", propietario=usuario)
        sucursal = Sucursal.objects.create(nombre="Sucursal concurrente", empresa=empresa)
        venta = Venta.objects.create(
            sucursal=sucursal, usuario=usuario, fecha_hora=timezone.now(),
            metodo_pago=Venta.MetodoPago.EFECTIVO,
            total=Decimal("100.00"), efectivo=Decimal("100.00"),
        )
        fecha = timezone.localdate()
        barrera = Barrier(2)

        def ejecutar():
            close_old_connections()
            barrera.wait()
            try:
                corte = generar_corte_caja(
                    sucursal=sucursal, usuario=usuario, fecha=fecha,
                    fecha_transicion=fecha, efectivo_contado=Decimal("300.00"),
                )
                return corte.pk if corte else None
            except OperationalError:
                # SQLite puede rechazar una escritura concurrente con database is locked.
                return "locked"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(pool.map(lambda _: ejecutar(), range(2)))
        self.assertLessEqual(CorteCaja.objects.count(), 1)
        if not CorteCaja.objects.exists():
            generar_corte_caja(
                sucursal=sucursal, usuario=usuario, fecha=fecha,
                fecha_transicion=fecha, efectivo_contado=Decimal("300.00"),
            )
        venta.refresh_from_db()
        self.assertIsNotNone(venta.corte_caja_id)
        self.assertEqual(CorteCaja.objects.count(), 1, resultados)
        self.assertEqual(VentaDiaria.objects.get(sucursal=sucursal, fecha=fecha).total, Decimal("100.00"))
