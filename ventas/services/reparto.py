"""
Reparto del dinero de las ventas entre las dueñas. ÚNICA fuente de verdad
para dashboard, corte de caja y el modal de cambio del POS: si cada pantalla
prorrateara por su cuenta (con floats y redondeos distintos) las cifras no
cuadrarían entre sí ni con lo que hay físicamente en la caja.

Idea central: lo que le TOCA a cada dueña de una venta es su parte del
total (ya con descuento), en proporción a su BASE (Σ subtotal de sus
renglones) con el método de mayor residuo a centavos. Dónde queda
físicamente el dinero sigue la regla de las dueñas: la que más vendió en la
cuenta recibe el billete, da el cambio y cobra la tarjeta en SU Clip; a las
demás se les pasa lo suyo en efectivo. En las ventas con pago_en_seco se les
pasa siempre, aunque se haya pagado con tarjeta (sale del fondo de la caja
de la receptora); en las de antes, si no alcanzaba quedaba como deuda (ver
_repartir_fisico). Cada columna suma EXACTAMENTE el monto de la venta,
así que el desglose de un corte suma exacto lo de totales_caja().

Todo en Decimal. Este módulo solo importa modelos (ventas, inventario) para
que corte_service / ticket_service / pos_service puedan importarlo sin ciclos.
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Count, DecimalField, F, Prefetch, Sum

from inventario.models import Producto
from tienda_temp.models import Empleado
from ventas.models import Venta, VentaDetalle

CENT = Decimal("0.01")
CERO = Decimal("0.00")

_PREFIJO_SERVICIO = "servicio:"

NOMBRE_SERVICIOS_SIN_RESPONSABLE = "Servicios (sin responsable)"
NOMBRE_SIN_ASIGNAR = "Sin asignar"
NOMBRE_SIN_DUENO = "Sin dueño"
NOMBRE_PRODUCTO_ELIMINADO = "PRODUCTO ELIMINADO"

# Concepto con el que el POS guarda el cobro rápido (static/js/pos/carrito.js).
# Viaja como servicio, pero en el corte se reporta aparte de los servicios.
CONCEPTO_SIN_REGISTRO = "Prod. sin registro"

# Orden de las filas especiales al final del desglose.
_ORDEN_ESPECIALES = {"sin_dueno": 0, "servicios_sin_responsable": 1, "sin_asignar": 2}


def _dec(valor):
    """
    A Decimal de 2 decimales. Los objetos Venta recién creados por
    POSService traen floats en memoria (no se refrescan de la BD), así que
    todo monto pasa por aquí antes de operar.
    """
    if valor is None:
        return CERO
    if not isinstance(valor, Decimal):
        valor = Decimal(str(valor))
    return valor.quantize(CENT, rounding=ROUND_HALF_UP)


def _centavos(valor):
    """Decimal de 2 decimales → entero de centavos (exacto)."""
    return int(_dec(valor) * 100)


# ---------------------------------------------------------------------------
# Totales de caja
# ---------------------------------------------------------------------------

def efectivo_neto(venta):
    """
    Efectivo que realmente se quedó en la caja: lo recibido menos el cambio.
    En un cambio con ticket donde sobra (total < 0) salió dinero al cliente:
    ahí es negativo y no se recorta.
    """
    neto = _dec(venta.pagado_efectivo) - _dec(venta.cambio)
    if _dec(venta.total) < 0:
        return neto
    return max(CERO, neto)


def totales_caja(ventas_qs):
    """
    Totales de un conjunto de ventas en UN solo aggregate. Sirve con un
    QuerySet normal o con corte.ventas.all(). Efectivo = Σ(recibido - cambio),
    que es lo que debe haber en el cajón.
    """
    agg = ventas_qs.aggregate(
        efectivo=Sum(
            F("pagado_efectivo") - F("cambio"),
            output_field=DecimalField(max_digits=14, decimal_places=2),
        ),
        tarjeta=Sum("pagado_tarjeta"),
        total=Sum("total"),
        num_ventas=Count("pk"),
    )
    return {
        # SQLite suma en float: el quantize devuelve los centavos exactos.
        "efectivo": _dec(agg["efectivo"]),
        "tarjeta": _dec(agg["tarjeta"]),
        "total": _dec(agg["total"]),
        "num_ventas": agg["num_ventas"] or 0,
    }


def ventas_para_desglose(ventas_qs):
    """
    Precarga todo lo que necesita el reparto en 2 queries (ventas + detalles),
    sin importar cuántas ventas haya. El Prefetch NO se filtra por dueña: la
    proporción de cada una depende de TODOS los renglones de la venta.
    """
    return ventas_qs.select_related("caja__sucursal__dueño_servicios__user", "clip_de__user").prefetch_related(
        Prefetch("detalles", queryset=VentaDetalle.objects.select_related("producto__dueño__user", "duena__user"))
    )


# ---------------------------------------------------------------------------
# Clasificación de renglones
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Grupo:
    clave: tuple          # ("empleado", id) | ("sin_dueno", nombre) | ("servicios_sin_responsable",) | ("sin_asignar",)
    nombre: str           # nombre visible
    cajon_id: int | None  # id de la Empleado dueña del cajón físico; None para especiales
    tipo: str             # "producto" | "servicio" | "especial"


GRUPO_SIN_ASIGNAR = Grupo(("sin_asignar",), NOMBRE_SIN_ASIGNAR, None, "especial")
GRUPO_SERVICIOS_SIN_RESPONSABLE = Grupo(
    ("servicios_sin_responsable",), NOMBRE_SERVICIOS_SIN_RESPONSABLE, None, "especial"
)


def nombre_de(emp):
    return (emp.user.first_name or "").strip() or emp.user.username


def _tipo_snapshot(item):
    snap = item.atributos_snapshot
    return snap.get("tipo") if isinstance(snap, dict) else None


def _concepto_servicio(item):
    """'Servicio: Copias' → 'Copias'. Sin prefijo se deja tal cual; vacío → 'Servicio'."""
    nombre = (item.nombre_snapshot or "").strip()
    if nombre[:len(_PREFIJO_SERVICIO)].casefold() == _PREFIJO_SERVICIO:
        nombre = nombre[len(_PREFIJO_SERVICIO):].strip()
    return nombre or "Servicio"


def es_sin_registro(item):
    """¿Este renglón del carrito (dict del POS) es un cobro rápido?"""
    nombre = str(item.get("nombre_servicio") or "").strip()
    return bool(item.get("es_servicio")) and nombre.casefold() == CONCEPTO_SIN_REGISTRO.casefold()


def duenas_sin_registro():
    """Las que se pueden escoger en el cobro rápido."""
    return (Empleado.objects.filter(rol="dueño", sale_en_sin_registro=True, user__is_active=True)
            .select_related("user").order_by("user__first_name", "id"))


def _clasificar(item, venta):
    """
    (Grupo, Empleado dueña del cajón | None, concepto | None), o None si es
    regalo. Devuelve la Empleado para poder leer prioridad_cambio y username
    sin meterlos en Grupo (que es contrato público).
    """
    tipo = _tipo_snapshot(item)
    if tipo == "regalo":
        return None

    if tipo == "servicio":
        concepto = _concepto_servicio(item)
        caja = venta.caja
        # Sin registro: de la que escogieron al cobrar. Los servicios, de la responsable.
        ds = item.duena or (caja.sucursal.dueño_servicios if caja is not None else None)
        if ds is not None:
            return Grupo(("empleado", ds.id), nombre_de(ds), ds.id, "servicio"), ds, concepto
        return GRUPO_SERVICIOS_SIN_RESPONSABLE, None, concepto

    producto = item.producto
    if producto is not None and producto.dueño is not None:
        d = producto.dueño
        return Grupo(("empleado", d.id), nombre_de(d), d.id, "producto"), d, None

    if producto is None:
        # Producto borrado: igual que el corte histórico, se agrupa por su snapshot.
        nombre = item.nombre_snapshot or NOMBRE_PRODUCTO_ELIMINADO
    else:
        nombre = NOMBRE_SIN_DUENO
    return Grupo(("sin_dueno", nombre), nombre, None, "especial"), None, None


def grupo_de_renglon(item, venta):
    """Grupo al que va el dinero de un renglón; None si es regalo."""
    r = _clasificar(item, venta)
    return r[0] if r is not None else None


# ---------------------------------------------------------------------------
# Reparto de una venta
# ---------------------------------------------------------------------------

def _clave_prioridad(emp):
    # Vacío va después de cualquier número (incluido 0), sin depender de un tope.
    p = emp.prioridad_cambio if emp is not None else None
    return (p is None, p or 0)


def _bases_por_cajon(filas):
    bases = {}
    for f in filas:
        cid = f["grupo"].cajon_id
        if cid is not None:
            bases[cid] = bases.get(cid, CERO) + f["base"]
    return bases


def _orden_receptora(filas, empleados):
    """
    cajon_ids ordenados para elegir quién recibe el pago y da el cambio: la
    que más vendió en la cuenta (por BASE, no por efectivo); empate →
    prioridad_cambio, luego nombre, luego id. El primero es la receptora.
    """
    bases = _bases_por_cajon(filas)
    return sorted(
        bases,
        key=lambda cid: (
            -bases[cid],
            _clave_prioridad(empleados[cid]),
            nombre_de(empleados[cid]).casefold(),
            cid,
        ),
    )


def _clave_fila(fila, bases_cajon, empleados):
    """
    Orden total y determinista de las filas: cajones en el mismo orden que la
    receptora, especiales al final. Desempata los centavos sobrantes.
    """
    g = fila["grupo"]
    concepto = fila["concepto"] or ""
    if g.cajon_id is not None:
        emp = empleados[g.cajon_id]
        return (0, -bases_cajon[g.cajon_id], _clave_prioridad(emp), g.nombre.casefold(),
                g.cajon_id, g.tipo, concepto, repr(g.clave))
    return (1, -fila["base"], (True, 0), g.nombre.casefold(), 0, g.tipo, concepto, repr(g.clave))


def _repartir(monto, bases_cent):
    """
    Mayor residuo en centavos enteros: piso de la parte exacta de cada fila
    y los centavos que faltan, uno por fila, a las de mayor residuo. Las filas
    ya vienen en orden de desempate (sorted es estable). Aritmética entera
    para que el resultado no dependa de la precisión de Decimal.
    """
    a = _centavos(monto)
    w = sum(bases_cent)
    partes, residuos = [], []
    for b in bases_cent:
        q, r = divmod(a * b, w)
        partes.append(q)
        residuos.append(r)
    faltan = a - sum(partes)  # Σresiduos / w, siempre en [0, len(filas))
    for i in sorted(range(len(partes)), key=lambda i: -residuos[i])[:faltan]:
        partes[i] += 1
    return [Decimal(p) * CENT for p in partes]


def _reparto(venta):
    """
    (reparto_venta, mapa cajon_id → Empleado, cajon_id de la receptora | None).
    La receptora es la del Clip donde se cobró (venta.clip_de, ver
    clip_service) o, si la venta no lo guardó, la que más vendió en la cuenta.
    """
    subgrupos = {}
    # Renglones de devolución (cambio con ticket): aparte, con su total exacto.
    devueltos = {}
    hay_devolucion = False
    empleados = {}
    for item in venta.detalles.all():
        es_dev = item.devuelve_id is not None
        hay_devolucion = hay_devolucion or es_dev
        r = _clasificar(item, venta)
        if r is None:
            continue
        grupo, emp, concepto = r
        if emp is not None:
            empleados[emp.id] = emp
        destino = devueltos if es_dev else subgrupos
        fila = destino.get((grupo.clave, grupo.tipo, concepto))
        if fila is None:
            fila = destino[(grupo.clave, grupo.tipo, concepto)] = {
                "grupo": grupo, "concepto": concepto, "cantidad": 0, "base": CERO,
            }
            if es_dev:
                fila["total"] = CERO
        fila["cantidad"] += item.cantidad
        if es_dev:
            fila["total"] += _dec(item.subtotal)
        else:
            fila["base"] += _dec(item.subtotal)

    if hay_devolucion:
        return _reparto_cambio(venta, list(subgrupos.values()), list(devueltos.values()), empleados)

    total = _dec(venta.total)
    neto = efectivo_neto(venta)
    tarjeta = _dec(venta.pagado_tarjeta)
    filas = list(subgrupos.values())
    # W = Σ renglones, NO venta.subtotal: con ofertas nxprecio no cuadran.
    w = sum((f["base"] for f in filas), CERO)

    if w <= 0:
        if total > 0 or neto > 0 or tarjeta > 0:
            # Dinero sin renglones que lo expliquen: no se pierde, se reporta.
            return [{"grupo": GRUPO_SIN_ASIGNAR, "concepto": None, "cantidad": 0, "base": CERO,
                     "total": total, "efectivo": neto, "tarjeta": tarjeta, "saldo": CERO}], empleados, None
        return [], empleados, None

    clip_id = getattr(venta, "clip_de_id", None)
    if clip_id is not None and clip_id not in empleados:
        # Se cobró en el Clip de alguien que no vendió nada en esta cuenta (la
        # cajita de la que más vendió no alcanzaba): entra con un renglón en
        # $0 que recibe la tarjeta y paga lo de las demás en efectivo.
        emp = venta.clip_de
        empleados[emp.id] = emp
        filas.append({"grupo": Grupo(("empleado", emp.id), nombre_de(emp), emp.id, "producto"),
                      "concepto": None, "cantidad": 0, "base": CERO})

    bases_cajon = _bases_por_cajon(filas)
    filas.sort(key=lambda f: _clave_fila(f, bases_cajon, empleados))
    bases_cent = [_centavos(f["base"]) for f in filas]
    for fila, t in zip(filas, _repartir(total, bases_cent)):
        fila["total"] = t

    receptora = None
    if not bases_cajon:
        # Nadie con caja ni Clip propio (todo especial): proporcional.
        for fila, e, c in zip(filas, _repartir(neto, bases_cent), _repartir(tarjeta, bases_cent)):
            fila["efectivo"], fila["tarjeta"] = e, c
    else:
        receptora = clip_id if clip_id is not None else _orden_receptora(filas, empleados)[0]
        _repartir_fisico(filas, receptora, neto, tarjeta,
                         en_seco=getattr(venta, "pago_en_seco", False))

    for fila in filas:
        # > 0: a esta fila le deben (cobró menos de lo que vendió);
        # < 0: debe (su Clip recibió más de lo suyo). Σ saldos == 0 si la venta cuadra.
        fila["saldo"] = fila["total"] - fila["efectivo"] - fila["tarjeta"]
    return filas, empleados, receptora


def _reparto_cambio(venta, positivas, devueltas, empleados):
    """
    _reparto de una venta con renglones de devolución (cambio con ticket o
    devolver dinero). Cada fila de devolución lleva total = Σ de sus
    subtotales EXACTO (negativo, base 0: no cuenta para elegir receptora);
    lo demás (venta.total - Σ devoluciones = lo nuevo ya con descuento) se
    reparte entre las filas positivas por base, igual que una venta normal.
    Las filas llevan además "devolucion" (bool). Ver _repartir_fisico_cambio.
    """
    total = _dec(venta.total)
    neto = efectivo_neto(venta)
    tarjeta = _dec(venta.pagado_tarjeta)
    for f in positivas:
        f["devolucion"] = False
    for f in devueltas:
        f["devolucion"] = True

    resto = total - sum((f["total"] for f in devueltas), CERO)
    w = sum((f["base"] for f in positivas), CERO)
    if w <= 0:
        for f in positivas:
            f["total"] = CERO
        if resto != 0:
            # Dinero sin renglones que lo expliquen: no se pierde, se reporta.
            positivas.append({"grupo": GRUPO_SIN_ASIGNAR, "concepto": None, "cantidad": 0,
                              "base": CERO, "total": resto, "devolucion": False})

    def fila_en_cero(emp):
        # Quien no vendió nada en la cuenta pero recibe el dinero (como el
        # renglón en $0 de quien solo prestó su Clip en _reparto).
        empleados[emp.id] = emp
        return {"grupo": Grupo(("empleado", emp.id), nombre_de(emp), emp.id, "producto"),
                "concepto": None, "cantidad": 0, "base": CERO, "total": CERO, "devolucion": False}

    clip_id = getattr(venta, "clip_de_id", None)
    if clip_id is not None and clip_id not in empleados:
        positivas.append(fila_en_cero(venta.clip_de))

    filas = positivas + devueltas
    responsable = venta.caja.sucursal.dueño_servicios if venta.caja is not None else None
    if not _bases_por_cajon(filas) and responsable is not None:
        # Nadie con caja (p. ej. regresan un producto borrado sin dueña): lo
        # paga la cajita de la responsable de servicios, la del fondo.
        filas.append(fila_en_cero(responsable))

    bases_cajon = _bases_por_cajon(filas)
    filas.sort(key=lambda f: _clave_fila(f, bases_cajon, empleados))
    if w > 0:
        idx = [i for i, f in enumerate(filas) if not f["devolucion"]]
        for i, t in zip(idx, _repartir(resto, [_centavos(filas[i]["base"]) for i in idx])):
            filas[i]["total"] = t

    receptora = None
    if bases_cajon:
        receptora = clip_id if clip_id is not None else _orden_receptora(filas, empleados)[0]
    _repartir_fisico_cambio(filas, receptora, neto, tarjeta)

    for fila in filas:
        fila["saldo"] = fila["total"] - fila["efectivo"] - fila["tarjeta"]
    return filas, empleados, receptora


def _repartir_fisico_cambio(filas, receptora, neto, tarjeta):
    """
    Dónde queda el dinero de una venta con devoluciones (pago en seco):
      - La tarjeta va al Clip de la receptora (sus filas de lo nuevo).
      - Cada otra dueña termina con su total en efectivo: si le regresaron
        piezas, negativo (ella pone ese dinero).
      - Filas especiales (sin dueña): lo nuevo queda en su efectivo como en
        una venta normal; lo que se les regresa lo paga la caja de la
        receptora (su efectivo queda en 0 y la fila en saldo negativo).
      - La receptora se queda con lo que sobra (puede ser negativo).
    Sin receptora (nadie con caja ni responsable de servicios): cada fila
    con su total. Σ efectivo == neto y Σ tarjeta == tarjeta, exactos.
    """
    for f in filas:
        f["tarjeta"] = CERO
        f["efectivo"] = CERO
    de_r = [i for i, f in enumerate(filas) if receptora is not None and f["grupo"].cajon_id == receptora]
    otras = [i for i in range(len(filas)) if i not in de_r]
    nuevas_r = [i for i in de_r if not filas[i]["devolucion"]]
    # Especiales a las que se les regresa dinero: lo pone la receptora.
    paga_r = [i for i in otras
              if receptora is not None and filas[i]["grupo"].cajon_id is None and filas[i]["total"] < 0]

    cobran = nuevas_r if receptora is not None else [i for i in otras if not filas[i]["devolucion"]]
    if tarjeta and not cobran:
        cobran = (de_r or list(range(len(filas))))[:1]
    if tarjeta and cobran:
        for i, c in zip(cobran, _repartir(tarjeta, _pesos(filas, cobran))):
            filas[i]["tarjeta"] = c

    for i in otras:
        if i not in paga_r:
            filas[i]["efectivo"] = filas[i]["total"] - filas[i]["tarjeta"]
    for i in de_r:
        if filas[i]["devolucion"]:
            filas[i]["efectivo"] = filas[i]["total"]

    queda = neto - sum((f["efectivo"] for f in filas), CERO)
    if nuevas_r:
        for i, e in zip(nuevas_r, _repartir(queda, _pesos(filas, nuevas_r))):
            filas[i]["efectivo"] = e
        if not paga_r and neto + tarjeta == sum((f["total"] for f in filas), CERO):
            # Venta que cuadra: cada fila de lo nuevo de la receptora se
            # completa con tarjeta (como en _repartir_fisico).
            for i in nuevas_r:
                filas[i]["tarjeta"] = filas[i]["total"] - filas[i]["efectivo"]
    elif filas:
        filas[(de_r or [0])[0]]["efectivo"] += queda


def _como_pago(monto, pago_cent):
    """
    (efectivo, tarjeta) de `monto` según cómo pagó el cliente esa venta;
    pago_cent = [efectivo neto, tarjeta] de la venta en centavos. Mayor
    residuo: efectivo + tarjeta == monto. OJO: NO es dónde quedó el dinero
    (eso es _repartir_fisico); es el "¿lo pagaron en efectivo o con
    tarjeta?" que la responsable de servicios ve por concepto en el corte.
    """
    if sum(pago_cent) == 0:
        return CERO, CERO
    efectivo, tarjeta = _repartir(monto, pago_cent)
    return efectivo, tarjeta


def _pesos(filas, idx):
    """
    Pesos en centavos de esas filas: su total; si todo es 0, su base; si
    también es 0 (el renglón en $0 de quien solo prestó su Clip), partes
    iguales.
    """
    pesos = [_centavos(filas[i]["total"]) for i in idx]
    if sum(pesos) == 0:
        pesos = [_centavos(filas[i]["base"]) for i in idx]
    if sum(pesos) == 0:
        pesos = [1] * len(idx)
    return pesos


def _repartir_fisico(filas, receptora, neto, tarjeta, en_seco=False):
    """
    Dónde queda físicamente el dinero de UNA venta. Regla de las dueñas: la
    que más vendió en la cuenta (la receptora) recibe el billete Y cobra la
    tarjeta en SU Clip. Con el efectivo se completa lo de las demás:

      - Toda la tarjeta va a la receptora (a su Clip).
      - en_seco (ventas con pago_en_seco): cada otra DUEÑA recibe su total
        en efectivo SIEMPRE, aunque se haya pagado con tarjeta: sale del
        fondo que hay en la caja de la receptora, así que en esa venta su
        efectivo puede quedar negativo. Nadie queda debiendo.
      - Las demás filas (sin en_seco: también las dueñas; con en_seco: solo
        las especiales, que no tienen caja) reciben su total en efectivo si
        alcanza; si no, el efectivo que queda se reparte entre ellas en
        proporción y lo que falta queda como saldo (la receptora lo tiene
        en su Clip).
      - Lo que sobra del efectivo se queda en la caja de la receptora.

    Σ efectivo == neto y Σ tarjeta == tarjeta, exactos.
    """
    de_r = [i for i, f in enumerate(filas) if f["grupo"].cajon_id == receptora]
    otras = [i for i, f in enumerate(filas) if f["grupo"].cajon_id != receptora]
    en_seco_idx = [i for i in otras if en_seco and filas[i]["grupo"].cajon_id is not None]
    resto = [i for i in otras if i not in en_seco_idx]
    pesos_r = _pesos(filas, de_r)

    for i, c in zip(de_r, _repartir(tarjeta, pesos_r)):
        filas[i]["tarjeta"] = c
    for i in otras:
        filas[i]["tarjeta"] = CERO

    for i in en_seco_idx:
        filas[i]["efectivo"] = filas[i]["total"]
    # Lo que queda del efectivo tras pagar en seco (negativo si salió del fondo).
    disponible = neto - sum((filas[i]["total"] for i in en_seco_idx), CERO)

    total = sum((f["total"] for f in filas), CERO)
    necesitan = sum((filas[i]["total"] for i in resto), CERO)
    if disponible >= necesitan:
        for i in resto:
            filas[i]["efectivo"] = filas[i]["total"]
        for i, e in zip(de_r, _repartir(disponible - necesitan, pesos_r)):
            filas[i]["efectivo"] = e
        if neto + tarjeta == total:
            # Venta que cuadra: cada fila de la receptora se completa con
            # tarjeta (total - efectivo). Redondear efectivo y tarjeta por
            # separado podía dejar una fila en +0.01 y otra en -0.01.
            for i in de_r:
                filas[i]["tarjeta"] = filas[i]["total"] - filas[i]["efectivo"]
    else:
        # Sin en_seco disponible == neto >= 0 y la receptora queda en 0.
        alcanza = max(disponible, CERO)
        pesos = _pesos(filas, resto)
        partes = _repartir(alcanza, pesos) if sum(pesos) else [CERO] * len(resto)
        for i, e in zip(resto, partes):
            filas[i]["efectivo"] = e
        for i, e in zip(de_r, _repartir(disponible - alcanza, pesos_r)):
            filas[i]["efectivo"] = e


def reparto_venta(venta):
    """
    Filas por subgrupo (grupo, tipo, concepto) con su parte de la venta
    ("total", ya con descuento) y dónde quedó físicamente su dinero:
    "efectivo" (en su caja), "tarjeta" (en su Clip) y "saldo" (lo que le
    deben, o si es negativo lo que debe). Orden de desempate: receptora
    primero, especiales al final. Σ de cada columna == monto de la venta.
    """
    return _reparto(venta)[0]


# ---------------------------------------------------------------------------
# Desglose de un conjunto de ventas (dashboard / corte)
# ---------------------------------------------------------------------------

def _nombres_unicos(filas, empleados):
    """
    Dos dueñas con el mismo nombre → "Nombre (username)". Si una especial
    (p. ej. un producto borrado que se llamaba igual que una dueña) choca,
    se le agrega un número: desglose_como_dict no debe perder ninguna fila.
    """
    conteo = {}
    for f in filas:
        if not f["especial"]:
            k = f["nombre"].casefold()
            conteo[k] = conteo.get(k, 0) + 1
    for f in filas:
        if not f["especial"] and conteo[f["nombre"].casefold()] > 1:
            f["nombre"] = f"{f['nombre']} ({empleados[f['empleado_id']].user.username})"

    usados = {f["nombre"] for f in filas if not f["especial"]}
    for f in filas:
        if f["especial"]:
            base, n = f["nombre"], 2
            while f["nombre"] in usados:
                f["nombre"] = f"{base} ({n})"
                n += 1
            usados.add(f["nombre"])


def desglose_por_dueno(ventas):
    """
    Una fila por dueña (sus servicios se suman en SU fila) y filas especiales
    al final. Por construcción Σ filas == totales_caja de esas ventas.
    Pasar ventas de ventas_para_desglose() para que sean 2 queries en total.
    "productos" = total de todo lo que no es servicio, así que siempre
    total == productos + servicios.total. "efectivo" es lo que quedó en su
    caja, "tarjeta" lo que entró a su Clip y "saldo" lo que no le llegó ni a
    su caja ni a su Clip: solo pasa en ventas de antes del pago en seco
    (pago_en_seco=False); con él, siempre 0 entre dueñas.
    """
    acc = {}
    empleados = {}
    for venta in ventas:
        filas_venta, emps, _ = _reparto(venta)
        empleados.update(emps)
        # Cómo pagó el cliente esta venta: para el efectivo/tarjeta por servicio.
        pago_cent = [_centavos(efectivo_neto(venta)), _centavos(venta.pagado_tarjeta)]
        for f in filas_venta:
            g = f["grupo"]
            fila = acc.get(g.clave)
            if fila is None:
                fila = acc[g.clave] = {
                    "clave": g.clave, "empleado_id": g.cajon_id, "nombre": g.nombre,
                    "especial": g.cajon_id is None,
                    "total": CERO, "efectivo": CERO, "tarjeta": CERO, "saldo": CERO,
                    "productos": CERO, "servicios": None,
                }
            fila["total"] += f["total"]
            fila["efectivo"] += f["efectivo"]
            fila["tarjeta"] += f["tarjeta"]
            fila["saldo"] += f["saldo"]
            if f["concepto"] is None:
                fila["productos"] += f["total"]
                continue
            serv = fila["servicios"]
            if serv is None:
                serv = fila["servicios"] = {"total": CERO, "efectivo": CERO, "tarjeta": CERO,
                                            "conceptos": {}}
            serv["total"] += f["total"]
            serv["efectivo"] += f["efectivo"]
            serv["tarjeta"] += f["tarjeta"]
            c = serv["conceptos"].setdefault(f["concepto"], {
                "concepto": f["concepto"], "cantidad": 0, "total": CERO,
                "pago_efectivo": CERO, "pago_tarjeta": CERO,
            })
            c["cantidad"] += f["cantidad"]
            c["total"] += f["total"]
            pago_ef, pago_tj = _como_pago(f["total"], pago_cent)
            c["pago_efectivo"] += pago_ef
            c["pago_tarjeta"] += pago_tj

    filas = list(acc.values())
    for fila in filas:
        serv = fila["servicios"]
        if serv is not None:
            serv["conceptos"] = sorted(
                serv["conceptos"].values(),
                key=lambda c: (-c["total"], c["concepto"]),
            )
            # La responsable quiere ver por separado lo cobrado como "Prod. sin
            # registro" (cobro rápido) y los servicios de verdad, por concepto.
            # "conceptos" y "total" siguen incluyendo ambos.
            es_sr = lambda c: c["concepto"].casefold() == CONCEPTO_SIN_REGISTRO.casefold()
            serv["sin_registro"] = next((c for c in serv["conceptos"] if es_sr(c)), None)
            serv["solo_servicios"] = [c for c in serv["conceptos"] if not es_sr(c)]
            serv["solo_servicios_total"] = sum((c["total"] for c in serv["solo_servicios"]), CERO)
            # Cómo lo pagaron (no dónde quedó): por concepto y sumado.
            serv["pago_efectivo"] = sum((c["pago_efectivo"] for c in serv["conceptos"]), CERO)
            serv["pago_tarjeta"] = sum((c["pago_tarjeta"] for c in serv["conceptos"]), CERO)

    _nombres_unicos(filas, empleados)
    filas.sort(key=lambda f: (
        (1, _ORDEN_ESPECIALES.get(f["clave"][0], 9), f["nombre"].casefold(), "")
        if f["especial"] else
        (0, 0, f["nombre"].casefold(), str(f["empleado_id"]))
    ))
    return filas


def desglose_como_dict(filas):
    """{nombre: fila} en el mismo orden (los nombres ya son únicos)."""
    return {fila["nombre"]: fila for fila in filas}


# ---------------------------------------------------------------------------
# Modal de cambio del POS
# ---------------------------------------------------------------------------

def _nombres_por_cajon(cids, empleados):
    """{cajon_id: nombre}. Mismo nombre para dos dueñas en la cuenta → se distinguen por username."""
    nombres = {cid: nombre_de(empleados[cid]) for cid in cids}
    repetidos = {n.casefold() for n in nombres.values()
                 if sum(1 for m in nombres.values() if m.casefold() == n.casefold()) > 1}
    for cid, n in nombres.items():
        if n.casefold() in repetidos:
            nombres[cid] = f"{n} ({empleados[cid].user.username})"
    return nombres


def receptora_de_carrito(carrito, caja):
    """
    La que más vende en el carrito, ANTES de cobrar, con la misma regla que
    el reparto de la venta ya guardada: base = precio × cantidad de sus
    renglones (regalos no cuentan, servicios van a la responsable de
    servicios de la sucursal y lo sin registro a la que escogieron). Solo
    lee, no guarda nada.

    carrito: lo mismo que el POS manda a procesar_venta.
    Devuelve {"empleado", "nombre", "para_las_demas"}: "para_las_demas" es
    lo que les tocaría a las otras dueñas de la cuenta antes del descuento
    (si todo se pagara con tarjeta, eso tendría que salir de su cajita). None
    si nadie en la cuenta tiene caja (todo sin dueña).
    """
    ids = {item.get("producto_id") for item in carrito
           if not item.get("es_servicio") and not item.get("es_regalo")}
    productos = Producto.objects.select_related("dueño__user").in_bulk([i for i in ids if i])
    responsable = caja.sucursal.dueño_servicios if caja is not None else None
    sin_registro = ({e.id: e for e in duenas_sin_registro()}
                    if any(es_sin_registro(i) for i in carrito) else {})

    filas = []
    empleados = {}
    for item in carrito:
        if item.get("es_regalo"):
            continue
        if es_sin_registro(item):
            emp = sin_registro.get(item.get("duena_id")) or responsable
        elif item.get("es_servicio"):
            emp = responsable
        else:
            producto = productos.get(item.get("producto_id"))
            emp = producto.dueño if producto is not None else None
        if emp is None:
            continue
        empleados[emp.id] = emp
        # Misma aritmética que POSService.crear_venta (float) antes de guardarse a centavos.
        base = _dec(float(item["precio_aplicado"]) * int(item["cantidad"]))
        filas.append({"grupo": Grupo(("empleado", emp.id), nombre_de(emp), emp.id, "producto"),
                      "base": base})

    if not filas:
        return None
    receptora = _orden_receptora(filas, empleados)[0]
    return {
        "empleado": empleados[receptora],
        "nombre": _nombres_por_cajon(empleados, empleados)[receptora],
        "para_las_demas": sum((f["base"] for f in filas if f["grupo"].cajon_id != receptora), CERO),
    }


def reparto_efectivo_venta(venta_id):
    """
    Qué hacer físicamente con el dinero de UNA venta (modal del POS). La
    receptora (la que más vendió en la cuenta) recibe el billete, da el
    cambio y cobra la tarjeta en SU Clip; de su caja se le pasa a cada otra
    dueña lo suyo en efectivo, aunque se haya pagado con tarjeta (sale del
    fondo de su caja, ver "del_fondo"). Lo de grupos especiales (sin dueña)
    se queda en la caja de la receptora.

    Lee la venta de la BD (2 queries) porque el objeto en memoria tras
    POSService.crear_venta trae floats. Devuelve solo tipos JSON:
      por_duena: lo que le toca a cada quien de esta venta (ya con descuento)
      pasar:     efectivo que sale de la caja de la receptora a cada otra
      clip:      {"empleado_id","nombre","monto"} | None
    INVARIANTE: neto == queda_receptora + Σpasar + sin_cajon.
    """
    venta = ventas_para_desglose(Venta.objects.filter(pk=venta_id)).first()
    if venta is None:
        return None

    filas, empleados, receptora = _reparto(venta)
    neto = efectivo_neto(venta)
    tarjeta = _dec(venta.pagado_tarjeta)
    resultado = {
        "version": 2,
        "caso": "sin_efectivo",
        "recibido": float(_dec(venta.pagado_efectivo)),
        "cambio": float(_dec(venta.cambio)),
        "neto": float(neto),
        "tarjeta": float(tarjeta),
        "receptora": None,
        "por_duena": [],
        "queda_receptora": 0.0,
        "pasar": [],
        "clip": None,
        "sin_cajon": 0.0,
        "del_fondo": 0.0,
    }

    # Acumulado por caja (dueña) y por fila especial.
    cajon = {}
    especiales = {}
    for f in filas:
        cid = f["grupo"].cajon_id
        destino = cajon.setdefault(cid, {}) if cid is not None \
            else especiales.setdefault(f["grupo"].nombre, {})
        for k in ("total", "efectivo", "tarjeta"):
            destino[k] = destino.get(k, CERO) + f[k]

    sin_cajon = sum((e["efectivo"] for e in especiales.values()), CERO)
    por_especial = [{"empleado_id": None, "nombre": n, "total": float(e["total"])}
                    for n, e in especiales.items()]

    if any(d.devuelve_id is not None for d in venta.detalles.all()):
        return _resultado_cambio(venta, resultado, filas, empleados, receptora, cajon, sin_cajon, por_especial)

    if not cajon:
        # Sin dinero (p. ej. solo regalos) no hay nada que avisar.
        caso = "sin_duena" if (neto > 0 or tarjeta > 0) else "sin_efectivo"
        resultado.update(caso=caso, sin_cajon=float(sin_cajon), por_duena=por_especial)
        return resultado

    nombres = _nombres_por_cajon(cajon, empleados)
    # La receptora primero (puede ser quien solo prestó su Clip), luego las
    # demás de la que más vendió a la que menos.
    orden = [receptora] + [c for c in _orden_receptora(filas, empleados) if c != receptora]
    demas = orden[1:]
    pasar = sorted(
        (cid for cid in demas if cajon[cid]["efectivo"] > 0),
        key=lambda cid: (-cajon[cid]["efectivo"], nombres[cid].casefold(), cid),
    )

    # Con pago en seco hay que pasar efectivo aunque se haya pagado todo con
    # tarjeta, así que "varias" va antes que "sin_efectivo". En las ventas
    # de antes, sin efectivo nunca había nada que pasar.
    if pasar or sin_cajon:
        caso = "varias"
    elif neto == 0:
        caso = "sin_efectivo"
    else:
        caso = "una"   # no hay que pasarle efectivo a nadie

    resultado.update(
        caso=caso,
        receptora={"empleado_id": receptora, "nombre": nombres[receptora]},
        por_duena=[{"empleado_id": cid, "nombre": nombres[cid], "total": float(cajon[cid]["total"])}
                   for cid in orden] + por_especial,
        queda_receptora=float(cajon[receptora]["efectivo"]),
        pasar=[{"empleado_id": cid, "nombre": nombres[cid], "efectivo": float(cajon[cid]["efectivo"])}
               for cid in pasar],
        clip=({"empleado_id": receptora, "nombre": nombres[receptora], "monto": float(tarjeta)}
              if tarjeta > 0 else None),
        sin_cajon=float(sin_cajon),
        # Lo que se pasa a las demás y no venía en el billete de esta venta
        # (pagaron con tarjeta): sale del fondo de la caja de la receptora.
        del_fondo=float(max(CERO, -cajon[receptora]["efectivo"])),
    )
    return resultado


def _resultado_cambio(venta, resultado, filas, empleados, receptora, cajon, sin_cajon, por_especial):
    """
    reparto_efectivo_venta de una venta con renglones de devolución (cambio
    con ticket o devolver dinero): caso "cambio". El cliente le da lo que
    paga a la receptora y ella da la feria; después cada cajón tiene que
    terminar con su efectivo de esta venta (negativo = sale de ahí). Las
    filas sin dueña se quedan en la caja de la receptora, como siempre.
      devolver_cliente: [{"de", "monto"}] quién le da al cliente lo que
                        sobra del ticket (primero quien más tiene que dar)
      transferencias:   [{"de", "a", "monto"}] liquidación mínima entre
                        cajones (greedy: de la que más da a la que más recibe)
    "pasar" va vacío: lo que se pasa está en transferencias.
    """
    neto = efectivo_neto(venta)
    resultado.update(caso="cambio", sin_cajon=float(sin_cajon), devolver_cliente=[], transferencias=[])
    if not cajon:
        # Nadie con caja ni responsable de servicios: sale de la caja.
        resultado["por_duena"] = por_especial
        if neto < 0:
            resultado["devolver_cliente"] = [
                {"de": {"empleado_id": None, "nombre": venta.caja_nombre or "Caja"}, "monto": float(-neto)}]
        return resultado

    nombres = _nombres_por_cajon(cajon, empleados)

    def persona(cid):
        return {"empleado_id": cid, "nombre": nombres[cid]}

    def clave(cid):
        return (nombres[cid].casefold(), cid)

    orden = [receptora] + [c for c in _orden_receptora(filas, empleados) if c != receptora]
    # Lo que le falta (> 0) o le sobra (< 0) a cada cajón tras el cobro.
    falta = {cid: cajon[cid]["efectivo"] for cid in orden}
    falta[receptora] += sin_cajon
    if neto > 0:
        falta[receptora] -= neto
    dar = {cid: -v for cid, v in falta.items() if v < 0}
    recibir = {cid: v for cid, v in falta.items() if v > 0}

    devolver = []
    por_dar = -neto if neto < 0 else CERO
    for cid in sorted(dar, key=lambda c: (-dar[c], clave(c))):
        if por_dar <= 0:
            break
        monto = min(dar[cid], por_dar)
        devolver.append({"de": persona(cid), "monto": float(monto)})
        dar[cid] -= monto
        por_dar -= monto

    transferencias = []
    while True:
        dan = [c for c in dar if dar[c] > 0]
        reciben = [c for c in recibir if recibir[c] > 0]
        if not dan or not reciben:
            break
        de = min(dan, key=lambda c: (-dar[c], clave(c)))
        a = min(reciben, key=lambda c: (-recibir[c], clave(c)))
        monto = min(dar[de], recibir[a])
        transferencias.append({"de": persona(de), "a": persona(a), "monto": float(monto)})
        dar[de] -= monto
        recibir[a] -= monto

    tarjeta = _dec(venta.pagado_tarjeta)
    resultado.update(
        receptora=persona(receptora),
        por_duena=[{"empleado_id": cid, "nombre": nombres[cid], "total": float(cajon[cid]["total"])}
                   for cid in orden] + por_especial,
        queda_receptora=float(cajon[receptora]["efectivo"]),
        clip=({"empleado_id": receptora, "nombre": nombres[receptora], "monto": float(tarjeta)}
              if tarjeta > 0 else None),
        del_fondo=float(max(CERO, -cajon[receptora]["efectivo"])),
        devolver_cliente=devolver,
        transferencias=transferencias,
    )
    return resultado
