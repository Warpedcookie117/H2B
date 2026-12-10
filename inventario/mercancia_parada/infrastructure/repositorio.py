"""
Repositorios de Django para mercancía parada: cumplen los puertos de
application/puertos.py y traducen los modelos a entidades del dominio.
Aquí sí se sabe de la base de datos; en el caso de uso no.

Costo (pensado para no repetir el 504 de jul-2026): son 4 consultas por
petición sin importar cuántos productos salgan — la lista con su suma de
piezas, la página, sus existencias y su última venta (+1 si se filtra por
un atributo).
"""
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.db.models import Max, Q, Sum
from django.db.models.functions import Coalesce
from django.utils.timezone import make_aware

from inventario.mercancia_parada.application.puertos import Consulta
from inventario.mercancia_parada.domain.catalogo import Atributo, Categoria, Subcategoria
from inventario.mercancia_parada.domain.producto_parado import (
    Existencia,
    Pagina,
    ProductoParado,
    Ubicacion,
)
from inventario.mercancia_parada.domain.tipo_producto import (
    Modo,
    TipoProducto,
    normalizar_valor,
    valores_unicos,
)
from inventario.models import Atributo as AtributoModelo
from inventario.models import Categoria as CategoriaModelo
from inventario.models import Inventario, Producto, ValorAtributo
from inventario.models import Ubicacion as UbicacionModelo
from inventario.templatetags.cloudinary_helpers import foto_card, foto_mini
from ventas.models import VentaDetalle, piezas_vendidas

# Piso primero: es lo que la dueña ve en la tienda; luego bodega y almacenes.
_ORDEN_TIPO = {"piso": 0, "bodega": 1, "global": 2}


def _inicio_del_dia(dia: date) -> datetime:
    """00:00 hora de Monterrey de ese día (TIME_ZONE del proyecto)."""
    return make_aware(datetime.combine(dia, time.min))


def _nombre_duena(producto) -> str:
    emp = producto.dueño
    if emp is None:
        return ""
    return (emp.user.first_name or "").strip() or emp.user.username


def _nombre_categoria(producto) -> str:
    if producto.categoria_id:
        return producto.categoria.nombre
    if producto.categoria_padre_id:
        return producto.categoria_padre.nombre
    return ""


def _foto(fn, field) -> str:
    try:
        return fn(field)
    except Exception:
        return ""


def _q_tipo(tipo: TipoProducto) -> Q:
    """Los productos de ese tipo (categoría Y subcategoría Y atributo)."""
    q = Q()
    if tipo.categoria_id:
        # La categoría padre puede venir guardada en el producto o colgar
        # de su subcategoría; cualquiera de las dos cuenta.
        q &= (
            Q(categoria_padre_id=tipo.categoria_id)
            | Q(categoria__padre_id=tipo.categoria_id)
            | Q(categoria_id=tipo.categoria_id)
        )
    if tipo.subcategoria_id:
        q &= Q(categoria_id=tipo.subcategoria_id)
    if tipo.atributo_id:
        # El valor se compara normalizado (ver domain/tipo_producto.py), igual
        # que como se ofrece en el filtro; por eso se compara aquí y no en SQL.
        ids = [
            producto_id
            for producto_id, valor in ValorAtributo.objects
            .filter(atributo_id=tipo.atributo_id)
            .values_list("producto_id", "valor")
            if normalizar_valor(valor) == tipo.valor
        ]
        q &= Q(id__in=ids)
    return q


