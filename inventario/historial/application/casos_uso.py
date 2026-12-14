"""Casos de uso del historial. Reciben sus puertos en el constructor."""
from dataclasses import dataclass, field

from inventario.historial.application.puertos import RegistroDeMovimientos
from inventario.historial.domain.errores import ProductoNoExiste
from inventario.historial.domain.movimiento import Clase, Evento, armar_eventos

# El producto con más movimientos tiene ~1,100 (dic-2026); con 5,000 hay
# historial completo para años y la petición sigue siendo una sola consulta.
MAXIMO_MOVIMIENTOS = 5000
POR_PAGINA = 20
POR_PAGINA_MAXIMO = 100


def _entero(texto) -> int | None:
    try:
        valor = int(texto)
    except (TypeError, ValueError):
        return None
    return valor if valor > 0 else None


@dataclass(frozen=True)
class PaginaHistorial:
    eventos: tuple[Evento, ...]
    total: int                      # cuántos hay con ese filtro
    hay_mas: bool
    completo: bool                  # False si hay movimientos más viejos que no cupieron
    conteos: dict = field(default_factory=dict)   # cuántos hay de cada clase (y "todas")
    clase: Clase | None = None


class VerHistorial:
    """El historial de un producto, de lo más nuevo a lo más viejo, por páginas."""

    def __init__(self, registro: RegistroDeMovimientos):
        self.registro = registro

    def __call__(self, producto_id, clase=None, antes=None, limite=None) -> PaginaHistorial:
        producto_id = _entero(producto_id)
        if producto_id is None or not self.registro.existe(producto_id):
            raise ProductoNoExiste("Ese producto ya no existe.")

        movimientos = self.registro.movimientos(producto_id, MAXIMO_MOVIMIENTOS)
        completo = len(movimientos) < MAXIMO_MOVIMIENTOS
        eventos = armar_eventos(movimientos, self.registro.existencias(producto_id), completo=completo)

        conteos = {"todas": len(eventos)}
        for c in Clase:
            conteos[c.value] = sum(1 for e in eventos if e.clase is c)

        clase = Clase.desde_texto(clase)
        if clase is not None:
            eventos = [e for e in eventos if e.clase is clase]
        total = len(eventos)

        antes = _entero(antes)
        if antes is not None:
            eventos = [e for e in eventos if e.id < antes]

        limite = min(_entero(limite) or POR_PAGINA, POR_PAGINA_MAXIMO)
        return PaginaHistorial(
            eventos=tuple(eventos[:limite]),
            total=total,
            hay_mas=len(eventos) > limite,
            completo=completo,
            conteos=conteos,
            clase=clase,
        )
