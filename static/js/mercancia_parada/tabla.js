/*
 * La vista en tabla: mismos productos que la gráfica, con su detalle.
 * En celular cada renglón se vuelve tarjeta (ver mercancia_parada.css).
 */
import { colorDe } from "./colores.js";
import { diasDesde, escapar, fecha, haceDias, numero } from "./formato.js";

function celdaFoto(p) {
  return p.foto_mini
    ? `<img class="mp-tabla__foto" src="${escapar(p.foto_mini)}" alt="" width="56" height="56" loading="lazy" decoding="async">`
    : `<div class="mp-tabla__sinfoto">Sin foto</div>`;
}

function sub(p, conDuena) {
  const partes = [];
  if (conDuena && p.duena) partes.push(`De ${p.duena}`);
  if (p.categoria) partes.push(p.categoria);
  if (p.codigo_barras) partes.push(p.codigo_barras);
  return partes.map(escapar).join(" · ");
}

function lugares(p) {
  if (!p.existencias.length) return `<li><span>Ya no hay piezas</span><strong>0</strong></li>`;
  return p.existencias
    .map((e) => `<li><span>${escapar(e.ubicacion)}</span><strong>${numero(e.piezas)}</strong></li>`)
    .join("");
}

function ultimaVenta(p, hoy) {
  if (!p.ultima_venta) return `<span class="mp-ficha__nunca">Nunca</span>`;
  return `${escapar(fecha(p.ultima_venta))}<span class="mp-tabla__sub">${haceDias(diasDesde(p.ultima_venta, hoy))}</span>`;
}

function fila(p, i, { hoy, conDuena }) {
  return `
    <tr data-producto="${p.id}" style="--i:${Math.min(i, 20)}">
      <td class="mp-tabla__rank mp-num">${i + 1}</td>
      <td data-area="foto">${celdaFoto(p)}</td>
      <td data-area="nombre" class="mp-tabla__nombre">
        <span class="mp-tabla__muestra" style="background:${colorDe(i)}" aria-hidden="true"></span>${escapar(p.nombre)}
        <span class="mp-tabla__sub">${sub(p, conDuena)}</span>
      </td>
      <td data-area="lugares"><ul class="mp-tabla__lugares">${lugares(p)}</ul></td>
      <td data-area="total" data-etiqueta="Piezas" class="mp-num mp-tabla__total">${numero(p.piezas)}</td>
      <td data-area="registro" data-etiqueta="Registrado" class="mp-tabla__fecha">
        <span>${escapar(fecha(p.fecha_registro))}<span class="mp-tabla__sub">${haceDias(p.dias_registrado)}</span></span>
      </td>
      <td data-area="venta" data-etiqueta="Última venta" class="mp-tabla__fecha"><span>${ultimaVenta(p, hoy)}</span></td>
      <td data-area="ver"><a class="mp-boton mp-tabla__ver" href="${escapar(p.url)}">Ver producto</a></td>
    </tr>`;
}

export function crearTabla(cuerpo) {
  let opciones = { hoy: "", conDuena: true };
  let productos = [];

  /** animar=false en las recargas en vivo: los renglones no vuelven a "entrar". */
  function pintar(lista, opts, { animar = true } = {}) {
    productos = lista;
    opciones = opts;
    cuerpo.classList.toggle("mp-sin-entrada", !animar);
    cuerpo.innerHTML = lista.map((p, i) => fila(p, i, opciones)).join("");
  }

  /** Un producto cambió (WebSocket): se repinta solo su renglón y parpadea. */
  function actualizar(producto) {
    const i = productos.findIndex((p) => p.id === producto.id);
    const tr = cuerpo.querySelector(`tr[data-producto="${producto.id}"]`);
    if (i < 0 || !tr) return;
    productos[i] = producto;
    const plantilla = document.createElement("tbody");
    plantilla.innerHTML = fila(producto, i, opciones);
    const nueva = plantilla.firstElementChild;
    nueva.style.animation = "none";
    tr.replaceWith(nueva);
    requestAnimationFrame(() => {
      nueva.style.animation = "";
      nueva.classList.add("mp-fila--cambio");
    });
  }

  return { pintar, actualizar };
}

/** El botón "Ver en tabla": prende y apaga, la tabla entra y sale animada. */
export function crearInterruptorTabla(boton, plegable, { alPrender } = {}) {
  function poner(prendido) {
    boton.setAttribute("aria-pressed", prendido ? "true" : "false");
    boton.querySelector("[data-texto]").textContent = prendido ? "Ocultar tabla" : "Ver en tabla";
    plegable.classList.toggle("mp-plegable--abierto", prendido);
    plegable.setAttribute("aria-hidden", prendido ? "false" : "true");
    plegable.inert = !prendido;
    if (prendido) alPrender?.();
  }

  boton.addEventListener("click", () => {
    // Golpe corto aunque sea con teclado (en touch el :active dura muy poco)
    boton.classList.add("mp-boton--golpe");
    setTimeout(() => boton.classList.remove("mp-boton--golpe"), 120);
    poner(boton.getAttribute("aria-pressed") !== "true");
  });

  poner(false);
  return { prendida: () => boton.getAttribute("aria-pressed") === "true" };
}
