"""
Cambios con ticket y devolución de dinero (POS). Única fuente del saldo
que vale lo que regresa el cliente: el navegador solo manda qué renglones
y cuántas piezas.

Saldo de un renglón: lo que realmente se pagó por él. factor del ticket =
(total - Σ sus devoluciones) / Σ subtotales de lo que se cobró (normales y
servicios, sin regalos ni devoluciones); pagado = subtotal × factor a
centavos. Cada pieza vale pagado / vendidas y la última se lleva el resto,
así que regresar todo da EXACTO lo pagado. Regalos: $0.

Lo que regresa queda como renglón de devolución en la venta nueva
(cantidad y subtotal negativos, devuelve = el renglón original) y las
piezas vuelven al Piso de la sucursal donde se hace el cambio.
"""
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from inventario.models import PiezaPorRevisar
from inventario.services.inventario_service import InventarioService
from inventario.templatetags.cloudinary_helpers import foto_mini
from ventas.models import Venta, VentaDetalle

CENT = Decimal("0.01")
CERO = Decimal("0.00")


def _dec(valor):
    if valor is None:
        return CERO
    if not isinstance(valor, Decimal):
        valor = Decimal(str(valor))
    return valor.quantize(CENT, rounding=ROUND_HALF_UP)


def tipo_de_renglon(item):
    """'normal' | 'regalo' | 'servicio' (servicios y "Prod. sin registro")."""
    snap = item.atributos_snapshot
    tipo = snap.get("tipo") if isinstance(snap, dict) else None
    return tipo if tipo in ("regalo", "servicio") else "normal"


def _factor(venta, detalles):
    """(numerador, divisor) del factor del ticket; (1, 1) si no hay nada cobrado."""
    devuelto = sum((_dec(d.subtotal) for d in detalles if d.devuelve_id is not None), CERO)
    cobrado = sum((_dec(d.subtotal) for d in detalles
                   if d.devuelve_id is None and tipo_de_renglon(d) != "regalo" and d.subtotal > 0), CERO)
    if cobrado == 0:
        return Decimal(1), Decimal(1)
    return _dec(venta.total) - devuelto, cobrado


class _Estado:
    """Cuánto se vendió, cuánto ya regresó y cuánto vale lo que falta de un renglón."""

    def __init__(self, item, factor, devueltas, acreditado):
        self.item = item
        self.tipo = tipo_de_renglon(item)
        self.vendidas = item.cantidad
        self.devueltas = devueltas
        self.disponibles = self.vendidas - devueltas
        num, den = factor
        if self.tipo == "regalo":
            self.pagado = CERO
        else:
            self.pagado = (_dec(item.subtotal) * num / den).quantize(CENT, rounding=ROUND_HALF_UP)
        self.resto = self.pagado - acreditado

    def saldo(self, k):
        """Lo que valen k piezas de las que quedan; la última se lleva el resto."""
        if self.tipo == "regalo":
            return CERO
        if k == self.disponibles:
            return self.resto
        parte = (self.pagado * k / self.vendidas).quantize(CENT, rounding=ROUND_HALF_UP)
        return min(self.resto, parte)

    @property
    def precio_pieza(self):
        if not self.vendidas:
            return CERO
        return (self.pagado / self.vendidas).quantize(CENT, rounding=ROUND_HALF_UP)


def _estados(venta, bloquear=False):
    """
    {detalle_id: _Estado} de los renglones que se pueden regresar (todos
    menos los de devolución). bloquear: select_for_update de los renglones
    del ticket para que dos cambios a la vez no regresen la misma pieza.
    """
    qs = VentaDetalle.objects.filter(venta=venta).select_related("producto__dueño__user", "duena__user").order_by("id")
    if bloquear:
        qs = qs.select_for_update(of=("self",))
    detalles = list(qs)
    factor = _factor(venta, detalles)
    ya = {
        r["devuelve_id"]: r
        for r in VentaDetalle.objects.filter(devuelve__venta=venta)
        .values("devuelve_id").annotate(cant=Sum("cantidad"), sub=Sum("subtotal"))
    }
    estados = {}
    for d in detalles:
        if d.devuelve_id is not None:
            continue
        r = ya.get(d.id)
        estados[d.id] = _Estado(d, factor, -(r["cant"] or 0) if r else 0, -_dec(r["sub"]) if r else CERO)
    return estados


