/*
 * Los controles de arriba: pestañas, mes o fechas, cuántos productos y el
 * botón de productos nuevos. Solo leen y avisan cambios; no piden datos.
 */
import { diaLocal, diasEntre, isoLocal, mesConAnio, periodo as textoPeriodo, sumarDias } from "./formato.js";

const DIAS_MAXIMOS = 31;      // igual que domain/periodo.py
const DIAS_POR_DEFECTO = 30;
const MESES_ATRAS = 24;
export const PASO = 10;
export const MINIMO = 10;
const ESPERA_CONTADOR_MS = 350;

export function crearFiltros(raiz, { alCambiar }) {
  const $ = (sel) => raiz.querySelector(sel);
  const pestanas = [...raiz.querySelectorAll("[data-alcance]")];
  const mes = $("#mp-mes");
  const desde = $("#mp-desde");
  const hasta = $("#mp-hasta");
  const ayudaFechas = $("#mp-ayuda-fechas");
  const menos = $("#mp-menos");
  const mas = $("#mp-mas");
  const cuantos = $("#mp-cuantos");
  const nuevos = $("#mp-nuevos");

  let hoy = isoLocal(new Date());
  let totalProductos = Infinity;
  let reloj = null;

  const filtros = {
    alcance: "tienda",
    desde: isoLocal(sumarDias(diaLocal(hoy), -(DIAS_POR_DEFECTO - 1))),
    hasta: hoy,
    limite: 20,
    nuevos: false,
  };

  // ---------- Pestañas ----------
  function ponerAlcance(valor) {
    filtros.alcance = valor;
    pestanas.forEach((b) => {
      const activa = b.dataset.alcance === valor;
      b.setAttribute("aria-selected", activa ? "true" : "false");
      b.tabIndex = activa ? 0 : -1;
    });
  }
  pestanas.forEach((b, i) => {
    b.addEventListener("click", () => {
      if (filtros.alcance === b.dataset.alcance) return;
      ponerAlcance(b.dataset.alcance);
      alCambiar();
    });
    b.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      const otra = pestanas[(i + (e.key === "ArrowRight" ? 1 : -1) + pestanas.length) % pestanas.length];
      otra.focus();
      otra.click();
    });
  });

  // ---------- Mes / fechas ----------
  function llenarMeses() {
    const base = diaLocal(hoy);
    const opciones = [`<option value="ultimos">Últimos 30 días</option>`];
    for (let i = 0; i < MESES_ATRAS; i++) {
      const f = new Date(base.getFullYear(), base.getMonth() - i, 1);
      const valor = `${f.getFullYear()}-${String(f.getMonth() + 1).padStart(2, "0")}`;
      opciones.push(`<option value="${valor}">${mesConAnio(f)}${i === 0 ? " (hasta hoy)" : ""}</option>`);
    }
    opciones.push(`<option value="mano" hidden>Fechas que tú elegiste</option>`);
    mes.innerHTML = opciones.join("");
  }

  function ponerFechas(d, h) {
    filtros.desde = d;
    filtros.hasta = h;
    desde.value = d;
    hasta.value = h;
    desde.max = hoy;
    hasta.max = hoy;
    hasta.min = d;
    ayudaFechas.textContent = `${textoPeriodo(d, h)} · ${diasEntre(d, h)} días (máximo ${DIAS_MAXIMOS})`;
  }

  function aplicarMes(valor) {
    if (valor === "ultimos") {
      ponerFechas(isoLocal(sumarDias(diaLocal(hoy), -(DIAS_POR_DEFECTO - 1))), hoy);
      return;
    }
    const [a, m] = valor.split("-").map(Number);
    const primero = new Date(a, m - 1, 1);
    const ultimo = new Date(a, m, 0);
    const fin = isoLocal(ultimo) > hoy ? hoy : isoLocal(ultimo);
    ponerFechas(isoLocal(primero), fin);
  }

  mes.addEventListener("change", () => {
    if (mes.value === "mano") return;
    aplicarMes(mes.value);
    alCambiar();
  });

  /** Fechas a mano: en vez de regañar, se acomoda la otra fecha. */
  function fechasAMano(cual) {
    let d = desde.value || filtros.desde;
    let h = hasta.value || filtros.hasta;
    if (d > hoy) d = hoy;
    if (h > hoy) h = hoy;
    if (cual === "desde") {
      if (h < d || diasEntre(d, h) > DIAS_MAXIMOS) {
        const tope = isoLocal(sumarDias(diaLocal(d), DIAS_MAXIMOS - 1));
        h = tope > hoy ? hoy : tope;
      }
    } else if (d > h || diasEntre(d, h) > DIAS_MAXIMOS) {
      d = isoLocal(sumarDias(diaLocal(h), -(DIAS_MAXIMOS - 1)));
    }
    ponerFechas(d, h);
    mes.value = "mano";
    alCambiar();
  }
  desde.addEventListener("change", () => fechasAMano("desde"));
  hasta.addEventListener("change", () => fechasAMano("hasta"));

  // ---------- Cuántos productos ----------
  function pintarContador() {
    cuantos.value = filtros.limite;
    cuantos.textContent = `${filtros.limite}`;
    menos.disabled = filtros.limite <= MINIMO;
    mas.disabled = filtros.limite >= totalProductos;
  }
  function cambiarLimite(delta) {
    const nuevo = Math.max(MINIMO, filtros.limite + delta);
    if (nuevo === filtros.limite) return;
    filtros.limite = nuevo;
    pintarContador();
    clearTimeout(reloj);   // si pica varias veces seguidas, se pide una sola vez
    reloj = setTimeout(alCambiar, ESPERA_CONTADOR_MS);
  }
  menos.addEventListener("click", () => cambiarLimite(-PASO));
  mas.addEventListener("click", () => cambiarLimite(PASO));

  // ---------- Productos nuevos ----------
  nuevos.addEventListener("click", () => {
    filtros.nuevos = !filtros.nuevos;
    nuevos.setAttribute("aria-checked", filtros.nuevos ? "true" : "false");
    alCambiar();
  });

  // ---------- Lo que viene del servidor ----------
  /** El servidor manda el día de hoy y cuántos productos hay en total. */
  function sincronizar({ hoy: hoyServidor, total_productos }) {
    totalProductos = total_productos;
    if (hoyServidor && hoyServidor !== hoy) {
      hoy = hoyServidor;
      const seleccion = mes.value;
      llenarMeses();
      mes.value = [...mes.options].some((o) => o.value === seleccion) ? seleccion : "mano";
    }
    desde.max = hoy;
    hasta.max = hoy;
    pintarContador();
  }

  llenarMeses();
  mes.value = "ultimos";
  ponerAlcance(filtros.alcance);
  ponerFechas(filtros.desde, filtros.hasta);
  pintarContador();

  return {
    leer: () => ({ ...filtros }),
    hoy: () => hoy,
    sincronizar,
  };
}
