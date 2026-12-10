/* Lo que comparten el Excel y el PDF: títulos y columnas de lugares. */
import { periodo as textoPeriodo } from "../formato.js";

export function titulos({ filtros, resumen }) {
  return {
    titulo: "Mercancía parada",
    periodo: `Sin ventas del ${textoPeriodo(filtros.desde, filtros.hasta)}`,
    detalle: [
      filtros.alcance === "mios" ? "Mis productos" : "Toda la tienda",
      filtros.tipo?.texto,
      `${resumen.total_productos} productos`,
      `${resumen.total_piezas.toLocaleString("es-MX")} piezas`,
      filtros.nuevos ? "con productos nuevos" : "sin productos nuevos",
    ].filter(Boolean).join(" · "),
  };
}

/** Solo las ubicaciones donde algún producto de la lista tiene piezas. */
export function lugaresConPiezas(productos, ubicaciones) {
  const usadas = new Set(productos.flatMap((p) => p.existencias.map((e) => e.ubicacion_id)));
  return ubicaciones.filter((u) => usadas.has(u.id));
}

export function piezasEn(producto, ubicacionId) {
  return producto.existencias.find((e) => e.ubicacion_id === ubicacionId)?.piezas || 0;
}

/** Fecha con hora del servidor → Date del día local (para que Excel no la mueva de día). */
export function diaParaExcel(iso) {
  if (!iso) return null;
  const d = new Date(iso);
  return new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
}
