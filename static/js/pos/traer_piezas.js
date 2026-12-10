// traer_piezas.js — Cuando ya no hay ni en piso ni en bodega.
//
// 1. Al pasarse de lo que hay, se piden las existencias FRESCAS del producto
//    (el stock de bodega en pantalla es el de cuando se abrió el POS): si con
//    eso alcanza, el banner se corrige solo y se puede cobrar.
// 2. Si sigue faltando y hay piezas en otras ubicaciones, se abre el modal
//    "Traer piezas a Piso": foto, de dónde, cuántas. Al pasar las piezas, el
//    Piso sube y la venta ya se puede cobrar.

import { carrito, getCookie, onCarritoActualizado } from "./core.js";
import { faltantes, piezasEnLaCuenta } from "./existencias.js";

const URL_EXISTENCIAS = "/ventas/pos/existencias/";   // + <id>/

const otrasPorProducto = new Map();   // producto_id → [{id, nombre, piezas}] (undefined = buscando)
const revisadoCon = new Map();        // producto_id → piezas en la cuenta la última vez que se revisó
const enCamino = new Set();

let avisar = () => {};
let els = null;
let estado = null;   // { productoId, faltan, otras, origenId, pisoId }

// ------------------------------------------------------------
// Existencias
// ------------------------------------------------------------

async function pedirExistencias(productoId) {
    const resp = await fetch(`${URL_EXISTENCIAS}${productoId}/`, {
        headers: { "Accept": "application/json", "X-Requested-With": "XMLHttpRequest" },
        credentials: "same-origin",
    });
    const tipo = resp.headers.get("content-type") || "";
    if (!tipo.includes("application/json")) throw new Error("Se venció tu sesión. Recarga la página.");
    const datos = await resp.json();
    if (!resp.ok) throw new Error(datos.error || "No se pudo revisar el inventario.");
    return datos;
}

function aplicarExistencias(productoId, ex) {
    const piso = ex.piso.piezas;
    const bodega = ex.bodega ? ex.bodega.piezas : 0;
    carrito
        .filter((i) => i.id === productoId && !i.es_regalo && !i.es_servicio)
        .forEach((i) => { i.stock_piso = piso; i.stock_bodega = bodega; });
    const card = document.querySelector(`.producto-item[data-id="${productoId}"]`);
    if (card) {
        card.dataset.stockPiso = piso;
        card.dataset.stockBodega = bodega;
    }
    otrasPorProducto.set(productoId, ex.otras);
}

/** Para el banner: undefined = todavía buscando; [] = no hay en otro lado. */
export function otrasUbicaciones(productoId) {
    return otrasPorProducto.get(productoId);
}

function otroModalAbierto() {
    return [...document.querySelectorAll(".pos-modal:not(.pos-modal--hidden)")].some((m) => m.id !== "modal-traer")
        || document.getElementById("modal-servicio")?.style.display === "flex"
        || document.getElementById("modal-cobro-rapido")?.style.display === "flex";
}

async function revisar(productoId, { abrir }) {
    if (enCamino.has(productoId)) return;
    enCamino.add(productoId);
    try {
        const ex = await pedirExistencias(productoId);
        aplicarExistencias(productoId, ex);
        onCarritoActualizado();   // el banner se repinta con los números frescos
        const falta = faltantes(carrito).get(productoId);
        if (falta && ex.otras.length && abrir && !otroModalAbierto()) abrirModal(ex, falta.faltan);
    } catch (err) {
        console.warn("[POS:traer] no se pudo revisar existencias:", err);
        otrasPorProducto.set(productoId, []);
        onCarritoActualizado();
        avisar(err.message, "error");
    } finally {
        enCamino.delete(productoId);
    }
}

/**
 * Se llama después de pintar la cuenta. Revisa (una vez por cada pieza de
 * más) los productos a los que ya no les alcanza, y abre el modal solo.
 */
