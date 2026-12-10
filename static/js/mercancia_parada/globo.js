/*
 * Globo de ayuda que funciona igual de bien en PC y en celular:
 *   - PC: sale al pasar el mouse por el botón "?" y se va al quitarlo (con
 *     tantito tiempo para que el mouse alcance a llegar al globo).
 *   - Celular y teclado: se abre y se cierra al picar el botón; también se
 *     cierra al tocar fuera, con Escape o con "Entendido".
 */
const ESPERA_CIERRE_MS = 200;

export function crearGlobo(boton, globo) {
  let fijo = false;    // abierto con clic o toque: no se va al quitar el mouse
  let reloj = null;

  const abierto = () => !globo.hidden;

  function abrir(fijar) {
    clearTimeout(reloj);
    fijo = fijo || fijar;
    globo.hidden = false;
    boton.setAttribute("aria-expanded", "true");
  }

  function cerrar({ regresarFoco = false } = {}) {
    clearTimeout(reloj);
    fijo = false;
    globo.hidden = true;
    boton.setAttribute("aria-expanded", "false");
    if (regresarFoco) boton.focus();
  }

  function cerrarAlRato() {
    if (fijo) return;
    clearTimeout(reloj);
    reloj = setTimeout(() => cerrar(), ESPERA_CIERRE_MS);
  }

  boton.addEventListener("click", () => {
    if (abierto() && fijo) cerrar();
    else abrir(true);    // si ya estaba abierto por el mouse, se queda fijo
  });

  // Solo con mouse: en celular el toque también avisa "pointerenter".
  for (const el of [boton, globo]) {
    el.addEventListener("pointerenter", (e) => { if (e.pointerType === "mouse") abrir(false); });
    el.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") cerrarAlRato(); });
  }

  globo.querySelector("[data-cerrar]")?.addEventListener("click", () => cerrar({ regresarFoco: true }));

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !abierto()) return;
    const focoAdentro = globo.contains(document.activeElement) || document.activeElement === boton;
    cerrar({ regresarFoco: focoAdentro });
  });

  document.addEventListener("pointerdown", (e) => {
    if (abierto() && !globo.contains(e.target) && !boton.contains(e.target)) cerrar();
  });
}
