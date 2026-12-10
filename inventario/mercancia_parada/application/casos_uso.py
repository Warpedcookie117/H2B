"""Casos de uso de mercancía parada. Reciben sus puertos en el constructor."""
from dataclasses import dataclass
from datetime import date

from inventario.mercancia_parada.application.puertos import (
    Catalogo,
    Consulta,
    InventarioParado,
    Ubicaciones,
)
from inventario.mercancia_parada.domain.catalogo import Atributo, Categoria
from inventario.mercancia_parada.domain.periodo import Periodo
from inventario.mercancia_parada.domain.permisos import Actor, exigir_duena
from inventario.mercancia_parada.domain.producto_parado import Pagina, Ubicacion
from inventario.mercancia_parada.domain.reglas import (
    Alcance,
    limite_valido,
    registrados_desde_para_ser_nuevos,
)
from inventario.mercancia_parada.domain.tipo_producto import TODOS, TipoProducto


@dataclass(frozen=True)
class Resultado:
    pagina: Pagina
    periodo: Periodo
    alcance: Alcance
    incluir_nuevos: bool
    limite: int
    hoy: date
    ubicaciones: tuple[Ubicacion, ...]
    tipo: TipoProducto = TODOS


class ListarMercanciaParada:
    """
    Lo que una dueña tiene parado: piezas en existencia de productos que no
    vendieron nada en el periodo. Valida el periodo, resuelve el alcance y
    la regla de productos nuevos, y le pide la lista al repositorio.
    """

    def __init__(self, inventario: InventarioParado, ubicaciones: Ubicaciones):
        self.inventario = inventario
        self.ubicaciones = ubicaciones

    def __call__(self, actor: Actor | None, hoy: date, desde=None, hasta=None,
                 alcance=None, incluir_nuevos=False, limite=None,
                 tipo: TipoProducto = TODOS) -> Resultado:
        exigir_duena(actor)
        periodo = Periodo.desde_texto(desde, hasta, hoy)
        alcance = Alcance.desde_texto(alcance)
        limite = limite_valido(limite)

        consulta = Consulta(
            periodo=periodo,
            limite=limite,
            duena_id=actor.id if alcance is Alcance.MIOS else None,
            nuevos_desde=None if incluir_nuevos else registrados_desde_para_ser_nuevos(periodo),
            tipo=tipo,
        )
        return Resultado(
            pagina=self.inventario.buscar(consulta),
            periodo=periodo,
            alcance=alcance,
            incluir_nuevos=bool(incluir_nuevos),
            limite=limite,
            hoy=hoy,
            ubicaciones=tuple(self.ubicaciones.activas()),
            tipo=tipo,
        )


class ListarCategorias:
    """Las categorías y subcategorías para el filtro por tipo de producto."""

    def __init__(self, catalogo: Catalogo):
        self.catalogo = catalogo

    def __call__(self, actor: Actor | None) -> list[Categoria]:
        exigir_duena(actor)
        return self.catalogo.categorias()


class ListarAtributos:
    """Los atributos (con sus valores) de una subcategoría, al elegirla."""

    def __init__(self, catalogo: Catalogo):
        self.catalogo = catalogo

    def __call__(self, actor: Actor | None, subcategoria) -> list[Atributo]:
        exigir_duena(actor)
        try:
            subcategoria_id = int(subcategoria)
        except (TypeError, ValueError):
            return []
        return self.catalogo.atributos(subcategoria_id) if subcategoria_id > 0 else []
