"""
El historial de un producto: cada vez que sus piezas entraron, salieron o
cambiaron de lugar, quién lo hizo y cuántas quedaron.

  - Una transferencia se guarda como dos movimientos (sale del origen y entra
    al destino); aquí se juntan en un solo evento.
  - Los saldos (cuántas había antes y cuántas quedaron en cada lugar) se
    sacan caminando de lo más nuevo a lo más viejo desde las piezas de HOY.
    En producción los movimientos cuadran con el inventario en cada producto
    y lugar (revisado el 13-dic-2026, 8,797 de 8,797), así que restar hacia
    atrás da el número exacto.
"""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class Clase(str, Enum):
    """Los grupos que se pueden escoger arriba del historial."""
    TRANSFERENCIA = "transferencia"
    VENTA = "venta"                  # ventas y devoluciones de clientes
    ENTRADA = "entrada"              # altas, compras, reabastecimientos
    CORRECCION = "correccion"        # ajustes, conteos, daños, pérdidas

    @classmethod
    def desde_texto(cls, texto: str | None) -> "Clase | None":
        """None = todas. Lo que no se reconoce también es todas."""
        try:
            return cls((texto or "").strip())
        except ValueError:
            return None


@dataclass(frozen=True)
class Lugar:
    id: int
    nombre: str


@dataclass(frozen=True)
class Movimiento:
    """Un renglón de MovimientoInventario tal cual se guardó."""
    id: int
    fecha: datetime
    tipo: str                       # entrada | salida | ajuste
    motivo: str                     # venta, transferencia, nuevo, correccion, ...
    cantidad: int
    origen: Lugar | None = None     # de dónde salieron
    destino: Lugar | None = None    # a dónde llegaron
    quien: str = ""
    transferencia_id: int | None = None

    def efectos(self) -> list[tuple[Lugar, int]]:
        """Cuánto cambió cada lugar con este movimiento."""
        cambios = []
        if self.origen is not None:
            cambios.append((self.origen, -self.cantidad))
        if self.destino is not None:
            cambios.append((self.destino, self.cantidad))
        return cambios


@dataclass(frozen=True)
class Saldo:
    lugar: Lugar
    antes: int
    despues: int


@dataclass(frozen=True)
class Evento:
    id: int                         # el id más nuevo de sus movimientos (para paginar)
    fecha: datetime
    clase: Clase
    motivo: str
    cantidad: int
    origen: Lugar | None
    destino: Lugar | None
    quien: str
    saldos: tuple[Saldo, ...]

    @property
    def texto(self) -> str:
        return describir(self)

    @property
    def etiqueta(self) -> str:
        return etiqueta(self)


# ---------------------------------------------------------------------------
# Clase y texto
# ---------------------------------------------------------------------------

def clase_de(tipo: str, motivo: str) -> Clase:
    if motivo == "transferencia":
        return Clase.TRANSFERENCIA
    if motivo in ("venta", "devolucion"):
        return Clase.VENTA
    if tipo == "entrada":
        return Clase.ENTRADA
    return Clase.CORRECCION


_ETIQUETAS = {
    "devolucion": "Devolución",
    "nuevo": "Alta",
    "compra": "Compra",
    "conteo": "Conteo",
    "daño": "Daño",
    "perdida": "Pérdida",
}
_ETIQUETA_DE_CLASE = {
    Clase.TRANSFERENCIA: "Transferencia",
    Clase.VENTA: "Venta",
    Clase.ENTRADA: "Entrada",
    Clase.CORRECCION: "Corrección",
}


def etiqueta(e: "Evento") -> str:
    """Palabra corta para la etiqueta de color del evento."""
    if e.clase is Clase.TRANSFERENCIA:
        return _ETIQUETA_DE_CLASE[e.clase]
    return _ETIQUETAS.get(e.motivo, _ETIQUETA_DE_CLASE[e.clase])


def _piezas(n: int) -> str:
    return "1 pieza" if n == 1 else f"{n:,} piezas"


def _verbo(n: int, singular: str, plural: str) -> str:
    return singular if n == 1 else plural


def _nombre(lugar: Lugar | None) -> str:
    return lugar.nombre if lugar else "un lugar que ya no existe"


