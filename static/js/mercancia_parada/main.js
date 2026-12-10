/*
 * Mercancía parada — punto de entrada. Solo arma las piezas y las conecta:
 *   filtros + tipo de producto → api → gráfica / tabla / hoja / totales
 *   en vivo (WebSocket) → actualiza un producto y al rato recarga callado
 *   exportar → Excel / PDF
 */
import { pedirMercancia } from "./api.js";
import { crearCargando } from "./cargando.js";
import { crearEnVivo } from "./en_vivo.js";
import { exportarExcel } from "./exportar/excel.js";
import { svgAPng } from "./exportar/imagen.js";
import { exportarPDF } from "./exportar/pdf.js";
import { fichaHTML } from "./ficha.js";
import { crearFiltros } from "./filtros.js";
import { numero, periodo as textoPeriodo } from "./formato.js";
import { crearGlobo } from "./globo.js";
import { crearGrafica } from "./grafica.js";
import { crearHoja } from "./hoja.js";
import { crearInterruptorTabla, crearTabla } from "./tabla.js";
import { crearFiltroTipo } from "./tipo_producto.js";

// Tras un cambio en vivo se vuelve a pedir la lista (ya con lo vendido),
// pero esperando a que se calme: en caja pasan varias piezas seguidas.
const RECARGA_EN_VIVO_MS = 8000;
const LIMITE_EXPORTAR = 3000;   // = LIMITE_MAXIMO del servidor

