"""
Repositorio de Django del historial: traduce MovimientoInventario a
movimientos del dominio. Son 3 consultas por petición (existe, movimientos
con sus lugares y quién, y las piezas de hoy), sin importar el producto.
"""
from inventario.historial.domain.movimiento import Lugar, Movimiento
from inventario.models import Inventario, MovimientoInventario, Producto


def _nombre_de(empleado) -> str:
    if empleado is None:
        return ""
    user = empleado.user
    return (user.first_name or "").strip() or user.username


def _lugar(ubicacion) -> Lugar | None:
    return Lugar(id=ubicacion.id, nombre=ubicacion.nombre) if ubicacion else None


class RegistroDjango:

    def existe(self, producto_id):
        return Producto.objects.filter(id=producto_id).exists()

    def movimientos(self, producto_id, maximo):
        filas = (
            MovimientoInventario.objects
            .filter(producto_id=producto_id)
            .select_related("origen", "destino", "realizado_por__user")
            .order_by("-id")[:maximo]
        )
        return [
            Movimiento(
                id=m.id,
                fecha=m.fecha,
                tipo=m.tipo,
                motivo=m.motivo or "",
                cantidad=m.cantidad,
                origen=_lugar(m.origen),
                destino=_lugar(m.destino),
                quien=_nombre_de(m.realizado_por),
                transferencia_id=m.transferencia_id,
            )
            for m in filas
        ]

    def existencias(self, producto_id):
        return dict(
            Inventario.objects
            .filter(producto_id=producto_id)
            .values_list("ubicacion_id", "cantidad_actual")
        )
