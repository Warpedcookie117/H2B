/*
 * Excel con ExcelJS: hoja "Productos" como tabla de Excel de verdad (con
 * filtros, totales y el Total de cada renglón como fórmula, para que se
 * pueda modificar) y hoja "Gráfica" con la foto de la gráfica.
 */
import { excelJS } from "./librerias.js";
import { descargar, nombreArchivo } from "./descargar.js";
import { diaParaExcel, lugaresConPiezas, piezasEn, titulos } from "./filas.js";

const FILA_ENCABEZADO = 5;

function letra(n) {   // 1 → A, 27 → AA
  let s = "";
  for (; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + ((n - 1) % 26)) + s;
  return s;
}

function nombresUnicos(nombres) {
  const vistos = new Map();
  return nombres.map((n) => {
    const base = (n || "Sin nombre").trim();
    const k = base.toLowerCase();
    const veces = (vistos.get(k) || 0) + 1;
    vistos.set(k, veces);
    return veces === 1 ? base : `${base} (${veces})`;
  });
}

function hojaProductos(wb, datos) {
  const { productos, ubicaciones } = datos;
  const t = titulos(datos);
  const ws = wb.addWorksheet("Productos", {
    views: [{ state: "frozen", ySplit: FILA_ENCABEZADO }],
    pageSetup: { orientation: "landscape", fitToPage: true, fitToWidth: 1, fitToHeight: 0 },
  });

  ws.getCell("A1").value = t.titulo;
  ws.getCell("A1").font = { bold: true, size: 16 };
  ws.getCell("A2").value = t.periodo;
  ws.getCell("A2").font = { bold: true, size: 12 };
  ws.getCell("A3").value = t.detalle;
  ws.getCell("A3").font = { color: { argb: "FF555555" } };

  if (!productos.length) {
    ws.getCell(`A${FILA_ENCABEZADO}`).value = "No hay productos parados con esos filtros.";
    return;
  }

  const lugares = lugaresConPiezas(productos, ubicaciones);
  const fijasAntes = ["#", "Producto", "Código", "Categoría", "Dueña"];
  const fijasDespues = ["Total piezas", "Registrado", "Última venta", "Días registrado"];
  const encabezados = nombresUnicos([...fijasAntes, ...lugares.map((u) => u.nombre), ...fijasDespues]);

  const colPrimerLugar = fijasAntes.length + 1;
  const colUltimoLugar = fijasAntes.length + lugares.length;
  const colTotal = colUltimoLugar + 1;

  const filas = productos.map((p, i) => {
    const fila = FILA_ENCABEZADO + 1 + i;
    const total = lugares.length
      ? { formula: `SUM(${letra(colPrimerLugar)}${fila}:${letra(colUltimoLugar)}${fila})`, result: p.piezas }
      : p.piezas;
    return [
      i + 1,
      p.nombre,
      p.codigo_barras || "",
      p.categoria || "",
      p.duena || "",
      ...lugares.map((u) => piezasEn(p, u.id)),
      total,
      diaParaExcel(p.fecha_registro),
      diaParaExcel(p.ultima_venta) || "Nunca",
      p.dias_registrado,
    ];
  });

  ws.addTable({
    name: "MercanciaParada",
    ref: `A${FILA_ENCABEZADO}`,
    headerRow: true,
    totalsRow: true,
    style: { theme: "TableStyleMedium15", showRowStripes: true },
    columns: encabezados.map((nombre, i) => {
      const col = i + 1;
      const esPiezas = col >= colPrimerLugar && col <= colTotal;
      return {
        name: nombre,
        filterButton: true,
        ...(col === 2 ? { totalsRowLabel: "Total" } : {}),
        ...(esPiezas ? { totalsRowFunction: "sum" } : {}),
      };
    }),
    rows: filas,
  });

  const anchos = { 1: 6, 2: 44, 3: 18, 4: 22, 5: 14 };
  encabezados.forEach((_, i) => {
    const col = ws.getColumn(i + 1);
    col.width = anchos[i + 1] || 15;
    if (i + 1 >= colPrimerLugar && i + 1 <= colTotal) col.numFmt = "#,##0";
  });
  ws.getColumn(colTotal + 1).numFmt = "dd/mm/yyyy";
  ws.getColumn(colTotal + 2).numFmt = "dd/mm/yyyy";
  ws.getColumn(2).alignment = { wrapText: true, vertical: "top" };
  ws.getColumn(colTotal).font = { bold: true };
}

function hojaGrafica(wb, datos) {
  const { imagen } = datos;
  const ws = wb.addWorksheet("Gráfica");
  ws.getCell("A1").value = "Mercancía parada";
  ws.getCell("A1").font = { bold: true, size: 16 };
  if (!imagen) {
    ws.getCell("A2").value = "No hay gráfica: no hubo productos con esos filtros.";
    return;
  }
  ws.getCell("A2").value = imagen.recortada
    ? `Gráfica con los ${imagen.barras} productos con más piezas. La lista completa está en la hoja Productos.`
    : titulos(datos).periodo;

  const ancho = Math.min(imagen.ancho, 1400);
  const alto = Math.round(imagen.alto * (ancho / imagen.ancho));
  const id = wb.addImage({ base64: imagen.dataUrl, extension: "png" });
  ws.addImage(id, { tl: { col: 0, row: 3 }, ext: { width: ancho, height: alto } });
}

export async function exportarExcel(datos) {
  const ExcelJS = await excelJS();
  const wb = new ExcelJS.Workbook();
  wb.creator = "Sistema de la tienda";
  wb.created = new Date();
  hojaProductos(wb, datos);
  hojaGrafica(wb, datos);
  const buffer = await wb.xlsx.writeBuffer();
  descargar(
    new Blob([buffer], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }),
    nombreArchivo(datos.filtros, "xlsx"),
  );
}
