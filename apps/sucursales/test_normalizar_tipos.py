from importlib import import_module

from django.apps import apps
from django.db import connection
from django.test import TestCase

from .models import Sucursal


class NormalizarTiposTests(TestCase):
    def test_normaliza_ambos_tipos_y_conserva_valores_actuales(self):
        tipos = ["operativa", "administrativa", "OPERATIVA", "ADMINISTRATIVA"]
        filas = [Sucursal.objects.create(nombre=str(i), tipo=t) for i, t in enumerate(tipos)]
        migracion = import_module("apps.sucursales.migrations.0006_normalizar_tipos")
        migracion.normalizar_tipos(apps, connection.schema_editor())
        for fila, tipo in zip(filas, tipos):
            fila.refresh_from_db()
            self.assertEqual(fila.tipo, tipo.upper())
