from decimal import ROUND_HALF_UP, Decimal

from django.db import migrations


def caja_por_pieza(apps, schema_editor):
    """
    Desde ahora el precio por cantidad es por PIEZA (desde N piezas). Algunas
    cajas se cargaron como total (48 por $1632): si el precio es más caro que
    el menudeo, era un total y se divide entre las piezas. Cada cambio se
    imprime para que quede en el log del deploy.
    """
    Presentacion = apps.get_model("inventario", "Presentacion")
    for p in Presentacion.objects.select_related("producto"):
        if p.precio > p.producto.precio_menudeo:
            nuevo = (p.precio / p.piezas).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            print(f"  {p.producto.nombre} {p.tipo} {p.piezas}: ${p.precio} -> ${nuevo} c/u")
            p.precio = nuevo
            p.save(update_fields=["precio"])


class Migration(migrations.Migration):

    dependencies = [
        ('inventario', '0019_precios_por_cantidad'),
    ]

    operations = [
        migrations.RunPython(caja_por_pieza, migrations.RunPython.noop, elidable=True),
    ]
