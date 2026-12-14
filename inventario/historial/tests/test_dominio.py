"""Armar el historial: juntar transferencias, saldos y textos. Sin base de datos."""
from datetime import datetime, timezone

from django.test import SimpleTestCase

from inventario.historial.domain.movimiento import Clase, Lugar, Movimiento, armar_eventos

PISO = Lugar(1, "Piso")
BODEGA = Lugar(2, "Bodega Interna")
CEDIS = Lugar(3, "CEDIS")
F = datetime(2026, 12, 13, 18, 0, tzinfo=timezone.utc)


def mov(id, tipo, motivo, cantidad, origen=None, destino=None, quien="Yareli", transferencia=None):
    return Movimiento(id=id, fecha=F, tipo=tipo, motivo=motivo, cantidad=cantidad,
                      origen=origen, destino=destino, quien=quien, transferencia_id=transferencia)


class ArmarEventosTest(SimpleTestCase):

    def setUp(self):
        # De lo más nuevo a lo más viejo. Historia: alta con 10 en bodega,
        # pasan 6 a piso, se venden 2 de piso, conteo de bodega +1.
        self.movs = [
            mov(5, "ajuste", "conteo", 1, destino=BODEGA, quien="Rosa"),
            mov(4, "salida", "venta", 2, origen=PISO, quien="Cajero"),
            mov(3, "entrada", "transferencia", 6, destino=PISO, transferencia=9),
            mov(2, "salida", "transferencia", 6, origen=BODEGA, transferencia=9),
            mov(1, "entrada", "nuevo", 10, destino=BODEGA, quien=""),
        ]
        self.hoy = {PISO.id: 4, BODEGA.id: 5}

    def test_junta_la_transferencia_en_un_evento(self):
        eventos = armar_eventos(self.movs, self.hoy)
        self.assertEqual([e.id for e in eventos], [5, 4, 3, 1])
        t = eventos[2]
        self.assertIs(t.clase, Clase.TRANSFERENCIA)
        self.assertEqual((t.origen, t.destino, t.cantidad), (BODEGA, PISO, 6))
        self.assertEqual(t.texto, "Se pasaron 6 piezas de Bodega Interna a Piso")

    def test_saldos_antes_y_despues(self):
        eventos = {e.id: e for e in armar_eventos(self.movs, self.hoy)}
        saldos = lambda e: [(s.lugar.nombre, s.antes, s.despues) for s in e.saldos]
        self.assertEqual(saldos(eventos[5]), [("Bodega Interna", 4, 5)])
        self.assertEqual(saldos(eventos[4]), [("Piso", 6, 4)])
        self.assertEqual(saldos(eventos[3]), [("Bodega Interna", 10, 4), ("Piso", 0, 6)])
        self.assertEqual(saldos(eventos[1]), [("Bodega Interna", 0, 10)])

    def test_textos(self):
        eventos = {e.id: e for e in armar_eventos(self.movs, self.hoy)}
        self.assertEqual(eventos[5].texto, "Se corrigió Bodega Interna: 1 pieza más (conteo)")
        self.assertEqual(eventos[4].texto, "Se vendieron 2 piezas de Piso")
        self.assertEqual(eventos[1].texto, "Se dio de alta con 10 piezas en Bodega Interna")
        self.assertIs(eventos[4].clase, Clase.VENTA)
        self.assertIs(eventos[5].clase, Clase.CORRECCION)
        self.assertIs(eventos[1].clase, Clase.ENTRADA)

    def test_mas_textos(self):
        casos = [
            (mov(1, "salida", "venta", 1, origen=PISO), "Se vendió 1 pieza de Piso"),
            (mov(1, "entrada", "devolucion", 2, destino=PISO), "Regresaron 2 piezas a Piso (devolución de un cliente)"),
            (mov(1, "entrada", "reabastecimiento", 1127, destino=CEDIS), "Entraron 1,127 piezas a CEDIS"),
            (mov(1, "entrada", "compra", 1, destino=CEDIS), "Entró 1 pieza a CEDIS (compra)"),
            (mov(1, "salida", "correccion", 3, origen=PISO), "Se corrigió Piso: 3 piezas menos"),
            (mov(1, "salida", "daño", 1, origen=PISO), "Salió 1 pieza de Piso por daño"),
            (mov(1, "salida", "venta", 1, origen=None), "Se vendió 1 pieza de un lugar que ya no existe"),
        ]
        for m, texto in casos:
            self.assertEqual(armar_eventos([m], {})[0].texto, texto)

    def test_devolucion_va_con_ventas(self):
        e = armar_eventos([mov(1, "entrada", "devolucion", 1, destino=PISO)], {})[0]
        self.assertIs(e.clase, Clase.VENTA)
        self.assertEqual(e.etiqueta, "Devolución")

    def test_etiquetas(self):
        eventos = {e.id: e.etiqueta for e in armar_eventos(self.movs, self.hoy)}
        self.assertEqual(eventos, {5: "Conteo", 4: "Venta", 3: "Transferencia", 1: "Alta"})
        e = armar_eventos([mov(1, "salida", "correccion", 1, origen=PISO)], {})[0]
        self.assertEqual(e.etiqueta, "Corrección")

    def test_transferencia_cortada_solo_si_no_cupo_todo(self):
        # Solo llegó la mitad nueva (la de entrada) de la transferencia más vieja.
        movs = [mov(3, "salida", "venta", 1, origen=PISO),
                mov(2, "entrada", "transferencia", 5, destino=PISO, transferencia=7)]
        self.assertEqual([e.id for e in armar_eventos(movs, {PISO.id: 4}, completo=False)], [3])
        self.assertEqual([e.id for e in armar_eventos(movs, {PISO.id: 4}, completo=True)], [3, 2])

    def test_clase_desde_texto(self):
        self.assertIs(Clase.desde_texto("venta"), Clase.VENTA)
        self.assertIsNone(Clase.desde_texto(""))
        self.assertIsNone(Clase.desde_texto("otra"))
