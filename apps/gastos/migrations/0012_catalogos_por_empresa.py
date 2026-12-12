from django.db import migrations, models
import django.db.models.deletion


def preparar_catalogos(apps, schema_editor):
    categoria = apps.get_model("gastos", "CategoriaGasto")
    categorias = categoria.objects.using(schema_editor.connection.alias)
    nombres = {}
    nomina = None
    cambios = []
    for registro in categorias.order_by("pk"):
        nombre = registro.nombre.strip().casefold()
        clave = (registro.empresa_id, nombre)
        if clave in nombres:
            raise ValueError(
                f"Las categorías {nombres[clave]} y {registro.pk} tienen el mismo nombre en su catálogo. "
                "Resuelve el duplicado antes de aplicar la migración."
            )
        nombres[clave] = registro.pk
        registro.nombre_normalizado = nombre
        if clave == (None, "nómina"):
            registro.codigo_sistema = "nomina"
            registro.activa = True
            nomina = registro
        cambios.append(registro)
    categorias.bulk_update(cambios, ["nombre_normalizado", "codigo_sistema", "activa"])
    if nomina is None:
        categorias.create(
            nombre="Nómina", nombre_normalizado="nómina", codigo_sistema="nomina", activa=True,
            descripcion="Categoría reservada para pagos de nómina",
        )


class Migration(migrations.Migration):
    dependencies = [("gastos", "0011_categoriagasto_empresa")]

    operations = [
        migrations.AddField(
            model_name="categoriagasto", name="nombre_normalizado",
            field=models.CharField(default="", editable=False, max_length=300), preserve_default=False,
        ),
        migrations.AddField(
            model_name="categoriagasto", name="codigo_sistema",
            field=models.CharField(blank=True, editable=False, max_length=20, null=True, unique=True),
        ),
        migrations.AlterField(
            model_name="categoriagasto", name="nombre", field=models.CharField(max_length=100),
        ),
        migrations.RunPython(preparar_catalogos, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="categoriagasto", name="empresa",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="categorias_gasto", to="sucursales.empresa",
            ),
        ),
        migrations.AddConstraint(
            model_name="categoriagasto",
            constraint=models.UniqueConstraint(
                fields=["nombre_normalizado"], condition=models.Q(empresa__isnull=True),
                name="categoria_gasto_nombre_generico_unico",
            ),
        ),
        migrations.AddConstraint(
            model_name="categoriagasto",
            constraint=models.UniqueConstraint(
                fields=["empresa", "nombre_normalizado"], condition=models.Q(empresa__isnull=False),
                name="categoria_gasto_nombre_empresa_unico",
            ),
        ),
        migrations.AddConstraint(
            model_name="categoriagasto",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(codigo_sistema__isnull=True)
                    | models.Q(codigo_sistema="nomina", empresa__isnull=True, activa=True)
                ),
                name="categoria_gasto_sistema_valida",
            ),
        ),
    ]
