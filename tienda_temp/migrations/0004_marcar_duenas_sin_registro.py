"""Fabiola, Kimberly y Anais salen en el cobro rápido (producto sin registro)."""
from django.db import migrations

CUENTAS = [
    "FabiolaGloria", "kimberlytg", "Anais Torres",  # producción
    "Kimberly", "Anais117",                         # base local de pruebas
]


def marcar(apps, schema_editor):
    apps.get_model("tienda_temp", "Empleado").objects.filter(
        user__username__in=CUENTAS, rol="dueño",
    ).update(sale_en_sin_registro=True)


class Migration(migrations.Migration):

    dependencies = [("tienda_temp", "0003_sin_registro_de_quien")]

    operations = [migrations.RunPython(marcar, migrations.RunPython.noop)]
