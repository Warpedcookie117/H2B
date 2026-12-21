"""El pago exacto con descuento siempre pasa (antes 7.65 > 7.6499999 lo rechazaba)."""
import random
from decimal import Decimal

from ventas.models import Venta
from ventas.services.pos_service import POSService
from ventas.tests.base import VentasBaseTestCase


class PagoExactoTest(VentasBaseTestCase):

    def cobrar(self, precios, pct, efectivo=0, tarjeta=0):
        carrito = [{"es_servicio": True, "nombre_servicio": "Copias", "cantidad": c, "precio_aplicado": p}
                   for p, c in precios]
        return POSService.crear_venta(self.cajero, self.sucursal, self.caja_anais.id, carrito,
                                      float(efectivo), float(tarjeta), pct)["venta"]

    def exacto(self, precios, pct):
        """Lo que debe pagar, en centavos enteros."""
        sub = sum(round(p * 100) * c for p, c in precios)
        return Decimal(sub - (sub * pct + 50) // 100) / 100

    def test_pago_exacto_siempre_pasa(self):
        rng = random.Random(7)
        casos = [([(133.30, 1)], 10), ([(9, 1)], 15), ([(3, 1)], 5), ([(19.90, 3)], 0), ([(0.1, 1), (0.2, 1)], 0)]
        casos += [([(rng.randint(1, 90000) / 100, rng.randint(1, 6)) for _ in range(rng.randint(1, 4))],
                   rng.choice([0, 5, 10, 15])) for _ in range(60)]
        for precios, pct in casos:
            total = self.exacto(precios, pct)
            mitad = (total / 2).quantize(Decimal("0.01"))
            for ef, tj in ((0, total), (total, 0), (mitad, total - mitad)):
                with self.subTest(precios=precios, pct=pct, ef=ef, tj=tj):
                    v = Venta.objects.get(pk=self.cobrar(precios, pct, ef, tj).pk)
                    self.assertEqual((v.total, v.cambio), (total, 0))
                    self.assertEqual(v.subtotal - v.descuento, v.total)
                    self.assertEqual(v.pagado_efectivo + v.pagado_tarjeta, total)

    def test_un_centavo_de_mas_o_de_menos_si_se_rechaza(self):
        for tarjeta in (119.96, 119.98):
            with self.assertRaises(ValueError):
                self.cobrar([(133.30, 1)], 10, tarjeta=tarjeta)

    def test_cambio(self):
        v = self.cobrar([(133.30, 1)], 10, efectivo=200)
        self.assertEqual(Venta.objects.get(pk=v.pk).cambio, Decimal("80.03"))
