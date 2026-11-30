// devolucion.js — Elegir las piezas que el cliente regresa de un ticket
//
// Lo usan los dos flujos (solo la dueña los ve):
//   - "Paga con ticket" (modal de pago): el saldo a favor paga lo nuevo.
//   - "Devolver dinero" (menú ¿Estresao?): se le regresa el dinero.
// Se escribe el número del ticket, se tocan las piezas que regresa (cada
// toque suma 1) y abajo se ve el saldo a favor. Ese saldo aquí es solo un
// estimado mientras eligen: el monto bueno lo da el servidor (/credito/).
//
// Nombres y fotos vienen de la BD → todo con createElement + textContent.

import { formatearMoneda, getCookie } from "./core.js";
import { colorDuena } from "./reparto.js";

console.log("[POS:devolucion] Módulo cargado");

const MODOS = {
    cambio:   { titulo: "Paga con ticket", ocupado: "Calculando..." },
    devolver: { titulo: "Devolver dinero", ocupado: "Devolviendo..." },
};

let _els = null;          // elementos del modal (se buscan una vez)
let _estado = null;       // la apertura actual; null = cerrado
let _peticion = 0;        // descarta respuestas de una búsqueda anterior


// ============================================================
// 1. Helpers
// ============================================================

function _num(valor) {
    const n = Number(valor);
    return Number.isFinite(n) ? n : 0;
}

function _entero(valor) {
    const n = parseInt(valor, 10);
    return Number.isFinite(n) && n > 0 ? n : 0;
}

function _dinero(valor) {
    return `$${formatearMoneda(_num(valor))}`;
}

function _el(tag, clase, texto) {
    const el = document.createElement(tag);
    if (clase) el.className = clase;
    if (texto !== undefined && texto !== null) el.textContent = String(texto);
    return el;
}

function _boton(clase, texto, etiqueta) {
    const b = _el("button", clase, texto);
    b.type = "button";
    if (etiqueta) b.setAttribute("aria-label", etiqueta);
    return b;
}

// El texto de error que manda el servidor ({errors: [...]} o {message})
export function mensajeDeError(data, status) {
    const errores = Array.isArray(data?.errors)
        ? data.errors.filter(e => typeof e === "string" && e.trim())
        : [];
    if (errores.length) return errores.join(" ");
    if (typeof data?.message === "string" && data.message.trim()) return data.message;
    if (status === 403) return "Esto solo lo puede hacer la dueña.";
    return "Algo falló. Intenta otra vez.";
}

// URL del template con el ticket puesto (las de pos.html traen un 0)
function _url(plantilla, ventaId) {
    return String(plantilla || "").replace("/0/", `/${ventaId}/`);
}

async function _pedir(url, cuerpo) {
    const opciones = {
        method: cuerpo ? "POST" : "GET",
        headers: { "Accept": "application/json", "X-CSRFToken": getCookie("csrftoken") },
    };
    if (cuerpo) {
        opciones.headers["Content-Type"] = "application/json";
        opciones.body = JSON.stringify(cuerpo);
    }
    let resp;
    try {
        resp = await fetch(url, opciones);
    } catch (e) {
        console.warn("[POS:devolucion] sin conexión:", e);
        return { ok: false, error: "No hay conexión con el servidor. Intenta otra vez." };
    }
    let data = null;
    try { data = await resp.json(); } catch { /* respuesta sin JSON */ }
    console.log(`[POS:devolucion] ${opciones.method} ${url} → ${resp.status}`, data);
    if (resp.ok && data?.success === true) return { ok: true, data };
    return { ok: false, error: mensajeDeError(data, resp.status) };
}


// ============================================================
// 2. Estado: cuántas piezas regresa de cada renglón
// ============================================================

function _disponibles(r) {
    return Math.max(0, Math.trunc(_num(r.disponibles)));
}

function _elegidas(r) {
    return _estado?.elegidas.get(r.detalle_id) || 0;
}

function _poner(r, n) {
    const tope = _disponibles(r);
    const valor = Math.min(tope, Math.max(0, n));
    _estado.elegidas.set(r.detalle_id, valor);
    _pintarCard(r);
    _pintarPie();
}