function iniciar() {
  const raiz = document.getElementById("mercancia-parada");
  if (!raiz) return;
  const $ = (sel) => raiz.querySelector(sel);
  const url = raiz.dataset.api;
  const esTactil = window.matchMedia("(hover: none), (pointer: coarse)").matches;

  // La hoja es position:fixed: va directo en <body> para que ningún
  // contenedor con transform u overflow la recorte.
  const hojaEl = document.getElementById("mp-hoja");
  document.body.appendChild(hojaEl);

  let datos = null;
  let peticion = null;
  let relojRecarga = null;
  let recargaPendiente = false;

  const opcionesFicha = () => ({ hoy: datos?.hoy, conDuena: datos?.alcance !== "mios" });
  const filtrosMostrados = () => ({
    alcance: datos.alcance,
    desde: datos.desde,
    hasta: datos.hasta,
    nuevos: datos.incluir_nuevos,
    limite: datos.limite,
    tipo: datos.tipoPedido,
  });

  const hoja = crearHoja(hojaEl, { fichaHTML: (p) => fichaHTML(p, { ...opcionesFicha(), enHoja: true }) });
  const grafica = crearGrafica($("#mp-grafica"), {
    esTactil,
    fichaHTML: (p) => fichaHTML(p, opcionesFicha()),
    alSeleccionar: (p) => hoja.abrir(p),
  });
  const tabla = crearTabla($("#mp-tabla-cuerpo"));
  const cargando = crearCargando($("#mp-cargando"), $("#mp-lienzo"));
  const filtros = crearFiltros(raiz, { alCambiar: () => cargar() });
  const tipo = crearFiltroTipo($("#mp-tipo"), { alCambiar: () => cargar() });
  const leerFiltros = () => ({ ...filtros.leer(), tipo: tipo.leer() });
  crearGlobo($("#mp-tipo-que-es"), $("#mp-tipo-explica"));
  const vivo = crearEnVivo({ alCambiarPiezas: cambioDePiezas, alCambiarEstado: pintarEstadoVivo });
  crearInterruptorTabla($("#mp-ver-tabla"), $("#mp-plegable"), {
    alPrender: () => {
      // Se vuelve a pintar para que los renglones entren con su animación.
      if (datos) tabla.pintar(datos.productos, opcionesFicha());
      const caja = $("#mp-plegable").getBoundingClientRect();
      if (caja.top > window.innerHeight - 120) {
        setTimeout(() => $("#mp-plegable").scrollIntoView({ behavior: "smooth", block: "start" }), 150);
      }
    },
  });

  // ---------------- Avisos ----------------
  const aviso = $("#mp-aviso");
  function mostrarAviso(texto, conReintento = false) {
    aviso.querySelector("[data-texto]").textContent = texto;
    aviso.querySelector("[data-reintentar]").hidden = !conReintento;
    aviso.hidden = false;
  }
  function ocultarAviso() {
    aviso.hidden = true;
  }
  aviso.querySelector("[data-reintentar]").addEventListener("click", () => cargar());

  function pintarEstadoVivo(estado) {
    const el = $("#mp-vivo");
    el.dataset.estado = estado;
    el.querySelector("[data-texto]").textContent = estado === "conectado" ? "En vivo" : "Reconectando...";
  }

  function pintarTotales() {
    $("#mp-total-productos").textContent = numero(datos.total_productos);
    $("#mp-total-piezas").textContent = numero(datos.total_piezas);
    const deTipo = datos.tipoPedido?.texto ? ` · ${datos.tipoPedido.texto}` : "";
    $("#mp-rango").textContent = `Sin ventas del ${textoPeriodo(datos.desde, datos.hasta)}${deTipo}`;
    const n = datos.productos.length;
    $("#mp-viendo").textContent = !n
      ? ""
      : n < datos.total_productos
        ? `Viendo ${n} de ${numero(datos.total_productos)} productos. Pícale al + para ver más.`
        : `Viendo ${n === 1 ? "el único producto" : `los ${n} productos`}.`;
  }

  function pintarDesliza() {
    $("#mp-desliza").dataset.visible = grafica.haySobrante() ? "true" : "false";
  }

  function pintarTodo({ silencioso = false } = {}) {
    filtros.sincronizar(datos);
    pintarTotales();
    if (datos.productos.length) {
      ocultarAviso();
      try {
        grafica.pintar(datos.productos);
      } catch (err) {
        mostrarAviso(err.message);
      }
    } else {
      grafica.destruir();
      mostrarAviso(datos.tipoPedido?.texto
        ? "No hay productos parados de ese tipo en esos días. Prueba con otro tipo o con Borrar filtro."
        : "No hay productos parados con esos filtros. Todo se está vendiendo.");
    }
    tabla.pintar(datos.productos, opcionesFicha(), { animar: !silencioso });
    hoja.refrescar(datos.productos);
    pintarDesliza();
    $("#mp-excel").disabled = !datos.productos.length;
    $("#mp-pdf").disabled = !datos.productos.length;
    vivo.escuchar(datos.ubicaciones.map((u) => u.id));
  }

  // ---------------- Cargar ----------------
  async function cargar({ silencioso = false } = {}) {
    peticion?.abort();
    peticion = new AbortController();
    const pedidos = leerFiltros();
    const promesa = pedirMercancia(url, pedidos, { signal: peticion.signal });
    try {
      datos = silencioso ? await promesa : await cargando.durante(promesa);
      datos.tipoPedido = pedidos.tipo;   // con su texto, para títulos y exportar
      pintarTodo({ silencioso });
    } catch (err) {
      if (err.name === "AbortError") return;
      if (!silencioso) mostrarAviso(err.message, true);
    }
  }

  function programarRecarga() {
    clearTimeout(relojRecarga);
    relojRecarga = setTimeout(() => {
      if (document.hidden) {
        recargaPendiente = true;
        return;
      }
      cargar({ silencioso: true });
    }, RECARGA_EN_VIVO_MS);
  }

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && recargaPendiente) {
      recargaPendiente = false;
      cargar({ silencioso: true });
    }
  });

  // ---------------- En vivo ----------------
  function cambioDePiezas({ productoId, ubicacionId, piezas }) {
    if (!datos) return;
    const i = datos.productos.findIndex((p) => p.id === productoId);
    if (i < 0) return;
    const p = datos.productos[i];
    const anterior = p.existencias.find((e) => e.ubicacion_id === ubicacionId)?.piezas || 0;
    if (anterior === piezas) return;

    const orden = new Map(datos.ubicaciones.map((u, k) => [u.id, k]));
    const ubicacion = datos.ubicaciones.find((u) => u.id === ubicacionId);
    const existencias = p.existencias.filter((e) => e.ubicacion_id !== ubicacionId);
    if (piezas > 0 && ubicacion) {
      existencias.push({ ubicacion_id: ubicacionId, ubicacion: ubicacion.nombre, tipo: ubicacion.tipo, piezas });
    }
    existencias.sort((a, b) => (orden.get(a.ubicacion_id) ?? 99) - (orden.get(b.ubicacion_id) ?? 99));
    const total = existencias.reduce((s, e) => s + e.piezas, 0);

    const nuevo = { ...p, existencias, piezas: total };
    datos.total_piezas += total - p.piezas;
    datos.productos[i] = nuevo;
    grafica.actualizar(nuevo);
    tabla.actualizar(nuevo);
    hoja.refrescar(datos.productos);
    pintarTotales();
    programarRecarga();
  }

  // ---------------- Exportar ----------------
  const estadoExportar = $("#mp-estado-exportar");

  async function exportar(boton, armar, textoMientras) {
    if (!datos || boton.disabled) return;
    const textoOriginal = boton.querySelector("[data-texto]").textContent;
    boton.disabled = true;
    boton.setAttribute("aria-busy", "true");
    boton.querySelector("[data-texto]").textContent = textoMientras;
    estadoExportar.textContent = "";
    try {
      const f = filtrosMostrados();
      const todos = datos.productos.length >= datos.total_productos
        ? datos
        : await pedirMercancia(url, f, { limite: LIMITE_EXPORTAR });
      const svg = grafica.svgParaExportar();
      const imagen = svg
        ? { ...(await svgAPng(svg)), barras: svg.barras, recortada: svg.barras < todos.productos.length }
        : null;
      await armar({
        productos: todos.productos,
        ubicaciones: todos.ubicaciones,
        filtros: f,
        resumen: { total_productos: todos.total_productos, total_piezas: todos.total_piezas },
        imagen,
      });
      estadoExportar.textContent = "Listo, ya se descargó.";
    } catch (err) {
      console.error(err);
      estadoExportar.textContent = err.message || "No se pudo armar el archivo. Intenta otra vez.";
    } finally {
      boton.disabled = !datos?.productos.length;
      boton.setAttribute("aria-busy", "false");
      boton.querySelector("[data-texto]").textContent = textoOriginal;
    }
  }

  $("#mp-excel").addEventListener("click", (e) => exportar(e.currentTarget, exportarExcel, "Armando Excel..."));
  $("#mp-pdf").addEventListener("click", (e) => exportar(e.currentTarget, exportarPDF, "Armando PDF..."));

  // Golpe de "presionado" en los botones de exportar
  raiz.querySelectorAll("[data-golpe]").forEach((b) => b.addEventListener("click", () => {
    b.classList.remove("mp-boton--golpe");
    void b.offsetWidth;
    b.classList.add("mp-boton--golpe");
  }));

  let relojResize = null;
  window.addEventListener("resize", () => {
    clearTimeout(relojResize);
    relojResize = setTimeout(pintarDesliza, 200);
  });

  cargar();
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
else iniciar();
