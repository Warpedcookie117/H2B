"""Lo que el caso de uso necesita del mundo de afuera."""
from typing import Protocol

from inventario.historial.domain.movimiento import Movimiento


class RegistroDeMovimientos(Protocol):

    def existe(self, producto_id: int) -> bool: ...

    def movimientos(self, producto_id: int, maximo: int) -> list[Movimiento]:
        """Los `maximo` movimientos más recientes, de lo más nuevo a lo más viejo."""
        ...

    def existencias(self, producto_id: int) -> dict[int, int]:
        """Piezas de hoy por id de lugar."""
        ...
