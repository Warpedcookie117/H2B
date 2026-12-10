"""Filtro por tipo de producto contra la base de datos de tests."""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from inventario.models import Atributo, Categoria, Inventario, Producto, ValorAtributo
from ventas.tests.base import VentasBaseTestCase

URL = "inventario:api_mercancia_parada"


class FiltroTipoTest(VentasBaseTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.halloween = Categoria.objects.create(nombre="Halloween")
        cls.calabazas = Categoria.objects.create(nombre="Calabazas", padre=cls.halloween)
        cls.disfraces = Categoria.objects.create(nombre="Disfraces", padre=cls.halloween)
        cls.navidad = Categoria.objects.create(nombre="Navidad")
        cls.esferas = Categoria.objects.create(nombre="Esferas", padre=cls.navidad)
        cls.color = Atributo.objects.create(nombre="Color", categoria=cls.calabazas)
        cls.tamano = Atributo.objects.create(nombre="Tamaño", categoria=cls.calabazas)   # nadie lo llenó

        def producto(nombre, piezas, padre=None, sub=None, color=None):
            p = Producto.objects.create(nombre=nombre, precio_mayoreo=10, precio_menudeo=10, dueño=cls.rosa,
                                        categoria_padre=padre, categoria=sub)
            Producto.objects.filter(pk=p.pk).update(fecha_registro=timezone.localtime() - timedelta(days=200))
            Inventario.objects.create(producto=p, ubicacion=cls.piso, cantidad_actual=piezas)
            if color is not None:
                ValorAtributo.objects.create(producto=p, atributo=cls.color, valor=color)
            return p

        producto("Calabaza naranja", 90, cls.halloween, cls.calabazas, color="Naranja")
        producto("Calabaza negra", 80, cls.halloween, cls.calabazas, color=" negro ")
        producto("Calabaza negra grande", 70, cls.halloween, cls.calabazas, color="NEGRO")
        # Sin categoria_padre guardada: cuelga de Halloween por su subcategoría.
        producto("Disfraz bruja", 60, None, cls.disfraces)
        producto("Esfera roja", 50, cls.navidad, cls.esferas)
        producto("Sin categoria", 40)

    def nombres(self, empleado=None, **params):
        self.login(empleado or self.rosa)
        r = self.client.get(reverse(URL), params)
        self.assertEqual(r.status_code, 200, r.content)
        return [p["nombre"] for p in r.json()["productos"]]

    def test_ver_solo_una_categoria(self):
        self.assertEqual(self.nombres(categoria=self.halloween.id),
                         ["Calabaza naranja", "Calabaza negra", "Calabaza negra grande", "Disfraz bruja"])

    def test_esconder_una_categoria_deja_lo_demas(self):
        # Los productos sin categoría no se pierden al esconder.
        self.assertEqual(self.nombres(categoria=self.halloween.id, modo="esconder"),
                         ["Esfera roja", "Sin categoria"])

    def test_subcategoria(self):
        self.assertEqual(self.nombres(categoria=self.halloween.id, subcategoria=self.disfraces.id),
                         ["Disfraz bruja"])
        self.assertNotIn("Disfraz bruja",
                         self.nombres(categoria=self.halloween.id, subcategoria=self.disfraces.id, modo="esconder"))

    def test_atributo_sin_importar_mayusculas_ni_espacios(self):
        params = dict(categoria=self.halloween.id, subcategoria=self.calabazas.id,
                      atributo=self.color.id, valor="Negro")
        self.assertEqual(self.nombres(**params), ["Calabaza negra", "Calabaza negra grande"])
        self.assertEqual(self.nombres(**params, modo="esconder"),
                         ["Calabaza naranja", "Disfraz bruja", "Esfera roja", "Sin categoria"])

    def test_totales_respetan_el_filtro(self):
        self.login(self.rosa)
        datos = self.client.get(reverse(URL), {"categoria": self.navidad.id}).json()
        self.assertEqual((datos["total_productos"], datos["total_piezas"]), (1, 50))
        self.assertEqual(datos["tipo"], {"categoria": self.navidad.id, "subcategoria": None,
                                         "atributo": None, "valor": "", "modo": "solo"})

    def test_categorias(self):
        self.login(self.rosa)
        datos = self.client.get(reverse("inventario:api_mercancia_parada_categorias")).json()
        halloween = next(c for c in datos["categorias"] if c["id"] == self.halloween.id)
        self.assertEqual([s["nombre"] for s in halloween["subcategorias"]], ["Calabazas", "Disfraces"])
        self.assertNotIn(self.calabazas.id, [c["id"] for c in datos["categorias"]])

    def test_atributos_con_valores_sin_repetir(self):
        self.login(self.rosa)
        url = reverse("inventario:api_mercancia_parada_atributos")
        datos = self.client.get(url, {"subcategoria": self.calabazas.id}).json()
        self.assertEqual(datos["atributos"], [{"id": self.color.id, "nombre": "Color", "valores": ["Naranja", "negro"]}])
        self.assertEqual(self.client.get(url, {"subcategoria": "x"}).json(), {"atributos": []})

    def test_catalogo_solo_duenas(self):
        self.login(self.cajero)
        self.assertEqual(self.client.get(reverse("inventario:api_mercancia_parada_categorias")).status_code, 403)
        self.assertEqual(self.client.get(reverse("inventario:api_mercancia_parada_atributos"),
                                         {"subcategoria": self.calabazas.id}).status_code, 403)
