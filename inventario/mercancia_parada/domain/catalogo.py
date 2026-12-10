"""Las categorías, subcategorías y atributos que se pueden elegir en el filtro."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Subcategoria:
    id: int
    nombre: str


@dataclass(frozen=True)
class Categoria:
    id: int
    nombre: str
    subcategorias: tuple[Subcategoria, ...] = ()


@dataclass(frozen=True)
class Atributo:
    """Un atributo de una subcategoría con los valores que tienen sus productos."""
    id: int
    nombre: str
    valores: tuple[str, ...] = ()