class InventarioParadoDjango:

    def buscar(self, consulta: Consulta) -> Pagina:
        inicio = _inicio_del_dia(consulta.periodo.desde)
        fin = _inicio_del_dia(consulta.periodo.hasta + timedelta(days=1))

        productos = self._parados(consulta, inicio, fin)

        # Totales de todo lo que cumple (la página puede ser más chica).
        piezas_de_todos = list(productos.values_list("piezas", flat=True))

        filas = list(
            productos
            .select_related("categoria", "categoria_padre", "dueño__user")
            .order_by("-piezas", "nombre", "id")[: consulta.limite]
        )
        ids = [p.id for p in filas]
        existencias = self._existencias(ids)
        ultimas = self._ultimas_ventas(ids)

        return Pagina(
            productos=tuple(
                ProductoParado(
                    id=p.id,
                    nombre=p.nombre,
                    codigo_barras=p.codigo_barras or "",
                    categoria=_nombre_categoria(p),
                    duena=_nombre_duena(p),
                    foto=_foto(foto_card, p.foto_url),
                    foto_mini=_foto(foto_mini, p.foto_url),
                    fecha_registro=p.fecha_registro,
                    ultima_venta=ultimas.get(p.id),
                    existencias=tuple(existencias.get(p.id, ())),
                )
                for p in filas
            ),
            total_productos=len(piezas_de_todos),
            total_piezas=sum(piezas_de_todos),
        )

    # ------------------------------------------------------------------

    def _parados(self, consulta, inicio, fin):
        vendieron = (
            VentaDetalle.objects
            .filter(producto__isnull=False, venta__fecha__gte=inicio, venta__fecha__lt=fin)
            .order_by()
            .values("producto_id")
            .annotate(piezas=piezas_vendidas())
            .filter(piezas__gt=0)          # las devoluciones restan
            .values("producto_id")
        )

        productos = (
            Producto.objects
            .filter(activo=True, fecha_registro__lt=fin)   # los de después del periodo no existían
            .exclude(id__in=vendieron)
            .annotate(piezas=Coalesce(
                Sum("inventarios__cantidad_actual", filter=Q(inventarios__ubicacion__activa=True)),
                0,
            ))
            .filter(piezas__gt=0)
        )
        if consulta.duena_id is not None:
            productos = productos.filter(dueño_id=consulta.duena_id)
        if consulta.nuevos_desde is not None:
            productos = productos.filter(fecha_registro__lt=_inicio_del_dia(consulta.nuevos_desde))
        if consulta.tipo.activo:
            # Por id y no con exclude(Q(...)) directo: así un producto sin
            # categoría no se pierde por los NULL al esconder un tipo.
            del_tipo = Producto.objects.filter(_q_tipo(consulta.tipo)).values("id")
            if consulta.tipo.modo is Modo.ESCONDER:
                productos = productos.exclude(id__in=del_tipo)
            else:
                productos = productos.filter(id__in=del_tipo)
        return productos

    def _existencias(self, ids):
        por_producto = defaultdict(list)
        if not ids:
            return por_producto
        filas = (
            Inventario.objects
            .filter(producto_id__in=ids, cantidad_actual__gt=0, ubicacion__activa=True)
            .select_related("ubicacion")
        )
        for inv in filas:
            u = inv.ubicacion
            por_producto[inv.producto_id].append(
                Existencia(ubicacion_id=u.id, ubicacion_nombre=u.nombre, tipo=u.tipo, piezas=inv.cantidad_actual)
            )
        for lista in por_producto.values():
            lista.sort(key=lambda e: (_ORDEN_TIPO.get(e.tipo, 9), e.ubicacion_nombre))
        return por_producto

    def _ultimas_ventas(self, ids):
        """Fecha de la última venta de cada producto, de cuando sea (no solo del periodo)."""
        if not ids:
            return {}
        return dict(
            VentaDetalle.objects
            .filter(producto_id__in=ids, devuelve__isnull=True, cantidad__gt=0)
            .order_by()
            .values("producto_id")
            .annotate(ultima=Max("venta__fecha"))
            .values_list("producto_id", "ultima")
        )


class UbicacionesDjango:

    def activas(self):
        ubicaciones = [
            Ubicacion(id=u.id, nombre=u.nombre, tipo=u.tipo)
            for u in UbicacionModelo.objects.filter(activa=True)
        ]
        ubicaciones.sort(key=lambda u: (_ORDEN_TIPO.get(u.tipo, 9), u.nombre))
        return ubicaciones


class CatalogoDjango:

    def categorias(self):
        subcategorias = defaultdict(list)
        for s in CategoriaModelo.objects.filter(padre__isnull=False).order_by("nombre"):
            subcategorias[s.padre_id].append(Subcategoria(id=s.id, nombre=s.nombre))
        return [
            Categoria(id=c.id, nombre=c.nombre, subcategorias=tuple(subcategorias[c.id]))
            for c in CategoriaModelo.objects.filter(padre__isnull=True).order_by("nombre")
        ]

    def atributos(self, subcategoria_id):
        valores = defaultdict(list)
        filas = (
            ValorAtributo.objects
            .filter(atributo__categoria_id=subcategoria_id, producto__activo=True)
            .values_list("atributo_id", "valor")
        )
        for atributo_id, valor in filas:
            valores[atributo_id].append(valor)
        atributos = []
        for a in AtributoModelo.objects.filter(categoria_id=subcategoria_id).order_by("nombre"):
            unicos = valores_unicos(valores[a.id])
            if unicos:   # un atributo que nadie llenó no sirve para filtrar
                atributos.append(Atributo(id=a.id, nombre=a.nombre, valores=unicos))
        return atributos
