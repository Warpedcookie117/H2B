"""Reglas puras: sin base de datos."""
from datetime import date

from django.test import SimpleTestCase

from inventario.mercancia_parada.domain.errores import PeriodoInvalido, SinPermiso
from inventario.mercancia_parada.domain.periodo import Periodo
from inventario.mercancia_parada.domain.permisos import Actor, exigir_duena
from inventario.mercancia_parada.domain.reglas import (
    LIMITE_MAXIMO,
    LIMITE_POR_DEFECTO,
    Alcance,
    es_nuevo,
    limite_valido,
    registrados_desde_para_ser_nuevos,
)

HOY = date(2026, 12, 9)


class PeriodoTest(SimpleTestCase):

    def test_sin_fechas_son_los_ultimos_30_dias(self):
        p = Periodo.desde_texto(None, "", HOY)
        self.assertEqual(p, Periodo(date(2026, 11, 10), HOY))
        self.assertEqual(p.dias, 30)

    def test_un_mes_de_31_dias_cabe(self):
        p = Periodo.desde_texto("2026-10-01", "2026-10-31", HOY)
        self.assertEqual(p.dias, 31)

    def test_septiembre_de_otro_anio(self):
        p = Periodo.desde_texto("2025-09-01", "2025-09-30", HOY)
        self.assertEqual((p.desde, p.hasta), (date(2025, 9, 1), date(2025, 9, 30)))

    def test_mas_de_31_dias_no(self):
        with self.assertRaisesMessage(PeriodoInvalido, "máximo 31 días"):
            Periodo.desde_texto("2026-10-01", "2026-11-01", HOY)

    def test_dias_que_no_pasan_no(self):
        with self.assertRaises(PeriodoInvalido):
            Periodo.desde_texto("2026-12-01", "2026-12-10", HOY)

    def test_al_reves_no(self):
        with self.assertRaises(PeriodoInvalido):
            Periodo.desde_texto("2026-12-05", "2026-12-01", HOY)

    def test_una_sola_fecha_no(self):
        with self.assertRaises(PeriodoInvalido):
            Periodo.desde_texto("2026-12-01", None, HOY)

    def test_fecha_rara_no(self):
        with self.assertRaises(PeriodoInvalido):
            Periodo.desde_texto("ayer", "2026-12-01", HOY)

    def test_un_solo_dia(self):
        p = Periodo.desde_texto("2026-12-09", "2026-12-09", HOY)
        self.assertEqual(p.dias, 1)
        self.assertTrue(p.incluye(HOY))


class ReglasTest(SimpleTestCase):

    def test_nuevo_es_menos_de_30_dias_al_final_del_periodo(self):
        p = Periodo(date(2026, 9, 1), date(2026, 9, 30))
        self.assertEqual(registrados_desde_para_ser_nuevos(p), date(2026, 9, 1))
        self.assertTrue(es_nuevo(date(2026, 9, 1), p))
        self.assertFalse(es_nuevo(date(2026, 8, 31), p))

    def test_limite(self):
        self.assertEqual(limite_valido(None), LIMITE_POR_DEFECTO)
        self.assertEqual(limite_valido("abc"), LIMITE_POR_DEFECTO)
        self.assertEqual(limite_valido("0"), 1)
        self.assertEqual(limite_valido("40"), 40)
        self.assertEqual(limite_valido("999999"), LIMITE_MAXIMO)

    def test_alcance(self):
        self.assertIs(Alcance.desde_texto("mios"), Alcance.MIOS)
        self.assertIs(Alcance.desde_texto("tienda"), Alcance.TIENDA)
        self.assertIs(Alcance.desde_texto(None), Alcance.TIENDA)
        self.assertIs(Alcance.desde_texto("otra"), Alcance.TIENDA)


class PermisosTest(SimpleTestCase):

    def test_solo_duenas(self):
        exigir_duena(Actor(1, "dueño"))
        with self.assertRaises(SinPermiso):
            exigir_duena(Actor(2, "cajero"))
        with self.assertRaises(SinPermiso):
            exigir_duena(None)
