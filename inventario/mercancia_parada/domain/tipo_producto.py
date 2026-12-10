"""
Filtro por tipo de producto: una categoría, una de sus subcategorías y,
dentro de la subcategoría, un valor de atributo (ej. Color: Rojo).

Sirve para dos cosas:
  - VER SOLO ese tipo: "¿qué de Navidad no se está vendiendo?".
  - ESCONDER ese tipo: "en diciembre no me enseñes Halloween, ya sé que no
    es temporada". Lo demás sí sale.

Las tres partes se suman (Y): Navidad › Esferas › Color: Rojo son las
esferas rojas de Navidad. Cada parte es opcional; sin ninguna no se filtra.
"""
from dataclasses import dataclass
from enum import Enum


class Modo(str, Enum):
    SOLO = "solo"
    ESCONDER = "esconder"

    @classmethod
    def desde_texto(cls, texto: str | None) -> "Modo":
        return cls.ESCONDER if (texto or "").strip() == cls.ESCONDER.value else cls.SOLO


def _id(texto) -> int | None:
    try:
        valor = int(texto)
    except (TypeError, ValueError):
        return None
    return valor if valor > 0 else None


def normalizar_valor(valor: str | None) -> str:
    """Cómo se comparan los valores de atributo: sin espacios de más y sin
    importar mayúsculas ("Rojo", " rojo" y "ROJO" son el mismo)."""
    return " ".join((valor or "").split()).lower()


def valores_unicos(valores) -> tuple[str, ...]:
    """Valores de un atributo para elegir: uno por cada valor normalizado
    (se queda la primera forma escrita), en orden alfabético."""
    vistos: dict[str, str] = {}
    for v in valores:
        limpio = " ".join((v or "").split())
        clave = limpio.lower()
        if clave and clave not in vistos:
            vistos[clave] = limpio
    return tuple(sorted(vistos.values(), key=str.lower))


@dataclass(frozen=True)
class TipoProducto:
    categoria_id: int | None = None
    subcategoria_id: int | None = None
    atributo_id: int | None = None
    valor: str = ""                 # ya normalizado
    modo: Modo = Modo.SOLO

    @property
    def activo(self) -> bool:
        return bool(self.categoria_id or self.subcategoria_id or self.atributo_id)

    @classmethod
    def desde_texto(cls, categoria=None, subcategoria=None, atributo=None,
                    valor=None, modo=None) -> "TipoProducto":
        """Lo que llega por la URL. Lo raro se ignora en vez de tronar."""
        atributo_id = _id(atributo)
        valor = normalizar_valor(valor)
        if not atributo_id or not valor:   # atributo sin valor (o al revés) no filtra
            atributo_id, valor = None, ""
        return cls(
            categoria_id=_id(categoria),
            subcategoria_id=_id(subcategoria),
            atributo_id=atributo_id,
            valor=valor,
            modo=Modo.desde_texto(modo),
        )


TODOS = TipoProducto()
