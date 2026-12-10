// existencias.js — De dónde sale cada pieza de la cuenta (lógica pura).
//
// Copia EXACTA de InventarioService.salida_inteligente (servidor), para que
// el banner diga lo mismo que va a pasar al cobrar:
//   1. Si alcanza el Piso → todo de Piso.
//   2. Si no, y alcanza la Bodega → todo de Bodega (el piso se queda de
//      exhibición; es el caso "en el sistema hay 1 en piso pero el cliente
//      trae 4": esas piezas se toman como salidas de bodega).
//   3. Si no alcanza ninguna sola pero sí juntas → toda la bodega y lo
//      demás de Piso.
//   4. Si ni juntas → no se puede vender.
// El servidor descuenta renglón por renglón en el orden de la cuenta; aquí
// también, para que dos renglones del mismo producto cuadren.

export function planSalida(piso, bodega, cantidad) {
    piso = Math.max(0, Number(piso) || 0);
    bodega = Math.max(0, Number(bodega) || 0);
    if (cantidad <= piso)   return { de: "piso",   dePiso: cantidad, deBodega: 0, alcanza: true };
    if (cantidad <= bodega) return { de: "bodega", dePiso: 0, deBodega: cantidad, alcanza: true };
    if (piso + bodega >= cantidad) {
        return { de: "ambas", dePiso: cantidad - bodega, deBodega: bodega, alcanza: true };
    }
    return { de: "ninguna", dePiso: 0, deBodega: 0, alcanza: false, faltan: cantidad - piso - bodega };
}

const descuentaInventario = (item) => !item.es_servicio && !item.es_regalo && !item.es_cobro_rapido;

/**
 * Plan de cada renglón de la cuenta: Map(indice → plan + lo que queda en
 * piso y bodega después de ese renglón).
 */
export function planesDeLaCuenta(carrito) {
    const restante = new Map();   // producto_id → { piso, bodega }
    const planes = new Map();
    carrito.forEach((item, indice) => {
        if (!descuentaInventario(item)) return;
        const r = restante.get(item.id) ?? { piso: item.stock_piso, bodega: item.stock_bodega };
        const cantidad = Math.max(1, Number(item.cantidad) || 1);
        const plan = planSalida(r.piso, r.bodega, cantidad);
        const despues = plan.alcanza
            ? { piso: Math.max(0, (Number(r.piso) || 0) - plan.dePiso), bodega: Math.max(0, (Number(r.bodega) || 0) - plan.deBodega) }
            : { piso: Number(r.piso) || 0, bodega: Number(r.bodega) || 0 };
        restante.set(item.id, despues);
        planes.set(indice, { ...plan, quedanPiso: despues.piso, quedanBodega: despues.bodega });
    });
    return planes;
}

/** Productos de la cuenta a los que ya no les alcanza: Map(producto_id → { nombre, faltan }). */
export function faltantes(carrito) {
    const planes = planesDeLaCuenta(carrito);
    const resultado = new Map();
    planes.forEach((plan, indice) => {
        if (plan.alcanza) return;
        const item = carrito[indice];
        const previo = resultado.get(item.id);
        resultado.set(item.id, { nombre: item.nombre, faltan: (previo?.faltan || 0) + plan.faltan });
    });
    return resultado;
}

/** Cuántas piezas de ese producto lleva la cuenta (sin regalos ni servicios). */
export function piezasEnLaCuenta(carrito, productoId) {
    return carrito
        .filter((i) => i.id === productoId && descuentaInventario(i))
        .reduce((s, i) => s + (Number(i.cantidad) || 0), 0);
}
