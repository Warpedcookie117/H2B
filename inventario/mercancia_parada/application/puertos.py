"""
Puertos: lo que el caso de uso necesita del mundo de afuera. El repositorio
de Django (infrastructure/repositorio.py) los cumple; los tests, en memoria.

La Consulta ya trae las reglas resueltas (fechas de corte, dueña): el
repositorio solo filtra, no decide qué es "nuevo" ni quién ve qué.
"""
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from inventario.mercancia_parada.domain.catalogo import Atributo, Categoria
from inventario.mercancia_parada.domain.periodo import Periodo
from inventario.mercancia_parada.domain.producto_parado import Pagina, Ubicacion
from inventario.mercancia_parada.domain.tipo_producto import TODOS, TipoProducto


@dataclass(frozen=True)
class Consulta:
    periodo: Periodo
    limite: int
    duena_id: int | None = None        # None = toda la tienda
    nuevos_desde: date | None = None    # registrados en esta fecha o después quedan fuera; None = se incluyen
    tipo: TipoProducto = TODOS          # ver solo / esconder una categoría, subcategoría o atributo


class InventarioParado(Protocol):
    def buscar(self, consulta: Consulta) -> Pagina:
        """
        Productos activos, con piezas en ubicaciones activas, registrados a
        más tardar el último día del periodo y que no vendieron ni una pieza
        en el periodo (las devoluciones restan). De más piezas a menos.
        """
        ...


class Ubicaciones(Protocol):
    def activas(self) -> list[Ubicacion]: ...


class Catalogo(Protocol):
    def categorias(self) -> list[Categoria]:
        """Categorías padre con sus subcategorías, por nombre."""
        ...

    def atributos(self, subcategoria_id: int) -> list[Atributo]:
        """Atributos de la subcategoría que algún producto activo tiene llenos."""
        ...
