"""API del historial con movimientos hechos por el servicio de inventario real."""
from django.urls import reverse

from inventario.models import Categoria, Inventario, Producto, Ubicacion
from inventario.services.inventario_service import InventarioService
from ventas.tests.base import VentasBaseTestCase, crear_empleado

URL = "inventario:api_historial_producto"


class HistorialApiTest(VentasBaseTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.bodega = Ubicacion.objects.create(nombre="Bodega Interna", direccion="x",
                                              sucursal=cls.sucursal, tipo="bodega")
        cls.ayudante = crear_empleado("ayu", "Jimy", rol="ayudante")
        cabello = Categoria.objects.create(nombre="Cabello")
        tintes = Categoria.objects.create(nombre="Tintes", padre=cabello)
        cls.tinte = Producto.objects.create(nombre="Tinte neon", precio_mayoreo=10, precio_menudeo=10, dueño=cls.anais,
                                            categoria_padre=cabello, categoria=tintes)
        # Lo que pasó, en orden: alta con 8 en bodega, pasan 4 a piso,
        # se vende 1, Rosa corrige bodega a 3.
        InventarioService.entrada(cls.tinte, 8, cls.bodega, cls.yareli, motivo="nuevo")
        InventarioService.transferencia(cls.tinte, 4, cls.bodega, cls.piso, cls.ayudante)
        InventarioService.salida(cls.tinte, 1, cls.piso, cls.cajero, motivo="venta")
        InventarioService.ajuste(cls.tinte, 3, cls.bodega, cls.rosa, motivo="conteo")

    def pedir(self, empleado=None, producto=None, **params):
        self.login(empleado or self.cajero)
        return self.client.get(reverse(URL, args=[(producto or self.tinte).id]), params)

    def test_historial_completo_con_saldos(self):
        r = self.pedir()
        self.assertEqual(r.status_code, 200, r.content)
        datos = r.json()
        resumen = [(e["clase"], e["texto"], e["quien"], [(s["lugar"], s["antes"], s["despues"]) for s in e["saldos"]])
                   for e in datos["eventos"]]
        self.assertEqual(resumen, [
            ("correccion", "Se corrigió Bodega Interna: 1 pieza menos", "Rosa", [("Bodega Interna", 4, 3)]),
            ("venta", "Se vendió 1 pieza de Piso", "Cajero", [("Piso", 4, 3)]),
            ("transferencia", "Se pasaron 4 piezas de Bodega Interna a Piso", "Jimy",
             [("Bodega Interna", 8, 4), ("Piso", 0, 4)]),
            ("entrada", "Se dio de alta con 8 piezas en Bodega Interna", "Yareli", [("Bodega Interna", 0, 8)]),
        ])
        self.assertEqual((datos["total"], datos["hay_mas"], datos["completo"]), (4, False, True))
        self.assertEqual(datos["conteos"]["transferencia"], 1)

    def test_el_saldo_final_es_lo_de_hoy(self):
        eventos = self.pedir().json()["eventos"]
        hoy = {i.ubicacion.nombre: i.cantidad_actual for i in Inventario.objects.filter(producto=self.tinte)}
        self.assertEqual(hoy, {"Bodega Interna": 3, "Piso": 3})
        self.assertEqual(eventos[0]["saldos"][0]["despues"], hoy["Bodega Interna"])
        self.assertEqual(eventos[1]["saldos"][0]["despues"], hoy["Piso"])

    def test_filtro_y_paginas(self):
        datos = self.pedir(clase="transferencia").json()
        self.assertEqual([e["clase"] for e in datos["eventos"]], ["transferencia"])
        self.assertEqual(datos["clase"], "transferencia")
        primera = self.pedir(limite="2").json()
        self.assertTrue(primera["hay_mas"])
        resto = self.pedir(limite="2", antes=primera["siguiente"]).json()
        self.assertEqual([e["clase"] for e in resto["eventos"]], ["transferencia", "entrada"])
        self.assertFalse(resto["hay_mas"])

    def test_todos_los_roles_lo_ven(self):
        for empleado in (self.rosa, self.cajero, self.ayudante):
            self.assertEqual(self.pedir(empleado).status_code, 200)

    def test_sin_sesion_no(self):
        r = self.client.get(reverse(URL, args=[self.tinte.id]))
        self.assertEqual(r.status_code, 302)

    def test_producto_que_no_existe(self):
        self.login(self.cajero)
        r = self.client.get(reverse(URL, args=[999999]))
        self.assertEqual(r.status_code, 404)
        self.assertIn("error", r.json())

    def test_el_detalle_trae_la_seccion(self):
        self.login(self.ayudante)
        r = self.client.get(reverse("inventario:detalle_producto", args=[self.tinte.id]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'id="historial-producto"')
        self.assertContains(r, reverse(URL, args=[self.tinte.id]))
        self.assertContains(r, "historial_producto/main")


class BorrarUbicacionConPiezasTest(HistorialApiTest):

    def test_queda_en_el_historial_y_cuadra(self):
        self.login(self.rosa)
        r = self.client.delete(reverse("inventario:eliminar_inventario_ubicacion", args=[self.tinte.id, self.piso.id]))
        self.assertEqual(r.json(), {"success": True})
        eventos = self.pedir().json()["eventos"]
        e = eventos[0]
        self.assertEqual((e["clase"], e["texto"], e["quien"]), ("correccion", "Se corrigió Piso: 3 piezas menos", "Rosa"))
        self.assertEqual(e["saldos"], [{"lugar": "Piso", "antes": 3, "despues": 0}])

    def test_sin_piezas_no_agrega_nada(self):
        Inventario.objects.filter(producto=self.tinte, ubicacion=self.piso).update(cantidad_actual=0)
        antes = self.pedir().json()["total"]
        self.login(self.rosa)
        self.client.delete(reverse("inventario:eliminar_inventario_ubicacion", args=[self.tinte.id, self.piso.id]))
        self.assertEqual(self.pedir().json()["total"], antes)
