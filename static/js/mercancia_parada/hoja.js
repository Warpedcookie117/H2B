/*
 * La hoja que sube al tocar una barra: en celular ocupa el ancho de abajo,
 * en PC es una tarjeta en la esquina. No bloquea la página: se puede seguir
 * deslizando la gráfica y tocar otra barra.
 */
export function crearHoja(el, { fichaHTML }) {
  const cuerpo = el.querySelector("[data-hoja-cuerpo]");
  const cerrarBtn = el.querySelector("[data-hoja-cerrar]");
  let productoId = null;
  let regresarFoco = null;

  function pintar(p) {
    cuerpo.innerHTML = fichaHTML(p);
  }

  function abrir(p) {
    productoId = p.id;
    pintar(p);
    if (el.hidden) {
      regresarFoco = document.activeElement;
      el.hidden = false;
      // Dos cuadros: primero se muestra, luego se anima la subida.
      requestAnimationFrame(() => requestAnimationFrame(() => el.classList.add("mp-hoja--abierta")));
    }
    cerrarBtn.focus({ preventScroll: true });
  }

  function cerrar() {
    if (el.hidden) return;
    productoId = null;
    el.classList.remove("mp-hoja--abierta");
    const alTerminar = () => {
      if (!el.classList.contains("mp-hoja--abierta")) el.hidden = true;
    };
    el.addEventListener("transitionend", alTerminar, { once: true });
    setTimeout(alTerminar, 400);   // por si no hay transición (movimiento reducido)
    if (regresarFoco && document.contains(regresarFoco)) regresarFoco.focus?.({ preventScroll: true });
  }

  /** Si el producto abierto cambió (WebSocket o recarga), se repinta o se cierra. */
  function refrescar(productos) {
    if (productoId == null) return;
    const p = productos.find((x) => x.id === productoId);
    if (p) pintar(p);
    else cerrar();
  }

  cerrarBtn.addEventListener("click", cerrar);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") cerrar();
  });

  return { abrir, cerrar, refrescar };
}