def describir(e: Evento) -> str:
    """El evento en palabras, para el personal."""
    n = e.cantidad
    piezas = _piezas(n)
    if e.clase is Clase.TRANSFERENCIA:
        return f"{_verbo(n, 'Se pasó', 'Se pasaron')} {piezas} de {_nombre(e.origen)} a {_nombre(e.destino)}"
    if e.motivo == "venta":
        return f"{_verbo(n, 'Se vendió', 'Se vendieron')} {piezas} de {_nombre(e.origen)}"
    if e.motivo == "devolucion":
        return f"{_verbo(n, 'Regresó', 'Regresaron')} {piezas} a {_nombre(e.destino)} (devolución de un cliente)"
    if e.motivo == "nuevo":
        return f"Se dio de alta con {piezas} en {_nombre(e.destino)}"
    if e.motivo == "compra":
        return f"{_verbo(n, 'Entró', 'Entraron')} {piezas} a {_nombre(e.destino)} (compra)"
    if e.clase is Clase.ENTRADA:
        return f"{_verbo(n, 'Entró', 'Entraron')} {piezas} a {_nombre(e.destino)}"
    if e.motivo == "daño":
        return f"{_verbo(n, 'Salió', 'Salieron')} {piezas} de {_nombre(e.origen)} por daño"
    if e.motivo == "perdida":
        return f"{_verbo(n, 'Salió', 'Salieron')} {piezas} de {_nombre(e.origen)} por pérdida"
    por_conteo = " (conteo)" if e.motivo == "conteo" else ""
    if e.destino is not None:
        return f"Se corrigió {_nombre(e.destino)}: {piezas} más{por_conteo}"
    return f"Se corrigió {_nombre(e.origen)}: {piezas} menos{por_conteo}"


# ---------------------------------------------------------------------------
# Armar el historial
# ---------------------------------------------------------------------------

def _saldos_por_movimiento(movimientos, existencias: dict[int, int]) -> dict[int, list[Saldo]]:
    """Camina de lo más nuevo a lo más viejo deshaciendo cada movimiento."""
    saldo = dict(existencias)
    por_movimiento = {}
    for m in movimientos:
        lista = []
        for lugar, cambio in m.efectos():
            despues = saldo.get(lugar.id, 0)
            antes = despues - cambio
            saldo[lugar.id] = antes
            lista.append(Saldo(lugar=lugar, antes=antes, despues=despues))
        por_movimiento[m.id] = lista
    return por_movimiento


def armar_eventos(movimientos, existencias: dict[int, int], completo: bool = True) -> list[Evento]:
    """
    movimientos: de lo más nuevo a lo más viejo.
    existencias: piezas de hoy por id de lugar.
    completo: False si solo vienen los más recientes (los demás no cupieron);
              entonces una transferencia a la que le falta su otra mitad, que
              solo puede ser la más vieja, se deja fuera.
    Regresa los eventos de lo más nuevo a lo más viejo.
    """
    saldos = _saldos_por_movimiento(movimientos, existencias)

    orden = []                       # ("m", movimiento) o ("t", id de transferencia)
    partes_de = {}
    for m in movimientos:
        if m.transferencia_id is None:
            orden.append(("m", m))
        elif m.transferencia_id in partes_de:
            partes_de[m.transferencia_id].append(m)
        else:
            partes_de[m.transferencia_id] = [m]
            orden.append(("t", m.transferencia_id))

    eventos = []
    for clave, valor in orden:
        if clave == "m":
            m = valor
            eventos.append(Evento(
                id=m.id, fecha=m.fecha, clase=clase_de(m.tipo, m.motivo), motivo=m.motivo,
                cantidad=m.cantidad, origen=m.origen, destino=m.destino, quien=m.quien,
                saldos=tuple(saldos[m.id]),
            ))
            continue

        partes = partes_de[valor]
        if len(partes) < 2 and not completo:
            continue
        sale = next((p for p in partes if p.origen is not None), None)
        entra = next((p for p in partes if p.destino is not None), None)
        primera = partes[0]          # la más nueva
        eventos.append(Evento(
            id=primera.id, fecha=primera.fecha, clase=Clase.TRANSFERENCIA, motivo="transferencia",
            cantidad=primera.cantidad,
            origen=sale.origen if sale else None,
            destino=entra.destino if entra else None,
            quien=primera.quien,
            # Primero el lugar de donde salieron, luego a donde llegaron.
            saldos=tuple(s for p in (sale, entra) if p is not None for s in saldos[p.id]),
        ))
    return eventos
