"""Filtro por tipo de producto: dominio y casos de uso, sin base de datos."""
from datetime import date

from django.test import SimpleTestCase

from inventario.mercancia_parada.application.casos_uso import (
    ListarAtributos,
    ListarCategorias,
    ListarMercanciaParada,
)
from inventario.mercancia_parada.domain.catalogo import Atributo, Categoria
from inventario.mercancia_parada.domain.errores import SinPermiso
from inventario.mercancia_parada.domain.permisos import Actor
from inventario.mercancia_parada.domain.producto_parado import Pagina
from inventario.mercancia_parada.domain.tipo_producto import (
    TODOS,
    Modo,
    TipoProducto,
    normalizar_valor,
    valores_unicos,
)

HOY = date(2026, 12, 9)
DUENA = Actor(7, "dueño")
CAJERA = Actor(3, "cajero")


class TipoProductoTest(SimpleTestCase):

    def test_sin_nada_no_filtra(self):
        self.assertFalse(TipoProducto.desde_texto().activo)
        self.assertFalse(TODOS.activo)

    def test_lee_los_ids(self):
        t = TipoProducto.desde_texto(categoria="4", subcategoria="9", atributo="2", valor=" Rojo ", modo="esconder")
        self.assertEqual((t.categoria_id, t.subcategoria_id, t.atributo_id, t.valor), (4, 9, 2, "rojo"))
        self.assertIs(t.modo, Modo.ESCONDER)
        self.assertTrue(t.activo)

    def test_lo_raro_se_ignora(self):
        t = TipoProducto.desde_texto(categoria="abc", subcategoria="-3", modo="otro")
        self.assertFalse(t.activo)
        self.assertIs(t.modo, Modo.SOLO)

    def test_atributo_sin_valor_no_filtra(self):
        self.assertIsNone(TipoProducto.desde_texto(atributo="2", valor="  ").atributo_id)
        self.assertIsNone(TipoProducto.desde_texto(valor="Rojo").atributo_id)

    def test_valores_normalizados(self):
        self.assertEqual(normalizar_valor("  Rojo   claro "), "rojo claro")
        self.assertEqual(valores_unicos(["rojo", "Azul", " Rojo", "", None, "ROJO"]), ("Azul", "rojo"))


class CatalogoEnMemoria:
    def __init__(self):
        self.pedidos = []

    def categorias(self):
        return [Categoria(1, "Halloween")]

    def atributos(self, subcategoria_id):
        self.pedidos.append(subcategoria_id)
        return [Atributo(5, "Color", ("Negro",))]


class InventarioEnMemoria:
    def __init__(self):
        self.consultas = []

    def buscar(self, consulta):
        self.consultas.append(consulta)
        return Pagina(productos=(), total_productos=0, total_piezas=0)


class UbicacionesEnMemoria:
    def activas(self):
        return []


class CasosDeUsoTipoTest(SimpleTestCase):

    def test_el_tipo_llega_al_repositorio(self):
        inventario = InventarioEnMemoria()
        tipo = TipoProducto.desde_texto(categoria="1", modo="esconder")
        r = ListarMercanciaParada(inventario, UbicacionesEnMemoria())(DUENA, HOY, tipo=tipo)
        self.assertEqual(inventario.consultas[0].tipo, tipo)
        self.assertEqual(r.tipo, tipo)

    def test_sin_tipo_es_todos(self):
        inventario = InventarioEnMemoria()
        ListarMercanciaParada(inventario, UbicacionesEnMemoria())(DUENA, HOY)
        self.assertIs(inventario.consultas[0].tipo, TODOS)

    def test_catalogo_solo_duenas(self):
        catalogo = CatalogoEnMemoria()
        self.assertEqual(ListarCategorias(catalogo)(DUENA)[0].nombre, "Halloween")
        with self.assertRaises(SinPermiso):
            ListarCategorias(catalogo)(CAJERA)
        with self.assertRaises(SinPermiso):
            ListarAtributos(catalogo)(CAJERA, "3")
        self.assertEqual(catalogo.pedidos, [])

    def test_atributos_con_subcategoria_rara(self):
        catalogo = CatalogoEnMemoria()
        self.assertEqual(ListarAtributos(catalogo)(DUENA, "x"), [])
        self.assertEqual(ListarAtributos(catalogo)(DUENA, "0"), [])
        self.assertEqual(ListarAtributos(catalogo)(DUENA, "3")[0].nombre, "Color")
        self.assertEqual(catalogo.pedidos, [3])