// Lo que regresa, como lo pide el servidor
function _renglonesElegidos() {
    const lista = [];
    _estado.elegidas.forEach((cantidad, detalle_id) => {
        if (cantidad > 0) lista.push({ detalle_id, cantidad });
    });
    return lista;
}

// Estimado local (el servidor tiene la última palabra)
function _saldoEstimado() {
    return _estado.renglones.reduce((s, r) => {
        if (r.tipo === "regalo") return s;
        return s + _elegidas(r) * _num(r.precio_pieza);
    }, 0);
}


// ============================================================
// 3. Pintar
// ============================================================

function _error(msg) {
    _els.error.textContent = msg || "";
    _els.error.hidden = !msg;
}

// Ticket 123 · 12/11/2026 14:30 · Caja 1 · $150.00
function _pintarTicket() {
    const t = _estado.ticket;
    if (!t) { _els.ticket.hidden = true; return; }
    const partes = [`Ticket ${t.id}`];
    if (t.fecha) partes.push(String(t.fecha));
    if (t.caja) partes.push(String(t.caja));
    partes.push(_dinero(t.total));
    _els.ticket.textContent = partes.join(" · ");
    _els.ticket.hidden = false;
}

function _card(r) {
    const disp = _disponibles(r);
    const card = _el("div", "pos-devol-card");
    card.style.setProperty("--pos-franja", r.duena ? colorDuena(r.duena) : "var(--pos-negro)");

    const cuerpo = _el("div", "pos-devol-card__cuerpo");
    if (typeof r.foto === "string" && r.foto) {
        const img = _el("img", "pos-devol-card__foto");
        img.src = r.foto;
        img.alt = "";
        img.loading = "lazy";
        img.decoding = "async";
        cuerpo.append(img);
    }
    const info = _el("div", "pos-devol-card__info");
    info.append(_el("p", "pos-devol-card__nombre", r.nombre || "(sin nombre)"));
    if (r.presentacion) info.append(_el("p", "pos-devol-card__pres", r.presentacion));
    info.append(_el("p", "pos-devol-card__dato",
        r.tipo === "regalo" ? "Fue regalo: $0.00" : `Pagó ${_dinero(r.precio_pieza)} c/u`));
    const vendidas = Math.trunc(_num(r.vendidas));
    const devueltas = Math.trunc(_num(r.devueltas));
    let llevo = `Se llevó ${vendidas}`;
    if (devueltas > 0 && disp > 0) llevo += ` · ya regresó ${devueltas}`;
    info.append(_el("p", "pos-devol-card__dato", llevo));
    cuerpo.append(info);
    card.append(cuerpo);

    const refs = { card };

    if (disp === 0) {
        card.classList.add("pos-devol-card--apagada");
        card.append(_el("p", "pos-devol-card__ya", "Ya lo regresaron"));
        return refs;
    }

    // Tocar la tarjeta suma 1 (los botones de adentro hacen lo suyo)
    card.addEventListener("click", (e) => {
        if (e.target.closest("button")) return;
        _poner(r, _elegidas(r) + 1);
    });

    const controles = _el("div", "pos-devol-card__controles");
    const menos = _boton("pos-devol-card__btn", "-", "Una menos");
    const numero = _el("span", "pos-devol-card__num", "0");
    const mas = _boton("pos-devol-card__btn", "+", "Una más");
    const todo = _boton("pos-devol-card__todo", "Regresa todo");
    menos.addEventListener("click", () => _poner(r, _elegidas(r) - 1));
    mas.addEventListener("click", () => _poner(r, _elegidas(r) + 1));
    todo.addEventListener("click", () => _poner(r, disp));
    controles.append(menos, numero, mas, todo);
    card.append(controles);

    Object.assign(refs, { numero, menos, mas, todo });
    return refs;
}

