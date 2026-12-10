/*
 * Filtro por tipo de producto: categoría → subcategoría → atributo, para
 * "Ver solo" eso o "Esconderlo" (ej. en diciembre esconder Halloween, que
 * ya se sabe que no es temporada).
 *
 * Pide las categorías una vez y los atributos de cada subcategoría la
 * primera vez que se elige. Avisa con alCambiar() solo cuando cambia lo que
 * se le pide al servidor.
 */
import { pedirAtributos, pedirCategorias } from "./api.js";
import { escapar } from "./formato.js";

const SEPARADOR = " › ";

export function crearFiltroTipo(caja, { alCambiar }) {
  const $ = (sel) => caja.querySelector(sel);
  const selCategoria = $("#mp-categoria");
  const selSub = $("#mp-subcategoria");
  const selAtributo = $("#mp-atributo");
  const modos = [...caja.querySelectorAll("[data-modo]")];
  const ayuda = $("#mp-tipo-ayuda");
  const borrar = $("#mp-tipo-borrar");
  const reintentar = $("#mp-tipo-reintentar");
  const { apiCategorias, apiAtributos } = caja.dataset;

  const estado = { categoria: "", subcategoria: "", atributo: "", atributoNombre: "", valor: "", modo: "solo" };
  let categorias = [];
  let opcionesAtributo = [];               // índice de la opción → { atributo, nombre, valor }
  const atributosPorSub = new Map();       // subcategoría → promesa con sus atributos
  let turnoAtributos = 0;
  let alReintentar = null;
  let falla = "";

  const opcion = (valor, texto) => `<option value="${escapar(valor)}">${escapar(texto)}</option>`;
  function llenar(select, html, habilitado) {
    select.innerHTML = html;
    select.disabled = !habilitado;
  }

  const categoriaActual = () => categorias.find((c) => String(c.id) === estado.categoria);
  const subActual = () => categoriaActual()?.subcategorias.find((s) => String(s.id) === estado.subcategoria);

  function texto() {
    return [
      categoriaActual()?.nombre,
      subActual()?.nombre,
      estado.atributo ? `${estado.atributoNombre}: ${estado.valor}` : "",
    ].filter(Boolean).join(SEPARADOR);
  }

  // ---------- Avisos de abajo ----------
  function pintarAyuda() {
    const activo = Boolean(estado.categoria);
    caja.dataset.activo = activo ? "true" : "false";
    caja.dataset.modo = estado.modo;
    borrar.hidden = !activo;
    reintentar.hidden = !alReintentar;
    if (falla) ayuda.textContent = falla;
    else if (!activo) ayuda.textContent = "Escoge una categoría para ver solo esa o para esconderla. Ej: en diciembre esconde Halloween.";
    else if (estado.modo === "esconder") ayuda.textContent = `Escondiendo ${texto()}. Lo demás sí sale.`;
    else ayuda.textContent = `Viendo solo ${texto()}.`;
  }

  function fallo(mensaje, accion) {
    falla = mensaje;
    alReintentar = accion;
    pintarAyuda();
  }
  function sinFalla() {
    falla = "";
    alReintentar = null;
  }

  reintentar.addEventListener("click", () => {
    const accion = alReintentar;
    sinFalla();
    pintarAyuda();
    accion?.();
  });

  // ---------- Llenar los select ----------
  async function cargarCategorias() {
    llenar(selCategoria, opcion("", "Cargando..."), false);
    try {
      ({ categorias } = await pedirCategorias(apiCategorias));
      llenar(selCategoria, opcion("", "Todas") + categorias.map((c) => opcion(c.id, c.nombre)).join(""), true);
      selCategoria.value = estado.categoria;
      pintarAyuda();
    } catch (err) {
      llenar(selCategoria, opcion("", "No cargaron"), false);
      fallo(`No se pudieron cargar las categorías. ${err.message}`, cargarCategorias);
    }
  }

  function llenarSubcategorias() {
    const cat = categoriaActual();
    if (!cat) return llenar(selSub, opcion("", "Primero escoge categoría"), false);
    if (!cat.subcategorias.length) return llenar(selSub, opcion("", "No tiene subcategorías"), false);
    llenar(selSub, opcion("", "Todas") + cat.subcategorias.map((s) => opcion(s.id, s.nombre)).join(""), true);
  }

  async function llenarAtributos() {
    const turno = ++turnoAtributos;   // si cambian de subcategoría a media carga, gana la última
    opcionesAtributo = [];
    const sub = estado.subcategoria;
    if (!sub) return llenar(selAtributo, opcion("", "Primero escoge subcategoría"), false);

    llenar(selAtributo, opcion("", "Cargando..."), false);
    if (!atributosPorSub.has(sub)) {
      atributosPorSub.set(sub, pedirAtributos(apiAtributos, sub).then((d) => d.atributos));
    }
    let lista;
    try {
      lista = await atributosPorSub.get(sub);
    } catch (err) {
      atributosPorSub.delete(sub);
      if (turno !== turnoAtributos) return;
      llenar(selAtributo, opcion("", "No cargaron"), false);
      fallo(`No se pudieron cargar los atributos. ${err.message}`, llenarAtributos);
      return;
    }
    if (turno !== turnoAtributos) return;
    if (!lista.length) return llenar(selAtributo, opcion("", "No tiene atributos"), false);

    const grupos = lista.map((a) => {
      const opciones = a.valores.map((valor) => {
        opcionesAtributo.push({ atributo: String(a.id), nombre: a.nombre, valor });
        return opcion(opcionesAtributo.length - 1, `${a.nombre}: ${valor}`);
      });
      return `<optgroup label="${escapar(a.nombre)}">${opciones.join("")}</optgroup>`;
    });
    llenar(selAtributo, opcion("", "Todos") + grupos.join(""), true);
  }

  // ---------- Cambios ----------
  function avisar() {
    sinFalla();
    pintarAyuda();
    alCambiar();
  }

  function soltarAtributo() {
    estado.atributo = "";
    estado.atributoNombre = "";
    estado.valor = "";
  }

  selCategoria.addEventListener("change", () => {
    estado.categoria = selCategoria.value;
    estado.subcategoria = "";
    soltarAtributo();
    llenarSubcategorias();
    llenarAtributos();
    avisar();
  });

  selSub.addEventListener("change", () => {
    estado.subcategoria = selSub.value;
    soltarAtributo();
    llenarAtributos();
    avisar();
  });

  selAtributo.addEventListener("change", () => {
    const elegido = selAtributo.value === "" ? null : opcionesAtributo[Number(selAtributo.value)];
    estado.atributo = elegido?.atributo || "";
    estado.atributoNombre = elegido?.nombre || "";
    estado.valor = elegido?.valor || "";
    avisar();
  });

  // ---------- Ver solo / Esconder ----------
  function ponerModo(valor) {
    estado.modo = valor;
    modos.forEach((b) => {
      const activo = b.dataset.modo === valor;
      b.setAttribute("aria-checked", activo ? "true" : "false");
      b.tabIndex = activo ? 0 : -1;
    });
  }
  modos.forEach((b, i) => {
    b.addEventListener("click", () => {
      if (estado.modo === b.dataset.modo) return;
      ponerModo(b.dataset.modo);
      if (estado.categoria) avisar();   // sin categoría no cambia nada que pedir
      else pintarAyuda();
    });
    b.addEventListener("keydown", (e) => {
      if (!["ArrowRight", "ArrowLeft", "ArrowUp", "ArrowDown"].includes(e.key)) return;
      e.preventDefault();
      const otro = modos[(i + 1) % modos.length];   // son dos: cualquier flecha cambia
      otro.focus();
      otro.click();
    });
  });

  borrar.addEventListener("click", () => {
    estado.categoria = "";
    estado.subcategoria = "";
    soltarAtributo();
    selCategoria.value = "";
    llenarSubcategorias();
    llenarAtributos();
    avisar();
    selCategoria.focus();
  });

  ponerModo(estado.modo);
  llenarSubcategorias();
  llenarAtributos();
  pintarAyuda();
  cargarCategorias();

  return {
    /** Lo que se le manda al servidor, más el texto para títulos y exportar. */
    leer() {
      const activo = Boolean(estado.categoria);
      return {
        categoria: estado.categoria,
        subcategoria: estado.subcategoria,
        atributo: estado.atributo,
        valor: estado.valor,
        modo: estado.modo,
        texto: activo ? `${estado.modo === "esconder" ? "Sin" : "Solo"} ${texto()}` : "",
      };
    },
  };
}
