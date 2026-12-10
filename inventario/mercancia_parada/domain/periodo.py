"""
El periodo en el que se buscan productos sin ventas.

Decisión de las dueñas (dic-2026): máximo un mes. Se permiten 31 días y no
30 para que cualquier mes completo quepa (octubre, diciembre...), porque lo
usan para ver qué no se vendió en un mes de otro año y decidir qué pedir.
"""
from dataclasses import dataclass
from datetime import date, timedelta

from inventario.mercancia_parada.domain.errores import PeriodoInvalido

DIAS_MAXIMOS = 31
DIAS_POR_DEFECTO = 30


@dataclass(frozen=True)
class Periodo:
    desde: date
    hasta: date

    @property
    def dias(self) -> int:
        return (self.hasta - self.desde).days + 1

    def incluye(self, dia: date) -> bool:
        return self.desde <= dia <= self.hasta

    @classmethod
    def por_defecto(cls, hoy: date) -> "Periodo":
        """Los últimos 30 días, hoy incluido."""
        return cls(hoy - timedelta(days=DIAS_POR_DEFECTO - 1), hoy)

    @classmethod
    def desde_texto(cls, desde: str | None, hasta: str | None, hoy: date) -> "Periodo":
        """
        Fechas en formato AAAA-MM-DD, ambas inclusive. Sin ninguna de las dos,
        los últimos 30 días. Con solo una, es un error: no se adivina la otra.
        """
        desde = (desde or "").strip()
        hasta = (hasta or "").strip()
        if not desde and not hasta:
            return cls.por_defecto(hoy)
        if not desde or not hasta:
            raise PeriodoInvalido("Elige las dos fechas: desde cuándo y hasta cuándo.")

        inicio = _fecha(desde)
        fin = _fecha(hasta)
        if inicio > fin:
            raise PeriodoInvalido("La fecha de inicio va antes que la de fin.")
        if fin > hoy:
            raise PeriodoInvalido("No puedes elegir días que todavía no pasan.")

        periodo = cls(inicio, fin)
        if periodo.dias > DIAS_MAXIMOS:
            raise PeriodoInvalido(f"Elige máximo {DIAS_MAXIMOS} días (un mes).")
        return periodo


def _fecha(texto: str) -> date:
    try:
        return date.fromisoformat(texto)
    except ValueError:
        raise PeriodoInvalido("Esa fecha no se entiende. Elígela en el calendario.") from None