function _pintarCard(r) {
    const refs = _estado.cards.get(r.detalle_id);
    if (!refs?.numero) return;
    const n = _elegidas(r);
    const disp = _disponibles(r);
    refs.numero.textContent = String(n);
    refs.menos.disabled = n <= 0;
    refs.mas.disabled = n >= disp;
    refs.todo.disabled = n >= disp;
    refs.card.classList.toggle("pos-devol-card--elegida", n > 0);
}

function _pintarLista() {
    _els.lista.replaceChildren();
    _estado.cards = new Map();
    if (!_estado.renglones.length) {
        _els.lista.append(_el("p", "pos-devol-vacio", "Este ticket no tiene nada que regresar."));
        return;
    }
    _estado.renglones.forEach(r => {
        const refs = _card(r);
        _estado.cards.set(r.detalle_id, refs);
        _els.lista.append(refs.card);
        _pintarCard(r);
    });
}

// SALDO A FAVOR $X y el botón final (Listo / Devolver $X)
function _pintarPie(montoServidor = null) {
    const hayTicket = Boolean(_estado.ticket);
    _els.saldo.hidden = !hayTicket;
    _els.confirmar.hidden = !hayTicket;
    if (!hayTicket) return;

    const monto = montoServidor ?? _saldoEstimado();
    _els.saldoMonto.textContent = _dinero(monto);
    const hayPiezas = _renglonesElegidos().length > 0;
    if (!_estado.ocupado) {
        _els.confirmar.disabled = !hayPiezas;
        _els.confirmar.textContent = _estado.modo === "devolver" ? `Devolver ${_dinero(monto)}` : "Listo";
    }
}

function _ocupado(si) {
    _estado.ocupado = si;
    _els.confirmar.disabled = si;
    _els.buscarBtn.disabled = si;
    _els.lista.classList.toggle("pos-devol-lista--ocupada", si);
    if (si) _els.confirmar.textContent = MODOS[_estado.modo].ocupado;
    else _pintarPie();
}


// ============================================================
// 4. Acciones
// ============================================================

async function _buscar() {
    if (!_estado || _estado.ocupado) return;
    const numero = _entero(_els.numero.value.replace(/\D/g, ""));
    if (!numero) {
        _error("Escribe el número del ticket.");
        _els.numero.focus();
        return;
    }
    _error(null);
    _estado.ticket = null;
    _estado.renglones = [];
    _estado.elegidas = new Map();
    _els.lista.replaceChildren();
    _pintarTicket();
    _pintarPie();

    const peticion = ++_peticion;
    _els.buscarBtn.disabled = true;
    _els.buscarBtn.textContent = "Buscando...";
    const res = await _pedir(_url(_els.modal.dataset.urlTicket, numero));
    if (!_estado || peticion !== _peticion) return;   // se cerró o se buscó otro
    _els.buscarBtn.disabled = false;
    _els.buscarBtn.textContent = "Buscar";

    if (!res.ok) {
        _error(res.error);
        _els.numero.select();
        return;
    }
    const t = res.data.ticket && typeof res.data.ticket === "object" ? res.data.ticket : {};
    _estado.ventaId = Number.isInteger(t.id) ? t.id : numero;
    _estado.ticket = { ...t, id: _estado.ventaId };
    _estado.renglones = (Array.isArray(res.data.renglones) ? res.data.renglones : [])
        .filter(r => r && Number.isInteger(r.detalle_id));
    _pintarTicket();
    _pintarLista();
    _pintarPie();
}

async function _confirmar() {
    if (!_estado || _estado.ocupado || !_estado.ticket) return;
    const renglones = _renglonesElegidos();
    if (!renglones.length) {
        _error("Toca las piezas que regresa.");
        return;
    }
    _error(null);
    const estado = _estado;
    _ocupado(true);

    // Cambio: el saldo bueno lo da el servidor
    let credito = null;
    if (estado.modo === "cambio") {
        const res = await _pedir(_url(_els.modal.dataset.urlCredito, estado.ventaId), { renglones });
        if (_estado !== estado) return;
        if (!res.ok) {
            _ocupado(false);
            _error(res.error);
            return;
        }
        credito = Math.max(0, _num(res.data.credito));
        _els.saldoMonto.textContent = _dinero(credito);
    }

    let error = null;
    try {
        error = await estado.onConfirmar({
            ventaId: estado.ventaId,
            ticket: estado.ticket,
            renglones,
            credito,
        });
    } catch (e) {
        console.error("[POS:devolucion] onConfirmar", e);
        error = "Algo falló. Intenta otra vez.";
    }
    if (_estado !== estado) return;
    if (error) {
        _ocupado(false);
        _error(error);
        return;
    }
    cerrarSelectorDevolucion();
}


