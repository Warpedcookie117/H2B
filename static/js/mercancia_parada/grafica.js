/*
 * La gráfica de barras (Apache ECharts, gratis también para uso comercial):
 * una barra por producto, alto = piezas, un color por barra y scroll de
 * lado nativo cuando no caben (en el celular se desliza con el dedo como
 * cualquier lista). Cada barra trae su número arriba, por eso no hay eje de
 * piezas: no se pierde al deslizar.
 *
 * En PC el tooltip sale al pasar el mouse. En celular no hay mouse: el
 * tooltip no se usa y al tocar la barra se abre la hoja de abajo
 * (alSeleccionar). Se dibuja en SVG: no tiene el límite de tamaño de canvas
 * del iPhone aunque haya cientos de barras, y se puede exportar.
 */
import { colorDe } from "./colores.js";
import { numero, recortar } from "./formato.js";

const ANCHO_BARRA = { pc: 64, cel: 54 };
const ANCHO_PARA_ETIQUETA_DERECHA = 110;   // si la barra es más ancha, el nombre va derecho
const MAX_BARRAS_IMAGEN = 60;
const TINTA = "#191919";

const reducirMovimiento = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function anchoBarra() {
  return window.innerWidth < 640 ? ANCHO_BARRA.cel : ANCHO_BARRA.pc;
}

function puntos(productos) {
  return productos.map((p, i) => ({
    value: p.piezas,
    itemStyle: { color: colorDe(i), borderColor: "#000000", borderWidth: 2 },
  }));
}

/**
 * Dónde sale el tooltip: junto al mouse pero siempre dentro de la pantalla.
 * (La gráfica es más ancha que la pantalla cuando hay scroll, así que el
 * acomodo de ECharts, que mide la gráfica, no basta.)
 */
function posicionDentroDePantalla(lienzo) {
  const SEPARACION = 16;
  const ORILLA = 8;
  return (punto, _params, _dom, _rect, { contentSize: [w, h] }) => {
    const caja = lienzo.getBoundingClientRect();
    const mx = caja.left + punto[0];
    const my = caja.top + punto[1];
    let x = mx + SEPARACION;
    if (x + w > window.innerWidth - ORILLA) x = mx - SEPARACION - w;
    x = Math.max(ORILLA, Math.min(x, window.innerWidth - ORILLA - w));
    let y = my - h / 2;
    y = Math.max(ORILLA, Math.min(y, window.innerHeight - ORILLA - h));
    return [x - caja.left, y - caja.top];
  };
}

function opciones(lista, { ancho, fichaHTML, esTactil, animar, fuente, lienzo }) {
  const porBarra = ancho / Math.max(1, lista.length);
  const derecha = porBarra >= ANCHO_PARA_ETIQUETA_DERECHA;
  return {
    animation: animar,
    animationDuration: 450,
    animationDurationUpdate: 350,
    textStyle: { fontFamily: fuente },
    aria: {
      enabled: true,
      label: { description: "Productos con piezas que no se vendieron en el periodo, de más piezas a menos." },
    },
    grid: { left: 8, right: 8, top: 30, bottom: 6, containLabel: true },
    tooltip: fichaHTML
      ? {
          show: true,
          trigger: "item",
          triggerOn: esTactil ? "none" : "mousemove",
          appendToBody: true,
          className: "mp-tooltip",
          backgroundColor: "transparent",
          borderWidth: 0,
          padding: 0,
          extraCssText: "box-shadow:none;",
          transitionDuration: 0.12,
          position: posicionDentroDePantalla(lienzo),
          formatter: (p) => fichaHTML(p.dataIndex),
        }
      : { show: false },
    xAxis: {
      type: "category",
      data: lista.map((p) => p.nombre),
      axisTick: { show: false },
      axisLine: { lineStyle: { color: "#000000", width: 2 } },
      axisLabel: {
        interval: 0,
        rotate: derecha ? 0 : 45,
        color: TINTA,
        fontSize: 11,
        fontWeight: 700,
        width: derecha ? porBarra - 10 : undefined,
        overflow: derecha ? "truncate" : undefined,
        formatter: (v) => (derecha ? v : recortar(v, 18)),
      },
    },
    yAxis: { type: "value", show: false, min: 0 },
    series: [{
      type: "bar",
      data: puntos(lista),
      barCategoryGap: "14%",
      barMinHeight: 4,   // las de 1 o 2 piezas también se ven
      cursor: "pointer",
      label: {
        show: true,
        position: "top",
        color: TINTA,
        fontSize: 12,
        fontWeight: 900,
        formatter: (p) => numero(p.value),
      },
      emphasis: { focus: "none", itemStyle: { borderWidth: 3, shadowBlur: 0 } },
    }],
  };
}

