"""API y repositorio con la base de datos real de tests."""
from datetime import datetime, timedelta

from django.urls import reverse
from django.utils import timezone

from inventario.models import Inventario, Producto, Ubicacion
from ventas.models import VentaDetalle
from ventas.tests.base import D, VentasBaseTestCase

URL = "inventario:api_mercancia_parada"


def hace(dias):
    return timezone.localtime() - timedelta(days=dias)


class MercanciaParadaTest(VentasBaseTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.bodega = Ubicacion.objects.create(nombre="Bodega", direccion="x", sucursal=cls.sucursal, tipo="bodega")
        cls.cerrada = Ubicacion.objects.create(nombre="Cerrada", direccion="x", tipo="global", activa=False)

        def producto(nombre, duena, piso=0, bodega=0, dias_registrado=200, activo=True):
            p = Producto.objects.create(nombre=nombre, precio_mayoreo=10, precio_menudeo=10,
                                        dueño=duena, activo=activo)
            Producto.objects.filter(pk=p.pk).update(fecha_registro=hace(dias_registrado))
            if piso:
                Inventario.objects.create(producto=p, ubicacion=cls.piso, cantidad_actual=piso)
            if bodega:
                Inventario.objects.create(producto=p, ubicacion=cls.bodega, cantidad_actual=bodega)
            return p

        cls.decoracion = producto("Decoracion navidad", cls.rosa, piso=0, bodega=1127)
        cls.tinte = producto("Tinte neon", cls.anais, piso=4, bodega=4)
        cls.vendido = producto("Se vende", cls.rosa, piso=50)
        cls.devuelto = producto("Lo devolvieron", cls.rosa, piso=3)
        cls.nuevo = producto("Recien llegado", cls.rosa, piso=500, dias_registrado=5)
        cls.inactivo = producto("Desactivado", cls.rosa, piso=900, activo=False)
        cls.sin_piezas = producto("Agotado", cls.rosa)
        cls.solo_cerrada = producto("En ubicacion cerrada", cls.rosa)
        Inventario.objects.create(producto=cls.solo_cerrada, ubicacion=cls.cerrada, cantidad_actual=70)

    def setUp(self):
        # Vendido hace 3 días: no está parado en los últimos 30.
        self.crear_venta([self.renglon(self.vendido, 10)], efectivo=10, fecha=hace(3))
        # Vendido y devuelto: netea 0 piezas, sí cuenta como parado.
        v = self.crear_venta([self.renglon(self.devuelto, 10)], efectivo=10, fecha=hace(2))
        original = v.detalles.get()
        VentaDetalle.objects.create(venta=v, producto=self.devuelto, cantidad=-1, devuelve=original,
                                    precio_unitario=D(10), subtotal=D(-10))
        # El tinte se vendió hace 60 días: fuera del periodo, cuenta como última venta.
        self.crear_venta([self.renglon(self.tinte, 10)], efectivo=10, fecha=hace(60))

    def pedir(self, empleado=None, **params):
        self.login(empleado or self.rosa)
        return self.client.get(reverse(URL), params)

    def nombres(self, r):
        return [p["nombre"] for p in r.json()["productos"]]

    def test_lista_de_mas_piezas_a_menos(self):
        r = self.pedir()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.nombres(r), ["Decoracion navidad", "Tinte neon", "Lo devolvieron"])
        datos = r.json()
        self.assertEqual(datos["total_productos"], 3)
        self.assertEqual(datos["total_piezas"], 1127 + 8 + 3)

    def test_existencias_y_ultima_venta(self):
        tinte = next(p for p in self.pedir().json()["productos"] if p["id"] == self.tinte.id)
        self.assertEqual(tinte["piezas"], 8)
        self.assertEqual([(e["ubicacion"], e["piezas"]) for e in tinte["existencias"]],
                         [("Piso", 4), ("Bodega", 4)])
        self.assertIsNotNone(tinte["ultima_venta"])
        self.assertEqual(tinte["duena"], "Anais")
        self.assertEqual(tinte["url"], reverse("inventario:detalle_producto", args=[self.tinte.id]))

    def test_nuevos_con_el_boton(self):
        self.assertIn("Recien llegado", self.nombres(self.pedir(nuevos="1")))
        self.assertNotIn("Recien llegado", self.nombres(self.pedir()))

    def test_mis_productos(self):
        self.assertEqual(self.nombres(self.pedir(alcance="mios")), ["Decoracion navidad", "Lo devolvieron"])
        self.assertEqual(self.nombres(self.pedir(self.anais, alcance="mios")), ["Tinte neon"])

    def test_limite(self):
        r = self.pedir(limite="1")
        self.assertEqual(self.nombres(r), ["Decoracion navidad"])
        self.assertEqual(r.json()["total_productos"], 3)

    def test_periodo_pasado_y_producto_que_no_existia(self):
        # Hace 70 a 40 días: el tinte (vendido hace 60) no está parado; el
        # recién llegado no existía, ni con el botón de nuevos.
        desde = hace(70).date().isoformat()
        hasta = hace(40).date().isoformat()
        nombres = self.nombres(self.pedir(desde=desde, hasta=hasta, nuevos="1"))
        self.assertNotIn("Tinte neon", nombres)
        self.assertNotIn("Recien llegado", nombres)
        self.assertIn("Se vende", nombres)

    def test_periodo_invalido(self):
        r = self.pedir(desde=hace(40).date().isoformat(), hasta=hace(0).date().isoformat())
        self.assertEqual(r.status_code, 400)
        self.assertIn("máximo 31 días", r.json()["error"])

    def test_solo_duenas(self):
        self.assertEqual(self.pedir(self.cajero).status_code, 403)

    def test_el_dashboard_trae_la_seccion(self):
        self.login(self.rosa)
        r = self.client.get(reverse("tienda_temp:dashboard_dueno"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'id="mercancia-parada"')
        self.assertContains(r, reverse(URL))
        self.assertContains(r, "mercancia_parada/main")

    def test_ubicaciones_activas_para_el_vivo(self):
        ids = [u["id"] for u in self.pedir().json()["ubicaciones"]]
        self.assertIn(self.piso.id, ids)
        self.assertIn(self.bodega.id, ids)
        self.assertNotIn(self.cerrada.id, ids)
