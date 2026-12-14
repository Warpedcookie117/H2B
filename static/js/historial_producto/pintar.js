/*
 * Pinta los eventos del historial agrupados por día. Solo arma HTML; no
 * pide datos ni guarda estado (main.js decide qué y cuándo).
 */

// La hora de la tienda (TIME_ZONE del proyecto), venga de donde venga el teléfono.
const ZONA = "America/Mexico_City";
const UN_DIA_MS = 24 * 60 * 60 * 1000;

export function escapar(texto) {
  return String(texto ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

const numero = (n) => Number(n).toLocaleString("es-MX");
const claveDia = (fecha) => fecha.toLocaleDateString("en-CA", { timeZone: ZONA });   // 2026-12-13
const anio = (fecha) => fecha.toLocaleDateString("es-MX", { timeZone: ZONA, year: "numeric" });

function tituloDia(fecha, ahora = new Date()) {
  const largo = fecha.toLocaleDateString("es-MX", {
    timeZone: ZONA,
    weekday: "long",
    day: "numeric",
    month: "long",
    ...(anio(fecha) === anio(ahora) ? {} : { year: "numeric" }),
  }).replace(",", "");
  const clave = claveDia(fecha);
  if (clave === claveDia(ahora)) return `Hoy · ${largo}`;
  if (clave === claveDia(new Date(ahora.getTime() - UN_DIA_MS))) return `Ayer · ${largo}`;
  return largo.charAt(0).toUpperCase() + largo.slice(1);
}

function hora(fecha) {
  return fecha.toLocaleTimeString("es-MX", { timeZone: ZONA, hour: "numeric", minute: "2-digit" });
}

function saldoHTML(s) {
  return `<li aria-label="${escapar(`${s.lugar}: había ${s.antes}, quedaron ${s.despues}`)}">
      <span class="hp-saldos__lugar">${escapar(s.lugar)}</span>
      <span class="hp-saldos__antes" aria-hidden="true">${numero(s.antes)}</span>
      <span class="hp-saldos__flecha" aria-hidden="true">→</span>
      <span class="hp-saldos__despues" aria-hidden="true">${numero(s.despues)}</span>
    </li>`;
}

function eventoHTML(e) {
  const fecha = new Date(e.fecha);
  const quien = e.quien ? `Lo hizo ${escapar(e.quien)}` : "No se guardó quién lo hizo";
  const saldos = e.saldos.length
    ? `<ul class="hp-saldos" aria-label="Cuántas había y cuántas quedaron">${e.saldos.map(saldoHTML).join("")}</ul>`
    : "";
  return `<li class="hp-evento" data-clase="${escapar(e.clase)}">
      <div class="hp-evento__cabeza">
        <span class="hp-chip">${escapar(e.etiqueta)}</span>
        <time class="hp-evento__hora" datetime="${escapar(e.fecha)}">${escapar(hora(fecha))}</time>
      </div>
      <p class="hp-evento__texto">${escapar(e.texto)}</p>
      ${saldos}
      <p class="hp-evento__quien">${quien}</p>
    </li>`;
}

/**
 * Agrega una página de eventos (de lo más nuevo a lo más viejo) a la lista.
 * Si el primer evento es del mismo día que el último que ya se ve, se pega
 * a ese día en vez de repetir el título.
 */
export function agregarEventos(lista, eventos) {
  for (const e of eventos) {
    const fecha = new Date(e.fecha);
    const clave = claveDia(fecha);
    let dia = lista.lastElementChild;
    if (!dia || dia.dataset.dia !== clave) {
      lista.insertAdjacentHTML("beforeend", `<section class="hp-dia" data-dia="${clave}">
          <h3 class="hp-dia__titulo">${escapar(tituloDia(fecha))}</h3>
          <ol class="hp-dia__eventos"></ol>
        </section>`);
      dia = lista.lastElementChild;
    }
    dia.querySelector(".hp-dia__eventos").insertAdjacentHTML("beforeend", eventoHTML(e));
  }
}
