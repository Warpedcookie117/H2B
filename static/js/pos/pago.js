// pago.js — Lógica pura del pago

import { carrito, centavos, totalConDescuento, descuentoPct, formatearMoneda } from "./core.js";
import { getCookie } from "./core.js";
import { limpiarCarrito } from "./carrito.js";
import { mensajeDeError } from "./devolucion.js";
import { faltantes } from "./existencias.js";

console.log("[POS:pago] Módulo cargado");

// Billete más grande disponible (MXN). Si el efectivo por cobrar es menor
// a este monto, no tiene sentido recibir más que un billete de este valor.
const BILLETE_MAXIMO = 1000;

// Tope del efectivo: lo que falta por cobrar + un billete grande. El cliente
// junta billetes como puede (ej. cuenta de $993 pagada con 500+200+200+200 =
// $1,100) y eso se vale; lo que se atrapa es un cero de más (ej. $11,000).
const topeEfectivo = (restante) => Math.max(0, restante) + BILLETE_MAXIMO;

// Idempotency key — se regenera ANTES de cada intento de pago.
// Doble-tap o retry de red comparten el mismo UUID hasta que la venta
// se confirme exitosa. Tras venta exitosa se genera uno nuevo para la
// próxima venta del mismo turno (sin necesidad de recargar el POS).
let _idempotencyKey = null;
function nuevoIdempotencyKey() {
    _idempotencyKey = (crypto.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`);
    return _idempotencyKey;
}
function obtenerIdempotencyKey() {
    if (!_idempotencyKey) nuevoIdempotencyKey();
    return _idempotencyKey;
}

// ============================================================
// 0. Ticket de cambio (solo la dueña): el saldo a favor de un ticket paga
//    como si fuera dinero. {venta_id, renglones:[{detalle_id, cantidad}], credito}
//    El crédito lo calculó el servidor (/credito/). Uno solo por venta.
// ============================================================

let _ticketCambio = null;

const _centavos = (n) => centavos(n) / 100;

export function ticketCambio() {
    return _ticketCambio;
}

export function setTicketCambio({ venta_id, renglones, credito }) {
    _ticketCambio = {
        venta_id,
        renglones: renglones.map(r => ({ detalle_id: r.detalle_id, cantidad: r.cantidad })),
        credito: Math.max(0, Number(credito) || 0),
    };
    console.log("[POS:pago] ticket de cambio aplicado:", _ticketCambio);
}

export function limpiarTicketCambio() {
    if (!_ticketCambio) return;
    console.log(`[POS:pago] ticket de cambio quitado (${_ticketCambio.venta_id})`);
    _ticketCambio = null;
}

// Lo que falta cobrar en efectivo/tarjeta. Sin ticket: el total de siempre.
export function porCobrar() {
    const total = totalConDescuento();
    if (!_ticketCambio) return total;
    return Math.max(0, _centavos(total - _ticketCambio.credito));
}

// ¿El ticket ya paga todo? (no se cobra nada)
export function ticketCubreTodo() {
    return Boolean(_ticketCambio) && porCobrar() <= 0;
}

// Lo que el ticket vale de más que lo nuevo (se le devuelve al cliente)
export function sobranteTicket() {
    if (!_ticketCambio) return 0;
    return Math.max(0, _centavos(_ticketCambio.credito - totalConDescuento()));
}

export let onPagoError = () => {};
export let onPagoExito = () => {};
export let onPagoIniciado = () => {};
export let onPagoProcesado = () => {};

export function setPagoCallbacks({ error, exito, iniciado, procesado }) {
    if (error) onPagoError = error;
    if (exito) onPagoExito = exito;
    if (iniciado) onPagoIniciado = iniciado;
    if (procesado) onPagoProcesado = procesado;
}


// ============================================================
// 1. Validación de stock ANTES de cobrar
// ============================================================

export function validarStock() {
    console.log(`[POS:pago] validarStock — ${carrito.length} items en carrito`);

    if (carrito.length === 0) {
        console.warn("[POS:pago] validarStock FALLÓ — carrito vacío");
        return "No hay productos en el carrito";
    }

    // Misma regla que el servidor (existencias.js): suma los renglones del
    // mismo producto y deja cobrar si alcanza entre piso y bodega.
    for (const [, f] of faltantes(carrito)) {
        console.warn(`[POS:pago] validarStock FALLÓ — "${f.nombre}" faltan ${f.faltan}`);
        const piezas = f.faltan === 1 ? "1 pieza" : `${f.faltan} piezas`;
        return `"${f.nombre}": ya no hay ni en piso ni en bodega, faltan ${piezas}. Pícale a "Traer de otra ubicación".`;
    }

    console.log("[POS:pago] validarStock OK ✓");
    return null;
}


// ============================================================
// 2. Validación del pago
// ============================================================

// Valida los montos en sí (sin importar si ya alcanzan para cubrir el total).
// Se usa tanto en vivo, mientras el cajero escribe, como al confirmar.
export function validarMontosPago(efectivo, tarjeta) {
    const total = porCobrar();

    // La tarjeta nunca da cambio: no puede cobrar más que el total de la cuenta.
    // Esto atrapa el típico error de captura (ej. 20,000 en vez de 2,000).
    if (tarjeta > total) {
        console.warn(`[POS:pago] validarMontosPago FALLÓ — tarjeta ($${tarjeta.toFixed(2)}) mayor al total ($${total.toFixed(2)})`);
        const cuenta = _ticketCambio ? "lo que falta es" : "la cuenta es";
        return `¿Seguro? Pusiste $${formatearMoneda(tarjeta)} en tarjeta y ${cuenta} de $${formatearMoneda(total)} — checa que no se te haya ido un cero de más.`;
    }

    // El efectivo puede pasarse de lo que falta, pero no por más de un billete grande.
    const restanteEfectivo = _centavos(total - tarjeta);
    const tope = topeEfectivo(restanteEfectivo);
    if (efectivo > tope) {
        console.warn(`[POS:pago] validarMontosPago FALLÓ — efectivo ($${efectivo.toFixed(2)}) mayor a $${tope} con solo $${restanteEfectivo.toFixed(2)} por cobrar en efectivo`);
        return `Solo te faltaban $${formatearMoneda(restanteEfectivo)} por cobrar en efectivo — no puedes registrar más de $${formatearMoneda(tope)}. Fíjate bien cuánto dinero te dieron.`;
    }

    return null;
}

export function validarPago(efectivo, tarjeta) {
    // El ticket paga todo: no se cobra nada
    if (ticketCubreTodo()) {
        if (efectivo > 0 || tarjeta > 0) return "El ticket ya paga todo. Deja efectivo y tarjeta en 0.";
        console.log("[POS:pago] validarPago OK ✓ (lo paga el ticket)");
        return null;
    }

    const total = porCobrar();
    const recibido = _centavos(efectivo + tarjeta);
    console.log(`[POS:pago] validarPago → efectivo=${efectivo} tarjeta=${tarjeta} total=${total.toFixed(2)} recibido=${recibido.toFixed(2)}`);

    const errorMontos = validarMontosPago(efectivo, tarjeta);
    if (errorMontos) return errorMontos;

    if (recibido < total) {
        console.warn(`[POS:pago] validarPago FALLÓ — faltan $${(total - recibido).toFixed(2)}`);
        return `Todavía te faltan $${formatearMoneda(total - recibido)} por cobrar para completar el pago.`;
    }

    console.log("[POS:pago] validarPago OK ✓");
    return null;
}


// ============================================================
// 3. Procesar venta (llamar backend)
// ============================================================

// El carrito tal como lo espera el backend (procesar_venta y clip_de_la_venta)
function carritoParaServidor() {
    return carrito.map(p => {
        if (p.es_servicio) return {
            es_servicio:     true,
            nombre_servicio: p.nombre,
            duena_id:        p.duena_id ?? null,   // solo cobro rápido: de quién es
            cantidad:        1,
            precio_aplicado: Number(p.precio_aplicado) || 0,
        };
        if (p.es_regalo) return {
            es_regalo:      true,
            producto_id:    p.id,
            promo_id:       p.promo_id ?? null,
            promo_nombre:   p.promo_nombre,
            cantidad:       Number(p.cantidad) || 1,
            precio_aplicado: 0,
        };
        return {
            producto_id:     p.id,
            cantidad:        Number(p.cantidad) || 1,
            precio_aplicado: Number(p.precio_aplicado) || Number(p.precios?.men) || 0,
            // Media docena / decena / caja: el servidor revisa que sea su
            // precio de la BD. Si una oferta cambió el precio, va como normal.
            precio_por_cantidad_id: (p.precio_por_cantidad && !p.oferta_activa) ? p.precio_por_cantidad.id : null,
        };
    });
}

// En qué Clip se cobra la tarjeta de este carrito (el de la dueña que más
// vende en la cuenta o, si su cajita no alcanza, el de la responsable de
// servicios). Si falla devuelve null y el cobro sigue igual: el servidor
// decide el Clip por su cuenta.
export async function pedirClipDeLaVenta() {
    try {
        const resp = await fetch("/ventas/pos/clip-de-la-venta/", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": getCookie("csrftoken")
            },
            body: JSON.stringify({ carrito: carritoParaServidor() })
        });
        if (!resp.ok) return null;
        const data = await resp.json();
        console.log("[POS:pago] clip de la venta:", data.clip);
        return data.clip ?? null;
    } catch (e) {
        console.warn("[POS:pago] no se pudo saber el Clip:", e);
        return null;
    }
}

// clipEmpleadoId: el Clip que se le mostró a la cajera (ahí pasaron la
// tarjeta); null si no se supo y el servidor lo calcula.
export async function procesarPago(efectivo, tarjeta, clipEmpleadoId = null) {
    console.log(`[POS:pago] procesarPago → efectivo=${efectivo} tarjeta=${tarjeta} descuento=${descuentoPct}%`);

    onPagoIniciado();

    const payload = {
        carrito: carritoParaServidor(),
        pagado_efectivo: Number(efectivo) || 0,
        pagado_tarjeta: Number(tarjeta) || 0,
        descuento_pct: descuentoPct,
        clip_empleado_id: clipEmpleadoId,
        idempotency_key: obtenerIdempotencyKey(),
    };
    if (_ticketCambio) {
        payload.ticket_cambio = {
            venta_id:  _ticketCambio.venta_id,
            renglones: _ticketCambio.renglones,
        };
    }

    console.log("[POS:pago] payload a enviar:", payload);
    console.log("[POS:pago] idempotency_key:", payload.idempotency_key);

    const csrftoken = getCookie("csrftoken");

    try {
        console.log("[POS:pago] enviando POST a /ventas/procesar-venta/...");
        const resp = await fetch("/ventas/procesar-venta/", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": csrftoken
            },
            body: JSON.stringify(payload)
        });

        console.log(`[POS:pago] respuesta HTTP: ${resp.status} ${resp.statusText}`);
        const data = await resp.json();
        console.log("[POS:pago] respuesta JSON:", data);

        onPagoProcesado(data);

        if (data.status === "ok") {
            console.log(`[POS:pago] ✅ VENTA EXITOSA — venta_id=${data.venta_id} total=${data.total_venta} cambio=${data.cambio}`);
            limpiarCarrito();
            limpiarTicketCambio();
            // Venta confirmada — generar nuevo UUID para la siguiente venta.
            // Importante: regenerar SOLO en éxito; si hubo error queremos que
            // el reintento use el mismo UUID (idempotente).
            nuevoIdempotencyKey();
            onPagoExito(data);
        } else {
            console.warn(`[POS:pago] ❌ VENTA RECHAZADA — ${data.message}`);
            onPagoError(data.message || "Error al procesar la venta");
        }

        return data;

    } catch (e) {
        console.error("[POS:pago] ERROR DE RED:", e);
        onPagoError("Error de conexión con el servidor");
        return { status: "error", message: "Error de conexión con el servidor" };
    }
}


// ============================================================
// 4. Devolver dinero (solo la dueña, menú ¿Estresao?)
// ============================================================

// Mismo cuidado que la venta: una llave por cada vez que se abre "Devolver
// dinero". Doble toque o reintento de red usan la misma, así el servidor no
// devuelve dos veces.
let _idemDevolucion = null;

export function nuevaClaveDevolucion() {
    _idemDevolucion = (crypto.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`);
    return _idemDevolucion;
}