class TicketNoEncontrado(ValueError):
    """El número de ticket no existe (las vistas responden 404)."""


def _ticket(venta_id):
    try:
        venta_id = int(venta_id)
    except (TypeError, ValueError):
        raise TicketNoEncontrado(f"No encontré el ticket {venta_id}.")
    venta = (Venta.objects.select_related("caja__sucursal__dueño_servicios__user")
             .filter(pk=venta_id).first())
    if venta is None:
        raise TicketNoEncontrado(f"No encontré el ticket {venta_id}.")
    return venta


def consultar_ticket(venta_id):
    """Lo que necesita el POS para que la cajera toque las piezas que regresan."""
    from ventas.services.reparto import grupo_de_renglon

    venta = _ticket(venta_id)
    renglones = []
    for est in _estados(venta).values():
        item = est.item
        producto = item.producto
        grupo = grupo_de_renglon(item, venta)
        duena = ({"empleado_id": grupo.cajon_id, "nombre": grupo.nombre}
                 if grupo is not None and grupo.cajon_id is not None else None)
        if est.tipo == "regalo" and producto is not None and producto.dueño is not None:
            # El regalo no lleva dinero, pero la pieza es de su dueña.
            from ventas.services.reparto import nombre_de
            duena = {"empleado_id": producto.dueño.id, "nombre": nombre_de(producto.dueño)}
        servicio = est.tipo == "servicio"
        foto = foto_mini(producto.foto_url) if producto is not None else ""
        renglones.append({
            "detalle_id": item.id,
            "nombre": item.nombre_snapshot or (producto.nombre if producto else "PRODUCTO ELIMINADO"),
            "presentacion": item.presentacion_nombre or None,
            "tipo": est.tipo,
            "vendidas": est.vendidas,
            "devueltas": est.devueltas,
            "disponibles": est.disponibles,
            "precio_pieza": float(est.precio_pieza),
            "duena": duena,
            # Producto borrado de la BD: sus piezas van a "Por revisar".
            "existe": servicio or producto is not None,
            "activo": servicio or (producto is not None and producto.activo),
            "foto": foto or None,
        })
    return {
        "ticket": {
            "id": venta.id,
            "fecha": timezone.localtime(venta.fecha).strftime("%d/%m/%Y %H:%M"),
            "total": float(venta.total),
            "caja": venta.caja_nombre or (venta.caja.nombre if venta.caja else None),
        },
        "renglones": renglones,
    }


def calcular_credito(venta_id, renglones, bloquear=False):
    """
    Valida lo que regresa y calcula cuánto vale. renglones: [{"detalle_id",
    "cantidad"}] (el mismo renglón dos veces se suma). ValueError con un
    mensaje para la cajera si algo no cuadra.

    Devuelve {"ticket": Venta, "credito": Decimal,
              "renglones": [{"detalle_id", "cantidad", "monto"}] (para JSON),
              "piezas": [(_Estado, k, monto)]}.
    """
    venta = _ticket(venta_id)
    if not isinstance(renglones, list) or not renglones:
        raise ValueError("Toca las piezas que regresa el cliente.")
    pedidas = {}
    for r in renglones:
        try:
            detalle_id = int(r.get("detalle_id"))
            k = int(r.get("cantidad"))
        except (TypeError, ValueError, AttributeError):
            raise ValueError("Algo salió mal con las piezas. Vuelve a abrir el ticket.")
        if k < 0:
            raise ValueError("Algo salió mal con las piezas. Vuelve a abrir el ticket.")
        if k:
            pedidas[detalle_id] = pedidas.get(detalle_id, 0) + k
    if not pedidas:
        raise ValueError("Toca las piezas que regresa el cliente.")

    estados = _estados(venta, bloquear=bloquear)
    piezas = []
    for detalle_id, k in pedidas.items():
        est = estados.get(detalle_id)
        if est is None:
            raise ValueError(f"Esa pieza no es del ticket {venta.id}. Vuelve a abrir el ticket.")
        if k > est.disponibles:
            nombre = est.item.nombre_snapshot or "Ese producto"
            if est.disponibles <= 0:
                raise ValueError(f'"{nombre}" ya se regresó completo.')
            raise ValueError(f'"{nombre}": solo quedan {est.disponibles} por regresar.')
        piezas.append((est, k, est.saldo(k)))

    credito = sum((m for _, _, m in piezas), CERO)
    return {
        "ticket": venta,
        "credito": credito,
        "renglones": [{"detalle_id": est.item.id, "cantidad": k, "monto": float(m)} for est, k, m in piezas],
        "piezas": piezas,
    }


