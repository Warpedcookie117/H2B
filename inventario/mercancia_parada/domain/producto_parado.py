"""Entidades de lectura: un producto parado y dónde están sus piezas."""
from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass(frozen=True)
class Existencia:
    ubicacion_id: int
    ubicacion_nombre: str
    tipo: str          # piso | bodega | global
    piezas: int


@dataclass(frozen=True)
class ProductoParado:
    id: int
    nombre: str
    codigo_barras: str
    categoria: str
    duena: str
    foto: str           # URL ya transformada (catálogo cerrado de Cloudinary)
    foto_mini: str
    fecha_registro: datetime
    ultima_venta: datetime | None
    existencias: tuple[Existencia, ...] = field(default_factory=tuple)

    @property
    def piezas(self) -> int:
        return sum(e.piezas for e in self.existencias)

    def dias_registrado(self, hoy: date) -> int:
        return (hoy - self.fecha_registro.date()).days


@dataclass(frozen=True)
class Ubicacion:
    id: int
    nombre: str
    tipo: str


@dataclass(frozen=True)
class Pagina:
    productos: tuple[ProductoParado, ...]
    total_productos: int     # todos los que cumplen, no solo los de esta página
    total_piezas: int
