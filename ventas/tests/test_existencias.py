"""Existencias del producto para el POS (Traer piezas a Piso)."""
from django.urls import reverse

from inventario.models import Inventario, Ubicacion
from ventas.tests.base import VentasBaseTestCase


class ExistenciasPOSTest(VentasBaseTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.bodega = Ubicacion.objects.create(nombre="Bodega Interna", direccion="x", sucursal=cls.sucursal, tipo="bodega")
        cls.moderna = Ubicacion.objects.create(nombre="Almacen Moderna", direccion="x", tipo="global")
        cls.chica = Ubicacion.objects.create(nombre="Almacen Chico", direccion="x", tipo="global")
        cls.cerrada = Ubicacion.objects.create(nombre="Cerrada", direccion="x", tipo="global", activa=False)
        p = cls.prod_rosa
        Inventario.objects.create(producto=p, ubicacion=cls.piso, cantidad_actual=1)
        Inventario.objects.create(producto=p, ubicacion=cls.bodega, cantidad_actual=0)
        Inventario.objects.create(producto=p, ubicacion=cls.chica, cantidad_actual=5)
        Inventario.objects.create(producto=p, ubicacion=cls.moderna, cantidad_actual=120)
        Inventario.objects.create(producto=p, ubicacion=cls.cerrada, cantidad_actual=99)

    def entrar(self, empleado=None):
        self.login(empleado or self.cajero)
        s = self.client.session
        s["sucursal_actual"] = self.sucursal.id
        s["caja_actual"] = self.caja_anais.id
        s.save()

    def pedir(self, producto=None):
        return self.client.get(reverse("ventas:existencias_producto", args=[(producto or self.prod_rosa).id]))

    def test_piso_bodega_y_otras_de_mas_a_menos(self):
        self.entrar()
        r = self.pedir()
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual(d["piso"], {"id": self.piso.id, "nombre": "Piso", "piezas": 1})
        self.assertEqual(d["bodega"]["piezas"], 0)
        self.assertEqual([(o["nombre"], o["piezas"]) for o in d["otras"]],
                         [("Almacen Moderna", 120), ("Almacen Chico", 5)])   # sin la cerrada
        self.assertEqual(d["producto"]["nombre"], "Bolsa Rosa")

    def test_sin_registro_en_bodega_sale_en_cero(self):
        self.entrar()
        d = self.pedir(self.prod_anais).json()
        self.assertEqual(d["piso"]["piezas"], 0)
        self.assertEqual(d["bodega"]["piezas"], 0)
        self.assertEqual(d["otras"], [])

    def test_solo_quien_usa_el_pos(self):
        from ventas.tests.base import crear_empleado
        ayudante = crear_empleado("ayu", "Ayu", rol="ayudante")
        self.entrar(ayudante)
        self.assertEqual(self.pedir().status_code, 403)

    def test_sin_sucursal(self):
        self.login(self.cajero)
        self.assertEqual(self.pedir().status_code, 400)

    def test_transferir_desde_el_pos_sube_el_piso(self):
        """El modal usa el mismo endpoint de transferir; la cajera sí puede."""
        self.entrar()
        r = self.client.post(reverse("inventario:transferir_inventario"), {
            "producto_id": self.prod_rosa.id, "origen_id": self.moderna.id,
            "destino": self.piso.id, "cantidad": 3,
        }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertTrue(r.json()["success"], r.content)
        self.assertEqual(r.json()["cantidad_destino"], 4)
        self.assertEqual(Inventario.objects.get(producto=self.prod_rosa, ubicacion=self.moderna).cantidad_actual, 117)
