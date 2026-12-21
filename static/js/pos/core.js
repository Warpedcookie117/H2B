// core.js — Estado global del POS

console.log("[POS:core] Módulo cargado");

// ============================================================
// 1. Estado global del carrito
// ============================================================

export let carrito = [];


// ============================================================
// 2. Estado del descuento
// ============================================================

export let descuentoPct = 0;   // 0, 5, 10 o 15 — porcentaje del descuento activo

export function setDescuentoPct(pct) {
    console.log(`[POS:core] setDescuentoPct: ${pct}`);
    descuentoPct = pct;
}

export function resetDescuento() {
    console.log("[POS:core] resetDescuento");
    descuentoPct = 0;
}


// ============================================================
// 3. Totales dinámicos (FUNCIONES REALES)
// ============================================================

export function totalSinDescuento() {
    const total = carrito.reduce((acc, p) => acc + p.precio_aplicado * p.cantidad, 0);
    return total;
}

// Pesos → centavos enteros. Sin esto, $9.00 menos 15% daba 7.6499999 y el
// pago exacto de $7.65 se rechazaba. MISMO redondeo que _centavos() de
// ventas/services/pos_service.py: si cambia uno, cambia el otro.
export function centavos(monto) {
    return Math.floor((Number(monto) || 0) * 100 + 0.5);
}

export function totalConDescuento() {
    const subtotal = centavos(totalSinDescuento());
    const descuento = Math.floor(subtotal * descuentoPct / 100 + 0.5);
    return (subtotal - descuento) / 100;
}


// ============================================================
// 3b. Formato de moneda (miles con ",", decimales con ".")
// ============================================================

const _formatoMoneda = new Intl.NumberFormat("es-MX", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
});

export function formatearMoneda(valor) {
    return _formatoMoneda.format(valor || 0);
}

// Inverso de formatearMoneda: convierte lo que haya en un input (con o sin
// comas de miles) de vuelta a número, para inputs de texto con formato en vivo.
export function parsearMonto(valor) {
    if (typeof valor !== "string") return Number(valor) || 0;
    return parseFloat(valor.replace(/,/g, "")) || 0;
}


// ============================================================
// 4. Normalizador (buscador)
// ============================================================

export function normalizar(txt) {
    return txt
        .toLowerCase()
        .normalize("NFD")
        .replace(/[̀-ͯ]/g, "");
}


// ============================================================
// 5. CSRF cookie
// ============================================================

export function getCookie(name) {
    let cookieValue = null;
    if (document.cookie && document.cookie !== "") {
        const cookies = document.cookie.split(";");
        for (let cookie of cookies) {
            cookie = cookie.trim();
            if (cookie.startsWith(name + "=")) {
                cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
            }
        }
    }
    return cookieValue;
}


// ============================================================
// 6. Callback para notificar cambios del carrito
// ============================================================

export let onCarritoActualizado = () => {};

export function setOnCarritoActualizado(fn) {
    console.log("[POS:core] setOnCarritoActualizado registrado");
    onCarritoActualizado = fn;
}


// ============================================================
// 7. ID del último producto NUEVO agregado (para highlight)
// ============================================================

export let lastAddedId = null;

export function setLastAddedId(id) {
    lastAddedId = id;
}

export function clearLastAddedId() {
    lastAddedId = null;
}
