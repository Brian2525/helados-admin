"""Asigna el catálogo confirmado por Brian tras validar el diagnóstico agregado.

No identifica la empresa por nombre ni por ID. Un cambio en los conteos o en los
vínculos de sucursales requiere un nuevo diagnóstico antes de ejecutar la migración.
"""

from django.db import migrations
from django.db.models import Count, Sum


def asignar_catalogo(apps, schema_editor):
    alias = schema_editor.connection.alias
    Empresa = apps.get_model("sucursales", "Empresa")
    Sucursal = apps.get_model("sucursales", "Sucursal")
    Categoria = apps.get_model("inventario", "CategoriaProducto")
    Producto = apps.get_model("inventario", "Producto")
    Variante = apps.get_model("inventario", "VarianteProducto")
    Venta = apps.get_model("ventas", "Venta")
    VentaDetalle = apps.get_model("ventas", "VentaDetalle")
    Movimiento = apps.get_model("inventario", "MovimientoInventario")
    InventarioDiario = apps.get_model("inventario", "InventarioDiario")
    Compra = apps.get_model("compras", "ConfiguracionCompraInsumo")

    empresas = Empresa.objects.using(alias)
    sucursales = Sucursal.objects.using(alias)
    categorias = Categoria.objects.using(alias)
    productos = Producto.objects.using(alias)
    variantes = Variante.objects.using(alias)

    # Permite crear bases nuevas vacías mediante migrate. Nunca interpreta una
    # base parcialmente poblada como catálogo confirmado.
    if not (empresas.exists() or sucursales.exists() or categorias.exists()
            or productos.exists() or variantes.exists()
            or Venta.objects.using(alias).exists()
            or Movimiento.objects.using(alias).exists()):
        return

    if empresas.count() != 1:
        raise RuntimeError("Catálogo multiempresa: se esperaba exactamente una empresa; repetir diagnóstico.")
    empresa_id = empresas.values_list("pk", flat=True).get()
    if (sucursales.count() != 7
            or sucursales.filter(empresa_id=empresa_id, activa=True, tipo="OPERATIVA").count() != 6
            or sucursales.filter(empresa_id=empresa_id, activa=True, tipo="ADMINISTRATIVA").count() != 1):
        raise RuntimeError("Catálogo multiempresa: sucursales distintas del diagnóstico confirmado.")
    if (categorias.count(), productos.count(), variantes.count()) != (5, 10, 30):
        raise RuntimeError("Catálogo multiempresa: conteos de catálogo distintos del diagnóstico confirmado.")
    if categorias.exclude(empresa__isnull=True).exists() or productos.exclude(empresa__isnull=True).exists():
        raise RuntimeError("Catálogo multiempresa: existen asignaciones previas; no sobrescribirlas.")
    if productos.filter(categoria_id__isnull=False).exclude(
            categoria_id__in=categorias.values("pk")).exists():
        raise RuntimeError("Catálogo multiempresa: un producto referencia una categoría inexistente.")
    if variantes.exclude(producto_id__in=productos.values("pk")).exists():
        raise RuntimeError("Catálogo multiempresa: una variante referencia un producto inexistente.")
    if Compra.objects.using(alias).exclude(empresa_id=empresa_id).exists():
        raise RuntimeError("Catálogo multiempresa: compras vinculadas a otra empresa.")

    controles = (
        Venta.objects.using(alias).aggregate(n=Count("pk"), total=Sum("total")),
        VentaDetalle.objects.using(alias).aggregate(n=Count("pk"), subtotal=Sum("subtotal")),
        Movimiento.objects.using(alias).aggregate(n=Count("pk"), cantidad=Sum("cantidad")),
        InventarioDiario.objects.using(alias).aggregate(n=Count("pk"), cantidad=Sum("cantidad")),
    )
    if (categorias.filter(empresa__isnull=True).update(empresa_id=empresa_id) != 5
            or productos.filter(empresa__isnull=True).update(empresa_id=empresa_id) != 10):
        raise RuntimeError("Catálogo multiempresa: cambió el catálogo durante la asignación.")
    if (categorias.exclude(empresa_id=empresa_id).exists()
            or productos.exclude(empresa_id=empresa_id).exists()):
        raise RuntimeError("Catálogo multiempresa: la asignación quedó incompleta.")
    controles_despues = (
        Venta.objects.using(alias).aggregate(n=Count("pk"), total=Sum("total")),
        VentaDetalle.objects.using(alias).aggregate(n=Count("pk"), subtotal=Sum("subtotal")),
        Movimiento.objects.using(alias).aggregate(n=Count("pk"), cantidad=Sum("cantidad")),
        InventarioDiario.objects.using(alias).aggregate(n=Count("pk"), cantidad=Sum("cantidad")),
    )
    if controles != controles_despues:
        raise RuntimeError("Catálogo multiempresa: cambiaron controles históricos; revertir transacción.")


class Migration(migrations.Migration):
    dependencies = [
        ("inventario", "0029_categoriaproducto_empresa_producto_empresa_and_more"),
        ("ventas", "0018_variantesucursaldeshabilitada"),
        ("compras", "0012_configuracioncomprainsumo_nombre_presentacion"),
    ]

    operations = [migrations.RunPython(asignar_catalogo)]
