"""Diagnóstico agregado y de solo lectura previo a asignar el catálogo a una empresa."""

from collections import defaultdict
from decimal import Decimal

from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import connection


MODELOS = {
    "empresa": ("sucursales", "Empresa"),
    "sucursal": ("sucursales", "Sucursal"),
    "categoria": ("inventario", "CategoriaProducto"),
    "producto": ("inventario", "Producto"),
    "variante": ("inventario", "VarianteProducto"),
    "venta": ("ventas", "Venta"),
    "detalle_venta": ("ventas", "VentaDetalle"),
    "movimiento": ("inventario", "MovimientoInventario"),
    "inventario": ("inventario", "InventarioDiario"),
    "inventario_inicial": ("inventario", "InventarioInicialAutorizado"),
    "inventario_inicial_detalle": ("inventario", "InventarioInicialDetalle"),
    "receta": ("inventario", "Receta"),
    "receta_detalle": ("inventario", "RecetaDetalle"),
    "modificador": ("inventario", "Modificador"),
    "variante_modificador": ("inventario", "VarianteModificador"),
    "detalle_modificador_venta": ("ventas", "VentaDetalleModificador"),
    "costo_historico": ("inventario", "CostoReferenciaHistorico"),
    "promocion": ("promociones", "Promocion"),
    "promocion_detalle": ("promociones", "PromocionDetalle"),
    "venta_promocion": ("ventas", "VentaPromocion"),
    "compra_config": ("compras", "ConfiguracionCompraInsumo"),
    "cuenta_pagar": ("compras", "CuentaPorPagar"),
    "proveedor": ("compras", "Proveedor"),
}


