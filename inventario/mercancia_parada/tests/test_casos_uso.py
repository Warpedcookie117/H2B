"""El caso de uso con repositorios EN MEMORIA: sin Django ni base de datos."""
from datetime import date

from django.test import SimpleTestCase

from inventario.mercancia_parada.application.casos_uso import ListarMercanciaParada
from inventario.mercancia_parada.domain.errores import PeriodoInvalido, SinPermiso
from inventario.mercancia_parada.domain.permisos import Actor
from inventario.mercancia_parada.domain.producto_parado import Pagina, Ubicacion
from inventario.mercancia_parada.domain.reglas import Alcance

HOY = date(2026, 12, 9)
DUENA = Actor(7, "dueño")


class InventarioEnMemoria:
    def __init__(self):
        self.consultas = []

    def buscar(self, consulta):
        self.consultas.append(consulta)
        return Pagina(productos=(), total_productos=0, total_piezas=0)


class UbicacionesEnMemoria:
    def activas(self):
        return [Ubicacion(1, "Piso", "piso"), Ubicacion(2, "Bodega", "bodega")]


class ListarMercanciaParadaTest(SimpleTestCase):

    def setUp(self):
        self.inventario = InventarioEnMemoria()
        self.listar = ListarMercanciaParada(self.inventario, UbicacionesEnMemoria())

    def test_por_defecto_toda_la_tienda_sin_nuevos(self):
        r = self.listar(DUENA, HOY)
        c = self.inventario.consultas[0]
        self.assertIsNone(c.duena_id)
        self.assertEqual(c.nuevos_desde, date(2026, 11, 10))
        self.assertEqual(c.limite, 20)
        self.assertIs(r.alcance, Alcance.TIENDA)
        self.assertEqual(len(r.ubicaciones), 2)

    def test_mis_productos_filtra_por_la_duena(self):
        self.listar(DUENA, HOY, alcance="mios")
        self.assertEqual(self.inventario.consultas[0].duena_id, DUENA.id)

    def test_incluir_nuevos(self):
        r = self.listar(DUENA, HOY, incluir_nuevos=True)
        self.assertIsNone(self.inventario.consultas[0].nuevos_desde)
        self.assertTrue(r.incluir_nuevos)

    def test_cajera_no(self):
        with self.assertRaises(SinPermiso):
            self.listar(Actor(3, "cajero"), HOY)
        self.assertEqual(self.inventario.consultas, [])

    def test_periodo_invalido_no_llega_al_repositorio(self):
        with self.assertRaises(PeriodoInvalido):
            self.listar(DUENA, HOY, desde="2026-10-01", hasta="2026-11-15")
        self.assertEqual(self.inventario.consultas, [])