export function revisarFaltantes() {
    const f = faltantes(carrito);
    for (const id of [...revisadoCon.keys()]) {
        if (!f.has(id)) {
            revisadoCon.delete(id);
            otrasPorProducto.delete(id);
        }
    }
    f.forEach((_, id) => {
        const piezas = piezasEnLaCuenta(carrito, id);
        if ((revisadoCon.get(id) ?? 0) >= piezas) return;
        revisadoCon.set(id, piezas);
        revisar(id, { abrir: true });
    });
}

/** Botón "Traer de otra ubicación" del banner. */
export function abrirTraerPiezas(productoId) {
    revisar(productoId, { abrir: true });
}

// ------------------------------------------------------------
// Modal
// ------------------------------------------------------------

function disponible() {
    return estado.otras.find((o) => o.id === estado.origenId)?.piezas || 0;
}

function cantidadEscrita() {
    const n = parseInt(els.cantidad.value, 10);
    return Number.isFinite(n) ? n : 0;
}

/** El número de abajo de la foto: lo que va quedando en esa ubicación. */
function pintarQuedan() {
    const disp = disponible();
    let n = cantidadEscrita();
    if (n > disp) {             // no se puede pasar más de lo que hay
        n = disp;
        els.cantidad.value = disp;
    }
    const quedan = Math.max(0, disp - Math.max(0, n));
    els.quedan.textContent = quedan;
    els.quedan.classList.toggle("pos-traer-quedan__num--cero", quedan === 0);
    els.quedanDonde.textContent = estado.otras.find((o) => o.id === estado.origenId)?.nombre || "";
    els.menos.disabled = n <= 1;
    els.mas.disabled = n >= disp;
    els.confirmar.disabled = n < 1 || n > disp;
}

function pintarUbicaciones() {
    els.ubicaciones.innerHTML = "";
    estado.otras.forEach((o) => {
        const label = document.createElement("label");
        label.className = "pos-traer-ubicacion";
        const radio = document.createElement("input");
        radio.type = "radio";
        radio.name = "traer-origen";
        radio.value = o.id;
        radio.checked = o.id === estado.origenId;
        radio.addEventListener("change", () => {
            estado.origenId = o.id;
            els.cantidad.value = Math.min(Math.max(1, cantidadEscrita()), o.piezas);
            pintarQuedan();
        });
        const nombre = document.createElement("span");
        nombre.className = "pos-traer-ubicacion__nombre";
        nombre.textContent = o.nombre;
        const piezas = document.createElement("span");
        piezas.className = "pos-traer-ubicacion__piezas";
        piezas.textContent = `${o.piezas} ${o.piezas === 1 ? "pieza" : "piezas"}`;
        label.append(radio, nombre, piezas);
        els.ubicaciones.appendChild(label);
    });
}

function mostrarError(texto) {
    els.error.textContent = texto;
    els.error.hidden = !texto;
}

function abrirModal(ex, faltan) {
    const mejor = ex.otras[0];   // vienen de más piezas a menos
    estado = { productoId: ex.producto.id, faltan, otras: ex.otras, origenId: mejor.id, pisoId: ex.piso.id };

    els.nombre.textContent = ex.producto.nombre;
    els.aviso.textContent = `Te ${faltan === 1 ? "falta 1 pieza" : `faltan ${faltan} piezas`} para esta venta. Ya no hay ni en Piso ni en Bodega Interna.`;
    if (ex.producto.foto) {
        els.foto.src = ex.producto.foto;
        els.foto.hidden = false;
        els.sinFoto.hidden = true;
    } else {
        els.foto.removeAttribute("src");
        els.foto.hidden = true;
        els.sinFoto.hidden = false;
    }
    pintarUbicaciones();
    els.cantidad.value = Math.min(faltan, mejor.piezas);
    mostrarError("");
    pintarQuedan();

    els.modal.classList.remove("pos-modal--hidden");
    // El foco va a la caja, no al número: si alguien escanea con el modal
    // abierto, el código no se escribe en "cuántas".
    els.caja.focus({ preventScroll: true });
}

function cerrarModal() {
    els.modal.classList.add("pos-modal--hidden");
    estado = null;
}

