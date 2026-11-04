import { carrito } from "./core.js";

console.log("[POS:precios] Módulo cargado");

// ============================================================
// REGLAS DE NEGOCIO
// ============================================================
// MAY  → 6+ productos (mismo o distinto) con valor total > $80
// Escalones del MISMO producto (precio por pieza desde N piezas):
//   media docena (6), decena (10), DOC (12), caja (las piezas que diga).
//   En AUTO gana el escalón más alto que alcance la cantidad del renglón.
// MEN  → todo lo demás
//
// modo_precio: "MEN" | "MAY" | "DOC" | "AUTO" | "PC<id>" (forzar un precio
// por cantidad). modo_resuelto: lo que de verdad se cobró, mismo formato.
// item.precio_por_cantidad: el precio por cantidad cobrado ({id, nombre…}) o null.
// ============================================================

/** Escalones del producto, de menos a más piezas: [{modo, desde, precio, pc}]. */
export function escalonesDe(item) {
    const lista = (item.precios?.pres || []).map(p => ({
        modo: `PC${p.id}`, desde: Number(p.piezas), precio: Number(p.precio), pc: p,
    }));
    if (item.precios?.doc > 0) lista.push({ modo: "DOC", desde: 12, precio: item.precios.doc, pc: null });
    // Mismo "desde": el más barato al final, para que gane.
    return lista.sort((a, b) => a.desde - b.desde || b.precio - a.precio);
}

export function aplicarPreciosGlobales() {

    // --- Paso 1: Calcular modo global (MAY vs MEN) ignorando servicios y regalos ---
    const productos = carrito.filter(p => !p.es_servicio && !p.es_regalo);
    const totalPiezas = productos.reduce((acc, p) => acc + p.cantidad, 0);
    const totalValor  = productos.reduce((acc, p) => acc + (p.precios.men * p.cantidad), 0);

    let modoGlobal = "MEN";
    if (totalPiezas >= 6 && totalValor > 80) {
        modoGlobal = "MAY";
    }

    console.log(`[POS:precios] aplicarPreciosGlobales → totalPiezas=${totalPiezas} totalValor=$${totalValor.toFixed(2)} modoGlobal=${modoGlobal}`);

    // --- Paso 2: Aplicar a cada item (saltar servicios y regalos) ---
    carrito.forEach(item => {
        if (item.es_servicio || item.es_regalo) return;

        const escalones = escalonesDe(item);
        let modoPrecio = item.modo_precio;

        // Forzó un precio por cantidad que ya no existe (lo quitaron): vuelve a AUTO.
        if (modoPrecio?.startsWith("PC") && !escalones.some(e => e.modo === modoPrecio)) {
            modoPrecio = item.modo_precio = "AUTO";
        }

        if (modoPrecio === "AUTO") {
            const alcanzado = escalones.filter(e => item.cantidad >= e.desde).pop();
            modoPrecio = alcanzado ? alcanzado.modo : modoGlobal;
        }

        const tieneDoc = item.precios.doc && item.precios.doc > 0;
        if (modoPrecio === "DOC" && !tieneDoc) {
            modoPrecio = "MAY";
        }

        const precioAnterior = item.precio_aplicado;
        item.modo_resuelto = modoPrecio;
        item.precio_por_cantidad = null;

        if (modoPrecio === "MEN") item.precio_aplicado = item.precios.men;
        else if (modoPrecio === "MAY") item.precio_aplicado = item.precios.may;
        else if (modoPrecio === "DOC") item.precio_aplicado = item.precios.doc;
        else if (modoPrecio.startsWith("PC")) {
            const e = escalones.find(x => x.modo === modoPrecio);
            item.precio_aplicado = e.precio;
            item.precio_por_cantidad = e.pc;
        }
        else item.precio_aplicado = item.precios.men;

        if (precioAnterior !== item.precio_aplicado) {
            console.log(`[POS:precios]   "${item.nombre}" modo=${modoPrecio} precio: $${precioAnterior.toFixed(2)} → $${item.precio_aplicado.toFixed(2)}`);
        }
    });
}