// → {ok: true, data} (misma forma que procesar_venta) o {ok: false, error}
export async function procesarDevolucion(ventaId, renglones) {
    if (!_idemDevolucion) nuevaClaveDevolucion();
    const url = document.getElementById("modal-devolucion")?.dataset.urlDevolver;
    if (!url) return { ok: false, error: "Esto solo lo puede hacer la dueña." };

    const payload = { venta_id: ventaId, renglones, idempotency_key: _idemDevolucion };
    console.log("[POS:pago] devolver dinero → payload:", payload);

    try {
        const resp = await fetch(url, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": getCookie("csrftoken")
            },
            body: JSON.stringify(payload)
        });
        let data = null;
        try { data = await resp.json(); } catch { /* respuesta sin JSON */ }
        console.log(`[POS:pago] devolver dinero ← HTTP ${resp.status}`, data);

        const ok = resp.ok && (String(data?.status).toLowerCase() === "ok" || data?.success === true);
        if (!ok) return { ok: false, error: mensajeDeError(data, resp.status) };

        _idemDevolucion = null;   // la próxima devolución lleva llave nueva
        return { ok: true, data };
    } catch (e) {
        console.error("[POS:pago] devolver dinero — ERROR DE RED:", e);
        return { ok: false, error: "No hay conexión con el servidor. Intenta otra vez." };
    }
}