function bloquear(si) {
    els.confirmar.disabled = si;
    els.confirmar.setAttribute("aria-busy", si ? "true" : "false");
    els.confirmar.textContent = si ? "Pasando..." : "Pasar a Piso";
    els.cancelar.disabled = si;
}

async function confirmar() {
    if (!estado || els.confirmar.disabled) return;
    const cantidad = cantidadEscrita();
    if (cantidad < 1 || cantidad > disponible()) return;

    const datos = new FormData();
    datos.set("producto_id", estado.productoId);
    datos.set("origen_id", estado.origenId);
    datos.set("destino", estado.pisoId);
    datos.set("cantidad", cantidad);

    bloquear(true);
    mostrarError("");
    try {
        const resp = await fetch(els.modal.dataset.urlTransferir, {
            method: "POST",
            body: datos,
            credentials: "same-origin",
            headers: { "X-CSRFToken": getCookie("csrftoken"), "X-Requested-With": "XMLHttpRequest" },
        });
        if (resp.status === 403) throw new Error("Se venció tu sesión. Recarga la página y vuelve a intentar.");
        let r;
        try { r = await resp.json(); } catch { throw new Error("No se pudo pasar. Recarga la página y vuelve a intentar."); }
        if (!r.success) throw new Error((r.errors || ["No se pudo pasar."]).join(" "));

        const productoId = estado.productoId;
        carrito
            .filter((i) => i.id === productoId && !i.es_regalo && !i.es_servicio)
            .forEach((i) => { i.stock_piso = r.cantidad_destino; });
        revisadoCon.delete(productoId);
        otrasPorProducto.delete(productoId);
        cerrarModal();
        onCarritoActualizado();
        avisar(`Listo. Pasaste ${cantidad} ${cantidad === 1 ? "pieza" : "piezas"} de ${r.origen_nombre} a Piso.`, "ok");
    } catch (err) {
        mostrarError(err.message);
    } finally {
        bloquear(false);
        if (estado) pintarQuedan();
    }
}

export function initTraerPiezas({ avisar: fnAvisar } = {}) {
    const modal = document.getElementById("modal-traer");
    if (!modal) return;
    if (fnAvisar) avisar = fnAvisar;
    const $ = (id) => document.getElementById(id);
    els = {
        modal,
        caja: modal.querySelector(".pos-traer"),
        aviso: $("traer-aviso"),
        nombre: $("traer-nombre"),
        foto: $("traer-foto"),
        sinFoto: $("traer-sin-foto"),
        quedan: $("traer-quedan"),
        quedanDonde: $("traer-quedan-donde"),
        ubicaciones: $("traer-ubicaciones"),
        cantidad: $("traer-cantidad"),
        menos: $("traer-menos"),
        mas: $("traer-mas"),
        error: $("traer-error"),
        cancelar: $("traer-cancelar"),
        confirmar: $("traer-confirmar"),
    };

    els.cantidad.addEventListener("input", pintarQuedan);
    els.cantidad.addEventListener("blur", () => {
        if (cantidadEscrita() < 1) els.cantidad.value = Math.min(1, disponible());
        pintarQuedan();
    });
    els.cantidad.addEventListener("keydown", (e) => {
        // Enter NO confirma: un escaneo trae su propio Enter.
        if (e.key === "Enter") e.preventDefault();
    });
    els.menos.addEventListener("click", () => {
        els.cantidad.value = Math.max(1, cantidadEscrita() - 1);
        pintarQuedan();
    });
    els.mas.addEventListener("click", () => {
        els.cantidad.value = Math.min(disponible(), cantidadEscrita() + 1);
        pintarQuedan();
    });
    els.cancelar.addEventListener("click", cerrarModal);
    els.confirmar.addEventListener("click", confirmar);
    modal.addEventListener("click", (e) => { if (e.target === modal && !els.cancelar.disabled) cerrarModal(); });
    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && estado && !els.cancelar.disabled) cerrarModal();
    });
}
