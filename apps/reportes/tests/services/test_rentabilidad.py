from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.gastos.models import CategoriaGasto, Gasto
from apps.nomina.models import Empleado, Nomina, PagoNomina
from apps.reportes.services.rentabilidad import calcular_rentabilidad_operativa
from apps.sucursales.models import Sucursal


class RentabilidadOperativaTests(TestCase):
    def setUp(self):
        usuario = get_user_model().objects.create_user(username="rentabilidad")
        self.sucursal = Sucursal.objects.create(nombre="Centro", propietario=usuario)
        self.otra = Sucursal.objects.create(nombre="Norte", propietario=usuario)
        self.categoria = CategoriaGasto.objects.create(nombre="Renta")
        self.inicio, self.fin = date(2026, 8, 1), date(2026, 8, 31)

    def calcular(self, *, ventas="1000.00", costo="200.00", parcial=False):
        return calcular_rentabilidad_operativa(
            sucursales_qs=Sucursal.objects.filter(pk=self.sucursal.pk),
            inicio=self.inicio, fin=self.fin,
            ventas={"actual": {"total": ventas, "parcial": False}},
            inventario={"costo_consumo_estimado": costo, "parcial": parcial},
            nomina={"pendientes_al_cierre": {"cantidad_nominas_vencidas_sin_pago": 0}},
        )

    def test_ganancia_cuenta_caja_chica_una_vez_y_excluye_anulados_y_otra_sucursal(self):
        Gasto.objects.create(sucursal=self.sucursal, categoria=self.categoria, fecha=self.inicio,
                             monto=Decimal("100.00"), origen_fondos=Gasto.OrigenFondos.CAJA_CHICA)
        Gasto.objects.create(sucursal=self.sucursal, categoria=self.categoria, fecha=self.inicio,
                             monto=Decimal("300.00"), estado=Gasto.Estado.ANULADO)
        Gasto.objects.create(sucursal=self.otra, categoria=self.categoria, fecha=self.inicio,
                             monto=Decimal("500.00"))
        self.assertEqual(self.calcular()["resultado_operativo_estimado"], "700.00")

    def test_perdida_y_nomina_pagada_sin_gasto(self):
        empleado = Empleado.objects.create(nombre="Ana", sucursal=self.sucursal, puesto="Caja",
                                            fecha_ingreso=self.inicio, tipo_nomina="SEMANA",
                                            salario_periodo=Decimal("1000.00"))
        nomina = Nomina.objects.create(empleado=empleado, fecha_inicio=self.inicio,
                                       fecha_fin=self.inicio, fecha_vencimiento=self.inicio,
                                       monto=Decimal("1000.00"))
        pago = PagoNomina.objects.create(nomina=nomina, fecha_pago=self.inicio, monto=Decimal("1000.00"))
        self.assertEqual(self.calcular()["resultado_operativo_estimado"], "-200.00")
        Gasto.objects.create(sucursal=self.sucursal, categoria=self.categoria, fecha=self.inicio,
                             monto=Decimal("1000.00"), pago_nomina=pago)
        self.assertEqual(self.calcular()["resultado_operativo_estimado"], "-200.00")

    def test_costo_faltante_marca_resultado_parcial(self):
        dato = self.calcular(parcial=True)
        self.assertTrue(dato["parcial"])
        self.assertIn("costos_sin_capturar", dato["evidencias"])
