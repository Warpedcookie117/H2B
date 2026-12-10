"""
Raíz de composición: aquí, y solo aquí, se junta el caso de uso con los
repositorios de Django. api.py pide su caso de uso a este módulo; los tests
de casos de uso lo arman con repositorios en memoria.
"""
from inventario.mercancia_parada.application.casos_uso import (
    ListarAtributos,
    ListarCategorias,
    ListarMercanciaParada,
)
from inventario.mercancia_parada.infrastructure.repositorio import (
    CatalogoDjango,
    InventarioParadoDjango,
    UbicacionesDjango,
)


def listar_mercancia_parada():
    return ListarMercanciaParada(InventarioParadoDjango(), UbicacionesDjango())


def listar_categorias():
    return ListarCategorias(CatalogoDjango())


def listar_atributos():
    return ListarAtributos(CatalogoDjango())
