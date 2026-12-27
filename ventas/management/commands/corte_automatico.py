from django.core.management.base import BaseCommand
from django.utils import timezone

from ventas.services.corte_service import cortes_automaticos


class Command(BaseCommand):
    help = "Corta las cajas que se quedaron sin corte en días anteriores (corre a las 3 am)."

    def handle(self, *args, **options):
        creados = cortes_automaticos()
        if not creados:
            self.stdout.write("Sin cajas pendientes de corte.")
        for c in creados:
            self.stdout.write(
                f"Corte #{c.id} {c.caja_nombre}: ${c.total_general} "
                f"({c.ventas.count()} ventas) {timezone.localtime(c.fecha):%Y-%m-%d %H:%M}"
            )