export function crearGrafica(marco, { alSeleccionar, fichaHTML, esTactil }) {
  // marco = el que hace scroll; lienzo = el que mide lo que todas las barras
  const lienzo = document.createElement("div");
  lienzo.className = "mp-grafica__lienzo";
  marco.appendChild(lienzo);
  const fuente = getComputedStyle(marco).fontFamily;

  let chart = null;
  let productos = [];
  let barrasPintadas = -1;

  const anchoNecesario = (n) => Math.max(marco.clientWidth, n * anchoBarra() + 16);
  const ficha = (i) => (productos[i] ? fichaHTML(productos[i]) : "");

  function crearChart() {
    chart = window.echarts.init(lienzo, null, { renderer: "svg" });
    chart.on("click", (p) => {
      const producto = productos[p.dataIndex];
      if (producto) alSeleccionar(producto);
    });
  }

  function destruir() {
    chart?.dispose();
    chart = null;
    barrasPintadas = -1;
    lienzo.style.width = "";
  }

  /** Pinta la lista. Si el número de barras no cambia, solo anima los valores. */
  function pintar(lista) {
    productos = lista;
    if (!window.echarts) throw new Error("No cargó la gráfica. Revisa el internet y recarga la página.");
    if (!lista.length) {
      destruir();
      return;
    }
    if (chart && barrasPintadas === lista.length) {
      chart.setOption({ xAxis: { data: lista.map((p) => p.nombre) }, series: [{ data: puntos(lista) }] });
      return;
    }
    const ancho = anchoNecesario(lista.length);
    lienzo.style.width = `${ancho}px`;
    if (!chart) crearChart();
    else chart.resize();
    chart.setOption(
      opciones(lista, { ancho, fichaHTML: ficha, esTactil, animar: !reducirMovimiento(), fuente, lienzo }),
      { notMerge: true },
    );
    marco.scrollLeft = 0;
    barrasPintadas = lista.length;
  }

  /** Un producto cambió de piezas (WebSocket): mueve solo su barra. */
  function actualizar(producto) {
    const i = productos.findIndex((p) => p.id === producto.id);
    if (!chart || i < 0) return;
    productos[i] = producto;
    chart.setOption({ series: [{ data: puntos(productos) }] });
  }

  /** ¿Las barras no caben y hay que deslizar? */
  function haySobrante() {
    return productos.length > 0 && lienzo.offsetWidth > marco.clientWidth + 4;
  }

  /** SVG de la gráfica completa (sin scroll) para Excel y PDF. */
  function svgParaExportar() {
    if (!productos.length || !window.echarts) return null;
    const lista = productos.slice(0, MAX_BARRAS_IMAGEN);
    const ancho = Math.max(900, lista.length * 44 + 120);
    const alto = 520;
    const temporal = window.echarts.init(null, null, { renderer: "svg", ssr: true, width: ancho, height: alto });
    temporal.setOption({
      ...opciones(lista, { ancho, fichaHTML: null, esTactil: true, animar: false, fuente }),
      backgroundColor: "#ffffff",
    });
    const svg = temporal.renderToSVGString();
    temporal.dispose();
    return { svg, ancho, alto, barras: lista.length };
  }

  // Al girar el teléfono o cambiar el tamaño, las barras se reacomodan.
  let reloj = null;
  new ResizeObserver(() => {
    clearTimeout(reloj);
    reloj = setTimeout(() => {
      if (!chart || !productos.length) return;
      const ancho = anchoNecesario(productos.length);
      if (Math.abs(ancho - lienzo.offsetWidth) < 2) return;
      lienzo.style.width = `${ancho}px`;
      chart.resize();
      chart.setOption(opciones(productos, { ancho, fichaHTML: ficha, esTactil, animar: false, fuente, lienzo }), { notMerge: true });
    }, 150);
  }).observe(marco);

  return { pintar, actualizar, destruir, haySobrante, svgParaExportar };
}
