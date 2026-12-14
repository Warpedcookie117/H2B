"""El caso de uso con un registro EN MEMORIA: filtros y páginas."""
from datetime import datetime, timezone

from django.test import SimpleTestCase

from inventario.historial.application import casos_uso
from inventario.historial.application.casos_uso import VerHistorial
from inventario.historial.domain.errores import ProductoNoExiste
from inventario.historial.domain.movimiento import Clase, Lugar, Movimiento

PISO = Lugar(1, "Piso")
F = datetime(2026, 12, 13, tzinfo=timezone.utc)


class RegistroEnMemoria:
    def __init__(self, movimientos, existencias):
        self._movimientos = movimientos
        self._existencias = existencias
        self.maximos = []

    def existe(self, producto_id):
        return producto_id == 1

    def movimientos(self, producto_id, maximo):
        self.maximos.append(maximo)
        return self._movimientos[:maximo]

    def existencias(self, producto_id):
        return self._existencias


def ventas_y_entradas(n):
    """n movimientos alternando venta / entrada, de lo más nuevo a lo más viejo."""
    movs = []
    for i in range(n, 0, -1):
        if i % 2:
            movs.append(Movimiento(i, F, "entrada", "reabastecimiento", 1, destino=PISO))
        else:
            movs.append(Movimiento(i, F, "salida", "venta", 1, origen=PISO))
    return movs


class VerHistorialTest(SimpleTestCase):

    def setUp(self):
        self.registro = RegistroEnMemoria(ventas_y_entradas(45), {1: 1})
        self.ver = VerHistorial(self.registro)

    def test_primera_pagina(self):
        p = self.ver(1)
        self.assertEqual([e.id for e in p.eventos], list(range(45, 25, -1)))
        self.assertEqual((p.total, p.hay_mas, p.completo), (45, True, True))
        self.assertEqual(p.conteos, {"todas": 45, "transferencia": 0, "venta": 22, "entrada": 23, "correccion": 0})

    def test_ver_mas(self):
        p = self.ver(1, antes=26)
        self.assertEqual(p.eventos[0].id, 25)
        p = self.ver(1, antes=6)
        self.assertEqual([e.id for e in p.eventos], [5, 4, 3, 2, 1])
        self.assertFalse(p.hay_mas)

    def test_filtrar_por_clase(self):
        p = self.ver(1, clase="venta", limite="5")
        self.assertEqual([e.id for e in p.eventos], [44, 42, 40, 38, 36])
        self.assertTrue(all(e.clase is Clase.VENTA for e in p.eventos))
        self.assertEqual(p.total, 22)
        self.assertIs(p.clase, Clase.VENTA)

    def test_limite_acotado(self):
        self.assertEqual(len(self.ver(1, limite="9999").eventos), 45)
        self.assertEqual(len(self.ver(1, limite="abc").eventos), 20)

    def test_producto_que_no_existe(self):
        with self.assertRaises(ProductoNoExiste):
            self.ver(2)
        with self.assertRaises(ProductoNoExiste):
            self.ver("x")

    def test_si_no_cupo_todo_lo_dice(self):
        viejo = casos_uso.MAXIMO_MOVIMIENTOS
        casos_uso.MAXIMO_MOVIMIENTOS = 10
        try:
            p = self.ver(1)
        finally:
            casos_uso.MAXIMO_MOVIMIENTOS = viejo
        self.assertFalse(p.completo)
        self.assertEqual(p.total, 10)