// ============================================================
// 5. Abrir / cerrar
// ============================================================

function _init() {
    if (_els) return true;
    const modal = document.getElementById("modal-devolucion");
    if (!modal) return false;
    _els = {
        modal,
        titulo:     document.getElementById("devol-titulo"),
        form:       document.getElementById("devol-buscar"),
        numero:     document.getElementById("devol-numero"),
        buscarBtn:  document.getElementById("devol-buscar-btn"),
        error:      document.getElementById("devol-error"),
        ticket:     document.getElementById("devol-ticket"),
        lista:      document.getElementById("devol-lista"),
        saldo:      document.getElementById("devol-saldo"),
        saldoMonto: document.getElementById("devol-saldo-monto"),
        confirmar:  document.getElementById("devol-confirmar"),
        cancelar:   document.getElementById("devol-cancelar"),
    };

    // Enter en el número = Buscar
    _els.form.addEventListener("submit", (e) => { e.preventDefault(); _buscar(); });
    _els.numero.addEventListener("input", () => {
        const limpio = _els.numero.value.replace(/\D/g, "");
        if (limpio !== _els.numero.value) _els.numero.value = limpio;
    });
    _els.confirmar.addEventListener("click", _confirmar);
    _els.cancelar.addEventListener("click", cerrarSelectorDevolucion);

    // Que el escáner global del POS no se coma lo que se teclea aquí, ni
    // que un clic devuelva el foco al campo de escaneo (como #modal-compraste).
    modal.addEventListener("keydown", (e) => {
        e.stopPropagation();
        if (e.key === "Escape") { e.preventDefault(); cerrarSelectorDevolucion(); }
    });
    modal.addEventListener("click", (e) => {
        e.stopPropagation();
        if (e.target === modal && !_estado?.ocupado) cerrarSelectorDevolucion();
    });
    return true;
}

// modo: "cambio" | "devolver"
// onConfirmar({ventaId, ticket, renglones, credito}) → null si salió bien
// (se cierra), o el texto del error para mostrarlo aquí mismo.
export function abrirSelectorDevolucion({ modo, onConfirmar }) {
    if (!_init()) {
        console.warn("[POS:devolucion] falta #modal-devolucion en pos.html");
        return;
    }
    const m = MODOS[modo] ? modo : "cambio";
    console.log(`[POS:devolucion] abrir → modo=${m}`);
    _peticion++;
    _estado = {
        modo: m,
        onConfirmar: typeof onConfirmar === "function" ? onConfirmar : async () => null,
        ventaId: null,
        ticket: null,
        renglones: [],
        elegidas: new Map(),
        cards: new Map(),
        ocupado: false,
        foco: document.activeElement,
    };
    _els.titulo.textContent = MODOS[m].titulo;
    _els.numero.value = "";
    _els.buscarBtn.disabled = false;
    _els.buscarBtn.textContent = "Buscar";
    _els.lista.replaceChildren();
    _els.lista.classList.remove("pos-devol-lista--ocupada");
    _error(null);
    _pintarTicket();
    _pintarPie();
    _els.modal.classList.remove("pos-modal--hidden");
    setTimeout(() => _els.numero.focus(), 50);
}

export function cerrarSelectorDevolucion() {
    if (!_els || !_estado) return;
    console.log("[POS:devolucion] cerrar");
    const foco = _estado.foco;
    _estado = null;
    _peticion++;
    _els.modal.classList.add("pos-modal--hidden");
    _els.lista.replaceChildren();
    if (foco && foco.isConnected && typeof foco.focus === "function" && !foco.disabled) {
        foco.focus();
    }
}
