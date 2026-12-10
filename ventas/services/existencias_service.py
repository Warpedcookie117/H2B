"""
Dónde hay piezas de un producto, visto desde el POS de una sucursal.

Lo usa el POS cuando a la cuenta ya no le alcanzan las piezas de piso y de
bodega: primero para confirmar con datos frescos (el stock de bodega en la
pantalla es el de cuando se abrió el POS) y luego para ofrecer "Traer de
otra ubicación" con lo que hay en cada una.
"""
from inventario.models import Inventario, Producto, Ubicacion
from inventario.templatetags.cloudinary_helpers import foto_card


class SinPiso(Exception):
    """La sucursal no tiene Piso: el POS no puede operar."""


def existencias_para_pos(producto_id, sucursal_id):
    producto = Producto.objects.only("id", "nombre", "foto_url").get(pk=producto_id, activo=True)

    internas = {
        u.tipo: u
        for u in Ubicacion.objects.filter(sucursal_id=sucursal_id, tipo__in=["piso", "bodega"])
    }
    piso = internas.get("piso")
    if piso is None:
        raise SinPiso()
    bodega = internas.get("bodega")

    por_ubicacion = {
        inv.ubicacion_id: inv
        for inv in Inventario.objects
        .filter(producto=producto, ubicacion__activa=True)
        .select_related("ubicacion")
    }

    def piezas(ubicacion):
        inv = por_ubicacion.get(ubicacion.id) if ubicacion else None
        return inv.cantidad_actual if inv else 0

    internas_ids = {piso.id, bodega.id if bodega else None}
    otras = sorted(
        (
            {"id": inv.ubicacion_id, "nombre": inv.ubicacion.nombre, "tipo": inv.ubicacion.tipo,
             "piezas": inv.cantidad_actual}
            for inv in por_ubicacion.values()
            if inv.ubicacion_id not in internas_ids and inv.cantidad_actual > 0
        ),
        key=lambda o: (-o["piezas"], o["nombre"]),
    )

    try:
        foto = foto_card(producto.foto_url)
    except Exception:
        foto = ""

    return {
        "producto": {"id": producto.id, "nombre": producto.nombre, "foto": foto},
        "piso": {"id": piso.id, "nombre": piso.nombre, "piezas": piezas(piso)},
        "bodega": {"id": bodega.id, "nombre": bodega.nombre, "piezas": piezas(bodega)} if bodega else None,
        "otras": otras,
    }