class Command(BaseCommand):
    help = "Informa conteos y conflictos multiempresa sin modificar datos."

    def handle(self, *args, **options):
        self.tablas = {
            clave: apps.get_model(*modelo)._meta.db_table
            for clave, modelo in MODELOS.items()
        }
        self.columnas = {}
        with connection.cursor() as cursor:
            existentes = set(connection.introspection.table_names(cursor))
            for clave, tabla in self.tablas.items():
                if tabla in existentes:
                    self.columnas[clave] = {
                        col.name for col in connection.introspection.get_table_description(cursor, tabla)
                    }
        self.stdout.write("DIAGNÓSTICO MULTIEMPRESA — solo lectura; alias sin nombres ni IDs reales")
        self.resumen_catalogo()
        self.resumen_sucursales()
        self.controles_por_sucursal()
        self.referencias()
        self.stdout.write("FIN DEL DIAGNÓSTICO")

    def tabla(self, clave):
        return connection.ops.quote_name(self.tablas[clave])

    def existe(self, clave, *columnas):
        return clave in self.columnas and all(c in self.columnas[clave] for c in columnas)

    def filas(self, sql, parametros=()):
        with connection.cursor() as cursor:
            cursor.execute(sql, parametros)
            return cursor.fetchall()

    def escalar(self, sql, parametros=()):
        return self.filas(sql, parametros)[0][0]

    def informar(self, etiqueta, valor):
        self.stdout.write(f"{etiqueta}: {valor}")

    def verificar(self, etiqueta, requisitos, sql):
        if all(self.existe(clave, *columnas) for clave, columnas in requisitos):
            self.informar(etiqueta, self.escalar(sql))
        else:
            self.informar(etiqueta, "NO VERIFICABLE con el esquema actual")

    def resumen_catalogo(self):
        self.stdout.write("\nCATÁLOGO Y EMPRESAS")
        for clave, etiqueta in (
            ("empresa", "Empresas"), ("sucursal", "Sucursales"),
            ("categoria", "Categorías"), ("producto", "Productos"),
            ("variante", "Variantes"),
        ):
            self.verificar(etiqueta, [(clave, ())], f"SELECT COUNT(*) FROM {self.tabla(clave)}")
        if self.existe("empresa", "activa"):
            self.informar("Empresas activas", self.escalar(
                f"SELECT COUNT(*) FROM {self.tabla('empresa')} WHERE activa = %s", (True,)
            ))
        else:
            self.informar("Empresas activas", "NO APLICA: Empresa no tiene campo activa")
        for clave, etiqueta in (("producto", "Productos"), ("categoria", "Categorías")):
            if self.existe(clave, "empresa_id"):
                self.informar(f"{etiqueta} sin empresa", self.escalar(
                    f"SELECT COUNT(*) FROM {self.tabla(clave)} WHERE empresa_id IS NULL"
                ))
            else:
                self.informar(f"{etiqueta} sin empresa", "NO VERIFICABLE: columna aún no migrada")
        self.verificar(
            "Variantes sin producto válido", [("variante", ("producto_id",)), ("producto", ("id",))],
            f"SELECT COUNT(*) FROM {self.tabla('variante')} v "
            f"LEFT JOIN {self.tabla('producto')} p ON p.id = v.producto_id WHERE p.id IS NULL",
        )
        self.verificar(
            "Productos con categoría inexistente", [("producto", ("categoria_id",)), ("categoria", ("id",))],
            f"SELECT COUNT(*) FROM {self.tabla('producto')} p "
            f"LEFT JOIN {self.tabla('categoria')} c ON c.id = p.categoria_id "
            "WHERE p.categoria_id IS NOT NULL AND c.id IS NULL",
        )
        self.verificar(
            "Categorías sin productos", [("producto", ("categoria_id",)), ("categoria", ("id",))],
            f"SELECT COUNT(*) FROM {self.tabla('categoria')} c "
            f"LEFT JOIN {self.tabla('producto')} p ON p.categoria_id = c.id "
            "WHERE p.id IS NULL",
        )
        self.verificar(
            "Nombres de categoría repetidos (sin distinguir mayúsculas/espacios)",
            [("categoria", ("nombre",))],
            f"SELECT COUNT(*) FROM (SELECT LOWER(TRIM(nombre)) FROM {self.tabla('categoria')} "
            "GROUP BY LOWER(TRIM(nombre)) HAVING COUNT(*) > 1) duplicados",
        )
        if self.existe("categoria", "empresa_id", "nombre"):
            self.informar("Conflictos de categoría dentro de una empresa", self.escalar(
                f"SELECT COUNT(*) FROM (SELECT empresa_id, LOWER(TRIM(nombre)) "
                f"FROM {self.tabla('categoria')} WHERE empresa_id IS NOT NULL "
                "GROUP BY empresa_id, LOWER(TRIM(nombre)) HAVING COUNT(*) > 1) duplicados"
            ))
        else:
            self.informar("Conflictos de categoría dentro de una empresa", "NO VERIFICABLE: falta asignación")
        self.informar("SKU", "NO APLICA: Producto/VarianteProducto no tienen campo SKU ni unicidad de nombre")
        if self.existe("producto", "empresa_id", "categoria_id") and self.existe("categoria", "empresa_id"):
            self.informar("Productos con categoría de otra empresa o sin dueño", self.escalar(
                f"SELECT COUNT(*) FROM {self.tabla('producto')} p "
                f"JOIN {self.tabla('categoria')} c ON c.id = p.categoria_id "
                "WHERE p.empresa_id IS NULL OR c.empresa_id IS NULL OR p.empresa_id <> c.empresa_id"
            ))

    def resumen_sucursales(self):
        self.stdout.write("\nSUCURSALES (alias estables solo dentro de este informe)")
        if not self.existe("sucursal", "id", "empresa_id", "activa"):
            self.informar("Sucursales", "NO VERIFICABLE")
            self.sucursales = {}
            return
        filas = self.filas(f"SELECT id, empresa_id, activa FROM {self.tabla('sucursal')} ORDER BY id")
        empresas = self.filas(f"SELECT id FROM {self.tabla('empresa')} ORDER BY id")
        self.empresas = {pk: f"E{indice}" for indice, (pk,) in enumerate(empresas, 1)}
        self.sucursales = {pk: f"S{indice}" for indice, (pk, _, _) in enumerate(filas, 1)}
        conteos = defaultdict(lambda: [0, 0])
        for pk, empresa_id, activa in filas:
            alias = self.empresas.get(empresa_id, "SIN EMPRESA" if empresa_id is None else "EMPRESA INEXISTENTE")
            conteos[alias][0] += 1
            conteos[alias][1] += bool(activa)
            self.stdout.write(f"{self.sucursales[pk]}: {alias}; activa={bool(activa)}")
        for alias in list(self.empresas.values()) + ["SIN EMPRESA", "EMPRESA INEXISTENTE"]:
            total, activas = conteos[alias]
            if total or alias in self.empresas.values():
                self.informar(f"{alias} sucursales / activas", f"{total} / {activas}")
        for clave, etiqueta in (("producto", "productos"), ("categoria", "categorías")):
            if not self.existe(clave, "empresa_id"):
                continue
            por_empresa = dict(self.filas(
                f"SELECT empresa_id, COUNT(*) FROM {self.tabla(clave)} GROUP BY empresa_id"
            ))
            for pk, alias in self.empresas.items():
                self.informar(f"{alias} {etiqueta}", por_empresa.get(pk, 0))

    def controles_por_sucursal(self):
        self.stdout.write("\nCONTROLES POR SUCURSAL (comparar exactamente antes/después)")
        if not self.sucursales:
            return
        consultas = (
            ("ventas", "venta", "sucursal_id", "COUNT(*), COALESCE(SUM(x.subtotal), 0), COALESCE(SUM(x.descuento), 0), COALESCE(SUM(x.total), 0)"),
            ("detalles_venta", "detalle_venta", "venta_id", "COUNT(*), COALESCE(SUM(x.subtotal), 0)"),
            ("movimientos", "movimiento", "sucursal_id", "COUNT(*), COALESCE(SUM(x.cantidad), 0)"),
            ("inventarios_diarios", "inventario", "sucursal_id", "COUNT(*), COALESCE(SUM(x.cantidad), 0)"),
            ("cuentas_pagar", "cuenta_pagar", "sucursal_id", "COUNT(*), COALESCE(SUM(x.monto_total), 0)"),
        )
        resultados = {}
        for nombre, clave, columna, agregados in consultas:
            requisitos = [(clave, (columna,))]
            if nombre == "detalles_venta":
                requisitos += [("venta", ("id", "sucursal_id"))]
                desde = (f"{self.tabla(clave)} x JOIN {self.tabla('venta')} v ON v.id = x.venta_id")
                grupo = "v.sucursal_id"
            else:
                desde = f"{self.tabla(clave)} x"
                grupo = f"x.{columna}"
            if not all(self.existe(k, *cols) for k, cols in requisitos):
                self.informar(nombre, "NO VERIFICABLE")
                continue
            cols = ("subtotal", "descuento", "total") if nombre == "ventas" else (
                ("subtotal",) if nombre == "detalles_venta" else
                ("cantidad",) if nombre in ("movimientos", "inventarios_diarios") else ("monto_total",)
            )
            if not self.existe(clave, *cols):
                self.informar(nombre, "NO VERIFICABLE")
                continue
            sql = f"SELECT {grupo}, {agregados} FROM {desde} GROUP BY {grupo}"
            resultados[nombre] = {fila[0]: fila[1:] for fila in self.filas(sql)}
        for pk, alias in self.sucursales.items():
            partes = []
            for nombre in resultados:
                valores = resultados[nombre].get(pk)
                partes.append(f"{nombre}={','.join(str(v if v is not None else Decimal('0')) for v in valores) if valores else '0'}")
            self.stdout.write(f"{alias}: {'; '.join(partes)}")

    def referencias(self):
        self.stdout.write("\nREFERENCIAS HISTÓRICAS Y CRUCES")
        p, v, s = self.tabla("producto"), self.tabla("variante"), self.tabla("sucursal")
        venta, detalle = self.tabla("venta"), self.tabla("detalle_venta")
        relaciones = (
            ("Detalle de venta → variante", "detalle_venta", "variante_id", "variante"),
            ("Detalle de venta → venta", "detalle_venta", "venta_id", "venta"),
            ("Movimiento → variante", "movimiento", "variante_id", "variante"),
            ("Movimiento → sucursal", "movimiento", "sucursal_id", "sucursal"),
            ("Inventario diario → variante", "inventario", "variante_id", "variante"),
            ("Receta → variante vendida", "receta", "variante_vendida_id", "variante"),
            ("Receta detalle → insumo", "receta_detalle", "insumo_id", "variante"),
            ("Modificador → insumo", "modificador", "insumo_id", "variante"),
            ("Configuración compra → variante", "compra_config", "variante_id", "variante"),
            ("Promoción detalle → producto", "promocion_detalle", "producto_id", "producto"),
            ("Precio histórico → variante", "costo_historico", "variante_id", "variante"),
            ("Modificador de venta → insumo", "detalle_modificador_venta", "insumo_id", "variante"),
        )
        for etiqueta, origen, campo, destino in relaciones:
            self.verificar(
                f"Huérfanos {etiqueta}", [(origen, (campo,)), (destino, ("id",))],
                f"SELECT COUNT(*) FROM {self.tabla(origen)} a "
                f"LEFT JOIN {self.tabla(destino)} b ON b.id = a.{campo} "
                f"WHERE a.{campo} IS NOT NULL AND b.id IS NULL",
            )

        # El uso histórico demuestra uso, no por sí solo propiedad. No se imprimen IDs.
        if all(self.existe(k, *cols) for k, cols in (
            ("producto", ("id",)), ("variante", ("id", "producto_id")),
            ("detalle_venta", ("venta_id", "variante_id")),
            ("venta", ("id", "sucursal_id")), ("sucursal", ("id", "empresa_id")),
        )):
            uso = (f"FROM {p} p LEFT JOIN {v} v ON v.producto_id = p.id "
                   f"LEFT JOIN {detalle} d ON d.variante_id = v.id "
                   f"LEFT JOIN {venta} ve ON ve.id = d.venta_id "
                   f"LEFT JOIN {s} su ON su.id = ve.sucursal_id")
            self.informar("Productos usados en ventas de más de una empresa", self.escalar(
                f"SELECT COUNT(*) FROM (SELECT p.id {uso} GROUP BY p.id "
                "HAVING COUNT(DISTINCT su.empresa_id) > 1) conflictos"
            ))
            self.informar("Productos sin ventas históricas", self.escalar(
                f"SELECT COUNT(*) FROM (SELECT p.id {uso} GROUP BY p.id "
                "HAVING COUNT(d.id) = 0) sin_uso"
            ))
            self.informar("Detalles de venta en sucursal sin empresa", self.escalar(
                f"SELECT COUNT(*) FROM {detalle} d JOIN {venta} ve ON ve.id = d.venta_id "
                f"JOIN {s} su ON su.id = ve.sucursal_id WHERE su.empresa_id IS NULL"
            ))
            self.informar("Variantes usadas en ventas de más de una empresa", self.escalar(
                f"SELECT COUNT(*) FROM (SELECT d.variante_id FROM {detalle} d "
                f"JOIN {venta} ve ON ve.id = d.venta_id JOIN {s} su ON su.id = ve.sucursal_id "
                "GROUP BY d.variante_id HAVING COUNT(DISTINCT su.empresa_id) > 1) conflictos"
            ))
            if self.existe("producto", "categoria_id"):
                self.informar("Categorías con ventas en más de una empresa", self.escalar(
                    f"SELECT COUNT(*) FROM (SELECT p.categoria_id {uso} "
                    "WHERE p.categoria_id IS NOT NULL GROUP BY p.categoria_id "
                    "HAVING COUNT(DISTINCT su.empresa_id) > 1) conflictos"
                ))
            if self.existe("producto", "empresa_id"):
                self.informar("Detalles de venta con producto de otra empresa o sin dueño", self.escalar(
                    f"SELECT COUNT(*) FROM {detalle} d JOIN {venta} ve ON ve.id = d.venta_id "
                    f"JOIN {s} su ON su.id = ve.sucursal_id JOIN {v} va ON va.id = d.variante_id "
                    f"JOIN {p} pr ON pr.id = va.producto_id "
                    "WHERE su.empresa_id IS NULL OR pr.empresa_id IS NULL OR su.empresa_id <> pr.empresa_id"
                ))
            else:
                self.informar("Cruce venta/producto", "NO VERIFICABLE: columna producto.empresa_id aún no migrada")

        if all(self.existe(k, *cols) for k, cols in (
            ("movimiento", ("sucursal_id", "variante_id")),
            ("variante", ("id", "producto_id")), ("sucursal", ("id", "empresa_id")),
        )):
            self.informar("Productos usados en inventario de más de una empresa", self.escalar(
                f"SELECT COUNT(*) FROM (SELECT va.producto_id FROM {self.tabla('movimiento')} m "
                f"JOIN {v} va ON va.id = m.variante_id JOIN {s} su ON su.id = m.sucursal_id "
                "GROUP BY va.producto_id HAVING COUNT(DISTINCT su.empresa_id) > 1) conflictos"
            ))
            self.informar("Movimientos en sucursal sin empresa", self.escalar(
                f"SELECT COUNT(*) FROM {self.tabla('movimiento')} m "
                f"JOIN {s} su ON su.id = m.sucursal_id WHERE su.empresa_id IS NULL"
            ))

        cruzados = (
            ("Movimiento/producto", "movimiento", "m.sucursal_id", "m.variante_id", ""),
            ("Inventario diario/producto", "inventario", "m.sucursal_id", "m.variante_id", ""),
            ("Inventario inicial/producto", "inventario_inicial_detalle", "i.sucursal_id", "m.variante_id",
             f"JOIN {self.tabla('inventario_inicial')} i ON i.id = m.inventario_id"),
        )
        for etiqueta, origen, sucursal_col, variante_col, adicional in cruzados:
            requisitos = [(origen, ("variante_id",)), ("sucursal", ("id", "empresa_id")),
                          ("variante", ("id", "producto_id")), ("producto", ("id", "empresa_id"))]
            if origen == "inventario_inicial_detalle":
                requisitos += [(origen, ("inventario_id",)), ("inventario_inicial", ("id", "sucursal_id"))]
            else:
                requisitos += [(origen, ("sucursal_id",))]
            self.verificar(
                f"Cruces {etiqueta}", requisitos,
                f"SELECT COUNT(*) FROM {self.tabla(origen)} m {adicional} "
                f"JOIN {s} su ON su.id = {sucursal_col} "
                f"JOIN {v} va ON va.id = {variante_col} "
                f"JOIN {p} pr ON pr.id = va.producto_id "
                "WHERE su.empresa_id IS NULL OR pr.empresa_id IS NULL OR su.empresa_id <> pr.empresa_id",
            )
        self.verificar(
            "Cruces receta/insumo", [("receta_detalle", ("receta_id", "insumo_id")),
                                     ("receta", ("id", "variante_vendida_id")),
                                     ("variante", ("id", "producto_id")), ("producto", ("id", "empresa_id"))],
            f"SELECT COUNT(*) FROM {self.tabla('receta_detalle')} d "
            f"JOIN {self.tabla('receta')} r ON r.id = d.receta_id "
            f"JOIN {v} vv ON vv.id = r.variante_vendida_id "
            f"JOIN {v} vi ON vi.id = d.insumo_id "
            f"JOIN {p} pv ON pv.id = vv.producto_id JOIN {p} pi ON pi.id = vi.producto_id "
            "WHERE pv.empresa_id IS NULL OR pi.empresa_id IS NULL OR pv.empresa_id <> pi.empresa_id",
        )
        self.verificar(
            "Cruces modificador/insumo", [("variante_modificador", ("variante_id", "modificador_id")),
                                         ("modificador", ("id", "insumo_id")),
                                         ("variante", ("id", "producto_id")), ("producto", ("id", "empresa_id"))],
            f"SELECT COUNT(*) FROM {self.tabla('variante_modificador')} vm "
            f"JOIN {self.tabla('modificador')} m ON m.id = vm.modificador_id "
            f"JOIN {v} vv ON vv.id = vm.variante_id JOIN {v} vi ON vi.id = m.insumo_id "
            f"JOIN {p} pv ON pv.id = vv.producto_id JOIN {p} pi ON pi.id = vi.producto_id "
            "WHERE pv.empresa_id IS NULL OR pi.empresa_id IS NULL OR pv.empresa_id <> pi.empresa_id",
        )
        self.verificar(
            "Cruces configuración compra/producto", [("compra_config", ("empresa_id", "variante_id")),
                                                 ("variante", ("id", "producto_id")),
                                                 ("producto", ("id", "empresa_id"))],
            f"SELECT COUNT(*) FROM {self.tabla('compra_config')} c "
            f"JOIN {v} va ON va.id = c.variante_id JOIN {p} pr ON pr.id = va.producto_id "
            "WHERE pr.empresa_id IS NULL OR c.empresa_id <> pr.empresa_id",
        )
        self.verificar(
            "Configuraciones de compra con proveedor de otro propietario",
            [("compra_config", ("empresa_id", "proveedor_id")),
             ("empresa", ("id", "propietario_id")), ("proveedor", ("id", "propietario_id"))],
            f"SELECT COUNT(*) FROM {self.tabla('compra_config')} c "
            f"JOIN {self.tabla('empresa')} e ON e.id = c.empresa_id "
            f"JOIN {self.tabla('proveedor')} pr ON pr.id = c.proveedor_id "
            "WHERE e.propietario_id <> pr.propietario_id",
        )
        self.verificar(
            "Movimientos ligados a venta de otra sucursal",
            [("movimiento", ("sucursal_id", "venta_id")), ("venta", ("id", "sucursal_id"))],
            f"SELECT COUNT(*) FROM {self.tabla('movimiento')} m "
            f"JOIN {venta} ve ON ve.id = m.venta_id WHERE m.sucursal_id <> ve.sucursal_id",
        )
        self.verificar(
            "Cruces promoción detalle/producto/sucursal", [("promocion_detalle", ("id", "producto_id")),
                                                     ("producto", ("id", "empresa_id")),
                                                     ("sucursal", ("id", "empresa_id"))],
            self.sql_promociones_sucursales(),
        )
        self.verificar(
            "Cruces modificador histórico de venta/insumo",
            [("detalle_modificador_venta", ("venta_detalle_id", "insumo_id")),
             ("detalle_venta", ("id", "venta_id")), ("venta", ("id", "sucursal_id")),
             ("sucursal", ("id", "empresa_id")), ("variante", ("id", "producto_id")),
             ("producto", ("id", "empresa_id"))],
            f"SELECT COUNT(*) FROM {self.tabla('detalle_modificador_venta')} dm "
            f"JOIN {detalle} d ON d.id = dm.venta_detalle_id "
            f"JOIN {venta} ve ON ve.id = d.venta_id JOIN {s} su ON su.id = ve.sucursal_id "
            f"JOIN {v} va ON va.id = dm.insumo_id JOIN {p} pr ON pr.id = va.producto_id "
            "WHERE su.empresa_id IS NULL OR pr.empresa_id IS NULL OR su.empresa_id <> pr.empresa_id",
        )
        self.informar("Cruces promoción detalle/variante elegible", self.promociones_variantes_cruzadas())
        self.informar("Promociones sin sucursales explícitas", self.promociones_globales())
        self.verificar(
            "Promociones usadas en ventas de más de una empresa",
            [("venta_promocion", ("venta_id", "promocion_id")),
             ("venta", ("id", "sucursal_id")), ("sucursal", ("id", "empresa_id"))],
            f"SELECT COUNT(*) FROM (SELECT vp.promocion_id FROM {self.tabla('venta_promocion')} vp "
            f"JOIN {venta} ve ON ve.id = vp.venta_id JOIN {s} su ON su.id = ve.sucursal_id "
            "GROUP BY vp.promocion_id HAVING COUNT(DISTINCT su.empresa_id) > 1) conflictos",
        )
        self.informar("Precios históricos", "VentaDetalle.precio_unitario/subtotal; control por sucursal arriba. Precio actual en VarianteProducto.")
        self.verificar(
            "Variantes con precio actual nulo o negativo", [("variante", ("precio_venta",))],
            f"SELECT COUNT(*) FROM {v} WHERE precio_venta IS NULL OR precio_venta < 0",
        )
        self.verificar(
            "Detalles con precio histórico nulo o negativo", [("detalle_venta", ("precio_unitario",))],
            f"SELECT COUNT(*) FROM {detalle} WHERE precio_unitario IS NULL OR precio_unitario < 0",
        )
        self.informar("Proveedores y cuentas por pagar", "Proveedor tiene propietario usuario, no empresa; sin vínculo inequívoco para asignar catálogo.")

    def sql_promociones_sucursales(self):
        tabla_m2m = apps.get_model("promociones", "PromocionDetalle")._meta.get_field("sucursales").remote_field.through._meta.db_table
        tabla_m2m = connection.ops.quote_name(tabla_m2m)
        return (f"SELECT COUNT(*) FROM {self.tabla('promocion_detalle')} d "
                f"JOIN {tabla_m2m} ds ON ds.promociondetalle_id = d.id "
                f"JOIN {self.tabla('sucursal')} su ON su.id = ds.sucursal_id "
                f"JOIN {self.tabla('producto')} p ON p.id = d.producto_id "
                "WHERE su.empresa_id IS NULL OR p.empresa_id IS NULL OR su.empresa_id <> p.empresa_id")

    def promociones_globales(self):
        if not self.existe("promocion_detalle", "id"):
            return "NO VERIFICABLE"
        tabla_m2m = apps.get_model("promociones", "PromocionDetalle")._meta.get_field("sucursales").remote_field.through._meta.db_table
        if tabla_m2m not in connection.introspection.table_names():
            return "NO VERIFICABLE"
        tabla_m2m = connection.ops.quote_name(tabla_m2m)
        return self.escalar(
            f"SELECT COUNT(*) FROM {self.tabla('promocion_detalle')} d "
            f"LEFT JOIN {tabla_m2m} ds ON ds.promociondetalle_id = d.id "
            "WHERE ds.id IS NULL"
        )

    def promociones_variantes_cruzadas(self):
        if not (self.existe("promocion_detalle", "id", "producto_id")
                and self.existe("producto", "id", "empresa_id")
                and self.existe("variante", "id", "producto_id")):
            return "NO VERIFICABLE: falta columna producto.empresa_id"
        campo = apps.get_model("promociones", "PromocionDetalle")._meta.get_field("variantes_elegibles")
        tabla = campo.remote_field.through._meta.db_table
        if tabla not in connection.introspection.table_names():
            return "NO VERIFICABLE: falta tabla de variantes elegibles"
        tabla = connection.ops.quote_name(tabla)
        return self.escalar(
            f"SELECT COUNT(*) FROM {self.tabla('promocion_detalle')} d "
            f"JOIN {tabla} dv ON dv.promociondetalle_id = d.id "
            f"JOIN {self.tabla('producto')} pd ON pd.id = d.producto_id "
            f"JOIN {self.tabla('variante')} va ON va.id = dv.varianteproducto_id "
            f"JOIN {self.tabla('producto')} pv ON pv.id = va.producto_id "
            "WHERE pd.empresa_id IS NULL OR pv.empresa_id IS NULL OR pd.empresa_id <> pv.empresa_id"
        )
