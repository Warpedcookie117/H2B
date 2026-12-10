"""
Reglas de qué entra en la lista de mercancía parada.

  - Un producto "nuevo" es el que, al terminar el periodo, llevaba menos de
    30 días registrado: todavía no tuvo tiempo de venderse. Las dueñas
    deciden con un botón si lo ven o no.
  - Un producto registrado DESPUÉS del periodo nunca entra: no existía, así
    que no se puede decir que "no se vendió" en esos días.
  - El alcance es "toda la tienda" o "mis productos" (los de la dueña).
"""
from datetime import date, timedelta
from enum import Enum

from inventario.mercancia_parada.domain.periodo import Periodo

DIAS_PARA_DEJAR_DE_SER_NUEVO = 30

LIMITE_POR_DEFECTO = 20
LIMITE_MAXIMO = 3000   # exportar "todo" cabe aquí; la tienda tiene ~2600 productos activos


class Alcance(str, Enum):
    TIENDA = "tienda"
    MIOS = "mios"

    @classmethod
    def desde_texto(cls, texto: str | None) -> "Alcance":
        return cls.MIOS if (texto or "").strip() == cls.MIOS.value else cls.TIENDA


def registrados_desde_para_ser_nuevos(periodo: Periodo) -> date:
    """Registrado en esta fecha o después = nuevo (para ese periodo)."""
    return periodo.hasta - timedelta(days=DIAS_PARA_DEJAR_DE_SER_NUEVO - 1)


def es_nuevo(fecha_registro: date, periodo: Periodo) -> bool:
    return fecha_registro >= registrados_desde_para_ser_nuevos(periodo)


def limite_valido(texto) -> int:
    """Cuántos productos pedir. Lo raro o fuera de rango se acomoda, no truena."""
    try:
        limite = int(texto)
    except (TypeError, ValueError):
        return LIMITE_POR_DEFECTO
    return max(1, min(limite, LIMITE_MAXIMO))
