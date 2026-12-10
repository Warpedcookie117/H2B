/*
 * La ficha de un producto: la misma para el tooltip de la PC y para la hoja
 * que sale abajo en el celular. Todo texto de la base va escapado.
 */
import { diasDesde, escapar, fecha, haceDias, numero } from "./formato.js";

function foto(p) {
  if (!p.foto) return `<div class="mp-ficha__foto">Sin foto</div>`;
  return `<div class="mp-ficha__foto"><img src="${escapar(p.foto)}" alt="" width="104" height="104" decoding="async"></div>`;
}

function meta(p, conDuena) {
  const partes = [];
  if (conDuena && p.duena) partes.push(`De ${p.duena}`);
  if (p.categoria) partes.push(p.categoria);
  return partes.map(escapar).join(" · ");
}

function lugares(p) {
  if (!p.existencias.length) return `<li class="mp-ficha__lugar"><span>Ya no hay piezas</span><strong>0</strong></li>`;
  return p.existencias
    .map((e) => `<li class="mp-ficha__lugar"><span>${escapar(e.ubicacion)}</span><strong>${numero(e.piezas)}</strong></li>`)
    .join("");
}

function ultimaVenta(p, hoy) {
  if (!p.ultima_venta) return `<span class="mp-ficha__nunca">Nunca se ha vendido</span>`;
  return `${escapar(fecha(p.ultima_venta))} (${haceDias(diasDesde(p.ultima_venta, hoy))})`;
}

/**
 * @param {object} p        producto de la API
 * @param {object} opciones { hoy: "AAAA-MM-DD", conDuena, enHoja }
 */
export function fichaHTML(p, { hoy, conDuena = true, enHoja = false } = {}) {
  const boton = enHoja
    ? `<a class="mp-boton" href="${escapar(p.url)}">Ver producto</a>`
    : "";
  return `
    <div class="mp-ficha${enHoja ? " mp-ficha--hoja" : ""}">
      <div class="mp-ficha__cabeza">
        ${foto(p)}
        <div>
          <p class="mp-ficha__nombre" ${enHoja ? 'id="mp-hoja-nombre"' : ""}>${escapar(p.nombre)}</p>
          <p class="mp-ficha__meta">${meta(p, conDuena)}</p>
          <p class="mp-ficha__total"><strong>${numero(p.piezas)}</strong>${p.piezas === 1 ? "pieza parada" : "piezas paradas"}</p>
        </div>
      </div>
      <ul class="mp-ficha__lugares" aria-label="Dónde están">${lugares(p)}</ul>
      <dl class="mp-ficha__fechas">
        <div><dt>Registrado</dt><dd>${escapar(fecha(p.fecha_registro))} (${haceDias(p.dias_registrado)})</dd></div>
        <div><dt>Última venta</dt><dd>${ultimaVenta(p, hoy)}</dd></div>
      </dl>
      ${boton}
    </div>`;
}
