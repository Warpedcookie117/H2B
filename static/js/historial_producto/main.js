/*
 * Historial de movimientos del producto — punto de entrada.
 *   filtros (Todo / Transferencias / Ventas / ...) → api → pintar
 *   "Ver más" pide la página siguiente.
 * Se pide hasta que la sección se va a ver (no gasta en quien no baja).
 */
import { pedirHistorial } from "./api.js";
import { agregarEventos } from "./pintar.js";

const VACIO = {
  "": "Este producto todavía no tiene movimientos.",
  transferencia: "Este producto no ha tenido transferencias.",
  venta: "Este producto no ha tenido ventas ni devoluciones.",
  entrada: "Este producto no ha tenido entradas.",
  correccion: "Este producto no ha tenido correcciones.",
};

function iniciar() {
  const raiz = document.getElementById("historial-producto");
  if (!raiz) return;
  const $ = (sel) => raiz.querySelector(sel);
  const url = raiz.dataset.api;
  const lista = $("#hp-lista");
  const estado = $("#hp-estado");
  const textoEstado = estado.querySelector("[data-texto]");
  const reintentar = estado.querySelector("[data-reintentar]");
  const mas = $("#hp-mas");
  const filtros = [...raiz.querySelectorAll("[data-clase]")];

  let clase = "";
  let siguiente = null;
  let mostrados = 0;
  let peticion = null;
  let ultimoIntento = null;

  function ponerEstado(texto, { cargando = false, conReintento = false } = {}) {
    estado.hidden = !texto && !cargando;
    estado.dataset.cargando = cargando ? "true" : "false";
    textoEstado.textContent = texto;
    reintentar.hidden = !conReintento;
  }

  function pintarConteos(conteos) {
    raiz.querySelectorAll("[data-conteo]").forEach((el) => {
      const n = conteos?.[el.dataset.conteo];
      el.textContent = n == null ? "" : Number(n).toLocaleString("es-MX");
    });
  }

  function pintarMas(datos) {
    const quedan = datos.total - mostrados;
    mas.hidden = !datos.hay_mas;
    mas.disabled = false;
    mas.querySelector("[data-texto]").textContent = `Ver más (quedan ${quedan.toLocaleString("es-MX")})`;
  }

  async function cargar({ reiniciar }) {
    peticion?.abort();
    peticion = new AbortController();
    ultimoIntento = () => cargar({ reiniciar });

    if (reiniciar) {
      siguiente = null;
      mostrados = 0;
      lista.innerHTML = "";
      mas.hidden = true;
      ponerEstado("Cargando historial...", { cargando: true });
    } else {
      mas.disabled = true;
      mas.querySelector("[data-texto]").textContent = "Cargando...";
    }

    let datos;
    try {
      datos = await pedirHistorial(url, { clase, antes: siguiente, signal: peticion.signal });
    } catch (err) {
      if (err.name === "AbortError") return;
      mas.disabled = false;
      mas.querySelector("[data-texto]").textContent = "Ver más";
      ponerEstado(`No se pudo cargar el historial. ${err.message}`, { conReintento: true });
      return;
    }

    pintarConteos(datos.conteos);
    agregarEventos(lista, datos.eventos);
    mostrados += datos.eventos.length;
    siguiente = datos.siguiente;

    if (!mostrados) ponerEstado(VACIO[clase] || VACIO[""]);
    else if (!datos.hay_mas && !datos.completo) ponerEstado("Aquí se enseñan los 5,000 movimientos más recientes.");
    else ponerEstado("");
    pintarMas(datos);
  }

  filtros.forEach((b) => b.addEventListener("click", () => {
    if (b.dataset.clase === clase) return;
    clase = b.dataset.clase;
    filtros.forEach((f) => f.setAttribute("aria-pressed", f === b ? "true" : "false"));
    cargar({ reiniciar: true });
  }));

  mas.addEventListener("click", () => {
    if (!mas.disabled) cargar({ reiniciar: false });
  });

  reintentar.addEventListener("click", () => ultimoIntento?.());

  // Se pide cuando la sección está por aparecer en pantalla.
  if ("IntersectionObserver" in window) {
    const vigia = new IntersectionObserver((entradas) => {
      if (!entradas.some((e) => e.isIntersecting)) return;
      vigia.disconnect();
      cargar({ reiniciar: true });
    }, { rootMargin: "600px 0px" });
    vigia.observe(raiz);
  } else {
    cargar({ reiniciar: true });
  }
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
else iniciar();
