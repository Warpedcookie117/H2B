/*
 * Barra de carga con mensajes que van cambiando. Se queda un momento aunque
 * el servidor conteste rápido, para que alcance a leerse un mensaje.
 */

const MENSAJES = [
  "Mandando a Jimy a la bodega a revisar",
  "Enviando a Yareli a bodega a contar las piezas",
  "Sacando las ventas de las cajas, hagan corte por favor",
  "Las gomitas de Xile Xile de manzana están bien chidas la neta",
];

const CADA_MS = 2200;
const MINIMO_MS = 1200;

const esperar = (ms) => new Promise((r) => setTimeout(r, ms));

export function crearCargando(el, lienzo) {
  const texto = el.querySelector("[data-mensaje]");
  let indice = Math.floor(Math.random() * MENSAJES.length);
  let reloj = null;
  let turno = 0;

  function ponerMensaje() {
    texto.textContent = MENSAJES[indice];
  }

  function siguiente() {
    texto.classList.add("mp-cargando__mensaje--sale");
    setTimeout(() => {
      indice = (indice + 1) % MENSAJES.length;
      ponerMensaje();
      texto.classList.remove("mp-cargando__mensaje--sale");
    }, 200);
  }

  function mostrar() {
    indice = (indice + 1) % MENSAJES.length;
    ponerMensaje();
    el.hidden = false;
    lienzo.setAttribute("aria-busy", "true");
    requestAnimationFrame(() => el.classList.add("mp-cargando--visible"));
    clearInterval(reloj);
    reloj = setInterval(siguiente, CADA_MS);
  }

  function ocultar() {
    clearInterval(reloj);
    lienzo.setAttribute("aria-busy", "false");
    el.classList.remove("mp-cargando--visible");
    setTimeout(() => {
      if (!el.classList.contains("mp-cargando--visible")) el.hidden = true;
    }, 220);
  }

  /** Muestra la barra mientras corre la promesa (y al menos MINIMO_MS). */
  async function durante(promesa) {
    const mio = ++turno;
    const inicio = performance.now();
    mostrar();
    try {
      return await promesa;
    } finally {
      const falta = MINIMO_MS - (performance.now() - inicio);
      if (falta > 0) await esperar(falta);
      if (mio === turno) ocultar();
    }
  }

  return { durante };
}
