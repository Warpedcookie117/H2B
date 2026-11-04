"""
Venta con precio por cantidad (media docena, decena, caja = precio por pieza
desde N piezas) por el endpoint real del POS: precio de la BD, piezas al
inventario, ticket, formato viejo rechazado y reportes.

Producto como el 6036A de producción: menudeo $32, mayoreo $27, media
docena $25 (desde 6), caja $22 (desde 48).
"""
import json
from decimal import Decimal

from django.core.cache import cache
from django.urls import reverse

from inventario.models import Inventario, Presentacion, Producto, TipoPresentacion, Ubicacion
from ventas.models import Venta, VentaDetalle, piezas_vendidas
from ventas.services.ticket_service import generar_texto_ticket
from ventas.tests.base import VentasBaseTestCase
from ventas.tests.test_pos_reparto import PosRepartoTestCase


def serie_6036a(duena):
    p = Producto.objects.create(nombre="6036A", precio_menudeo=32, precio_mayoreo=27, dueño=duena)
    media = Presentacion.objects.create(producto=p, tipo=TipoPresentacion.MEDIA_DOCENA, piezas=6,
                                        precio=Decimal("25"))
    caja = Presentacion.objects.create(producto=p, tipo=TipoPresentacion.CAJA, piezas=48, precio=Decimal("22"))
    return p, media, caja


class VentaConPrecioPorCantidadTest(PosRepartoTestCase):

    def setUp(self):
        super().setUp()
        self.serie, self.media, self.caja = serie_6036a(self.rosa)

    def renglon(self, cantidad, precio, precio_cantidad=None):
        item = self.item(self.serie, precio, cantidad)
        if precio_cantidad is not None:
            item["precio_por_cantidad_id"] = precio_cantidad.id
        return item

    def test_8_piezas_a_media_docena(self):
        self.cobrar_ok([self.renglon(8, 25, self.media)], efectivo=200)

        detalle = VentaDetalle.objects.get()
        self.assertEqual((detalle.cantidad, detalle.piezas_por_unidad, detalle.piezas), (8, 1, 8))
        self.assertEqual(detalle.presentacion_nombre, "Media docena")
        self.assertEqual(detalle.subtotal, Decimal("200.00"))
        self.assertEqual(self.salida.call_args.kwargs["cantidad"], 8)

    def test_50_piezas_a_precio_de_caja(self):
        self.cobrar_ok([self.renglon(50, 22, self.caja)], efectivo=1100)
        self.assertEqual(Venta.objects.get().total, Decimal("1100.00"))
        self.assertEqual(self.salida.call_args.kwargs["cantidad"], 50)

    def test_precio_alterado_no_se_cobra(self):
        resp = self.cobrar([self.renglon(8, 1, self.media)], efectivo=8)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("ahora es $25.00 por pieza", resp.json()["message"])
        self.assertFalse(Venta.objects.exists())

    def test_precio_por_cantidad_de_otro_producto_no_se_acepta(self):
        ajena = Presentacion.objects.create(producto=self.prod_anais, tipo=TipoPresentacion.DECENA,
                                            piezas=10, precio=Decimal("9"))
        resp = self.cobrar([self.renglon(10, 9, ajena)], efectivo=90)
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(Venta.objects.exists())

    def test_precio_por_cantidad_borrado_no_se_acepta(self):
        item = self.renglon(8, 25, self.media)
        self.media.delete()
        resp = self.cobrar([item], efectivo=200)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("ya no existe", resp.json()["message"])

    def test_formato_viejo_de_cajas_se_rechaza(self):
        # Una pestaña del POS sin recargar manda "1 caja" con presentacion_id.
        item = self.item(self.serie, 22, 1)
        item["presentacion_id"] = self.caja.id
        resp = self.cobrar([item], efectivo=22)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Recarga la página", resp.json()["message"])
        self.assertFalse(Venta.objects.exists())

    def test_ticket_dice_media_docena_y_mayoreo(self):
        self.cobrar_ok([self.renglon(8, 25, self.media)], efectivo=200)
        texto = generar_texto_ticket(Venta.objects.get())
        self.assertIn("6036A - Media docena x8", texto)
        self.assertIn("PRECIO MAYOREO APLICADO", texto)

    def test_mas_vendidos_cuenta_piezas(self):
        self.cobrar_ok([self.renglon(8, 25, self.media)], efectivo=200)
        total = VentaDetalle.objects.filter(producto=self.serie).aggregate(n=piezas_vendidas())["n"]
        self.assertEqual(total, 8)


class InventarioRealTest(VentasBaseTestCase):
    """Sin mock: las piezas salen del inventario real del piso."""

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.login(self.cajero)
        s = self.client.session
        s["sucursal_actual"] = self.sucursal.id
        s["caja_actual"] = self.caja_anais.id
        s.save()
        Ubicacion.objects.create(nombre="Bodega", direccion="x", sucursal=self.sucursal, tipo="bodega")
        self.serie, self.media, _ = serie_6036a(self.rosa)
        Inventario.objects.create(producto=self.serie, ubicacion=self.piso, cantidad_actual=50)

    def cobrar(self, cantidad):
        payload = {"carrito": [{"producto_id": self.serie.id, "cantidad": cantidad, "precio_aplicado": 25,
                                "precio_por_cantidad_id": self.media.id}],
                   "pagado_efectivo": 25 * cantidad, "pagado_tarjeta": 0, "descuento_pct": 0}
        return self.client.post(reverse("ventas:procesar_venta"), json.dumps(payload),
                                content_type="application/json")

    def test_8_piezas_dejan_42(self):
        self.assertEqual(self.cobrar(8).status_code, 200)
        self.assertEqual(Inventario.objects.get(producto=self.serie).cantidad_actual, 42)

    def test_si_no_alcanzan_no_se_vende_nada(self):
        resp = self.cobrar(60)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("6036A", resp.json()["message"])
        self.assertEqual(Inventario.objects.get(producto=self.serie).cantidad_actual, 50)
        self.assertFalse(Venta.objects.exists())
