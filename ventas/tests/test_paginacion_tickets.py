"""Los historiales de tickets y cortes salen por páginas y conservan los filtros."""
from django.urls import reverse

from ventas.models import CorteCaja
from ventas.tests.base import VentasBaseTestCase


class PaginacionHistorialesTest(VentasBaseTestCase):

    def setUp(self):
        self.client.force_login(self.rosa.user)

    def revisar(self, url, nombre):
        r = self.client.get(url, {"caja": self.caja_anais.id})
        self.assertEqual(len(r.context[nombre]), 50)
        self.assertContains(r, f"?caja={self.caja_anais.id}&amp;page=2")
        primera = {x.id for x in r.context[nombre]}

        r = self.client.get(url, {"caja": self.caja_anais.id, "page": 2})
        segunda = {x.id for x in r.context[nombre]}
        self.assertEqual(len(segunda), 5)
        self.assertFalse(primera & segunda)

        # Una página que no existe no truena
        self.assertEqual(self.client.get(url, {"page": "abc"}).status_code, 200)
        self.assertEqual(self.client.get(url, {"page": 999}).status_code, 200)

    def test_tickets(self):
        for _ in range(55):
            self.crear_venta([self.renglon(self.prod_rosa, 10)], efectivo=10)
        self.revisar(reverse("ventas:tickets_ventas", args=[self.sucursal.id]), "ventas")

    def test_cortes(self):
        CorteCaja.objects.bulk_create(
            CorteCaja(caja=self.caja_anais, empleado=self.cajero, total_general=10, total_por_dueno={})
            for _ in range(55)
        )
        self.revisar(reverse("ventas:tickets_cortes_caja", args=[self.sucursal.id]), "cortes")