def aplicar_devolucion(venta, calculo, empleado, sucursal):
    """
    Guarda en `venta` (la nueva) un renglón de devolución por cada renglón
    que regresa y devuelve las piezas al Piso de `sucursal`. Producto
    desactivado: igual se le suman. Producto borrado: PiezaPorRevisar.
    Servicios: solo dinero. Va dentro del atomic de quien la llama, con
    `calculo` hecho con bloquear=True. Devuelve las piezas que fueron a
    "Por revisar".
    """
    piso = sucursal.ubicaciones.get(tipo="piso")
    por_revisar = 0
    for est, k, monto in calculo["piezas"]:
        orig = est.item
        dev = VentaDetalle.objects.create(
            venta=venta,
            producto=orig.producto,
            nombre_snapshot=orig.nombre_snapshot,
            atributos_snapshot=orig.atributos_snapshot,
            presentacion_nombre=orig.presentacion_nombre,
            piezas_por_unidad=orig.piezas_por_unidad,
            cantidad=-k,
            precio_unitario=(monto / k).quantize(CENT, rounding=ROUND_HALF_UP),
            subtotal=-monto,
            devuelve=orig,
            duena=orig.duena,
        )
        if est.tipo == "servicio":
            continue
        piezas = k * (orig.piezas_por_unidad or 1)
        if orig.producto is not None:
            InventarioService.entrada(orig.producto, piezas, piso, empleado, motivo="devolucion")
        else:
            PiezaPorRevisar.objects.create(
                nombre=orig.nombre_snapshot or "PRODUCTO ELIMINADO",
                atributos=orig.atributos_snapshot,
                cantidad=piezas,
                ubicacion=piso,
                renglon=dev,
                ticket=calculo["ticket"].id,
                creada_por=empleado,
            )
            por_revisar += piezas
    return por_revisar


@transaction.atomic
def devolver_dinero(empleado, sucursal, caja_id, venta_id, renglones):
    """
    Devolver dinero (se cobró de más, etc.): venta nueva SOLO con renglones
    de devolución. total = -crédito, el cambio es lo que sale de la caja.
    Devuelve {"venta", "ticket_texto", "por_revisar"}.
    """
    from sucursales.models import Caja
    from ventas.services.ticket_service import generar_texto_ticket

    calculo = calcular_credito(venta_id, renglones, bloquear=True)
    credito = calculo["credito"]
    caja = Caja.objects.filter(pk=caja_id).first()
    venta = Venta.objects.create(
        empleado=empleado,
        ubicacion=sucursal.ubicaciones.get(tipo="piso"),
        caja_id=caja_id,
        caja_nombre=caja.nombre if caja else None,
        subtotal=CERO,
        descuento=CERO,
        total=-credito,
        metodo_pago="devolucion",
        pagado_efectivo=CERO,
        pagado_tarjeta=CERO,
        cambio=credito,
        pago_en_seco=True,
        ticket_cambio=calculo["ticket"],
    )
    por_revisar = aplicar_devolucion(venta, calculo, empleado, sucursal)
    return {"venta": venta, "ticket_texto": generar_texto_ticket(venta), "por_revisar": por_revisar}
