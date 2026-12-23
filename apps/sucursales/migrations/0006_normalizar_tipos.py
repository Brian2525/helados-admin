from django.db import migrations


def normalizar_tipos(apps, schema_editor):
    sucursales = apps.get_model("sucursales", "Sucursal").objects.using(
        schema_editor.connection.alias
    )
    for tipo in ("operativa", "administrativa"):
        sucursales.filter(tipo=tipo).update(tipo=tipo.upper())


class Migration(migrations.Migration):
    dependencies = [("sucursales", "0005_sucursal_tipo")]
    operations = [
        migrations.RunPython(normalizar_tipos, migrations.RunPython.noop),
    ]
