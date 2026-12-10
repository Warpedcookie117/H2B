/* PDF con jsPDF: la foto de la gráfica y abajo la tabla completa. */
import { fecha, numero } from "../formato.js";
import { jsPDF } from "./librerias.js";
import { descargar, nombreArchivo } from "./descargar.js";
import { titulos } from "./filas.js";

const MARGEN = 36;
const ALTO_MAX_GRAFICA = 250;

export async function exportarPDF(datos) {
  const JsPDF = await jsPDF();
  const doc = new JsPDF({ orientation: "landscape", unit: "pt", format: "letter" });
  const anchoPagina = doc.internal.pageSize.getWidth();
  const t = titulos(datos);

  doc.setFont("helvetica", "bold");
  doc.setFontSize(18);
  doc.text(t.titulo, MARGEN, MARGEN + 6);
  doc.setFontSize(11);
  doc.text(t.periodo, MARGEN, MARGEN + 24);
  doc.setFont("helvetica", "normal");
  doc.setFontSize(9);
  doc.setTextColor(85);
  // "›" no viene en las letras de base del PDF; y si el tipo es largo, baja de renglón.
  const detalle = doc.splitTextToSize(t.detalle.replaceAll("›", ">"), anchoPagina - MARGEN * 2);
  doc.text(detalle, MARGEN, MARGEN + 38);
  doc.setTextColor(0);

  let y = MARGEN + 50 + (detalle.length - 1) * 11;
  const { imagen } = datos;
  if (imagen) {
    let w = anchoPagina - MARGEN * 2;
    let h = (w * imagen.alto) / imagen.ancho;
    if (h > ALTO_MAX_GRAFICA) {
      h = ALTO_MAX_GRAFICA;
      w = (h * imagen.ancho) / imagen.alto;
    }
    doc.setDrawColor(0);
    doc.setLineWidth(2);
    doc.rect(MARGEN, y, w, h);
    doc.addImage(imagen.dataUrl, "PNG", MARGEN, y, w, h);
    y += h + 8;
    if (imagen.recortada) {
      doc.setFontSize(8);
      doc.text(`La gráfica enseña los ${imagen.barras} productos con más piezas; la tabla los trae todos.`, MARGEN, y + 6);
      y += 10;
    }
    y += 8;
  }

  const conDuena = datos.filtros.alcance !== "mios";
  const cabeza = ["#", "Producto", ...(conDuena ? ["Dueña"] : []), "Dónde están", "Piezas", "Registrado", "Última venta"];
  const cuerpo = datos.productos.map((p, i) => [
    String(i + 1),
    p.codigo_barras ? `${p.nombre}\n${p.codigo_barras}` : p.nombre,
    ...(conDuena ? [p.duena || ""] : []),
    p.existencias.map((e) => `${e.ubicacion}: ${numero(e.piezas)}`).join("\n") || "Ya no hay piezas",
    numero(p.piezas),
    fecha(p.fecha_registro),
    p.ultima_venta ? fecha(p.ultima_venta) : "Nunca",
  ]);
  const colPiezas = cabeza.indexOf("Piezas");

  doc.autoTable({
    startY: y,
    margin: { left: MARGEN, right: MARGEN, bottom: MARGEN + 10 },
    head: [cabeza],
    body: cuerpo.length ? cuerpo : [[{ content: "No hay productos parados con esos filtros.", colSpan: cabeza.length }]],
    styles: { font: "helvetica", fontSize: 8, cellPadding: 4, lineColor: [0, 0, 0], lineWidth: 0.5, overflow: "linebreak", valign: "top" },
    headStyles: { fillColor: [0, 0, 0], textColor: 255, fontStyle: "bold" },
    alternateRowStyles: { fillColor: [247, 247, 247] },
    columnStyles: {
      0: { halign: "right", cellWidth: 24 },
      1: { cellWidth: 220 },
      [colPiezas]: { halign: "right", fontStyle: "bold", cellWidth: 50 },
    },
  });

  const paginas = doc.getNumberOfPages();
  for (let i = 1; i <= paginas; i++) {
    doc.setPage(i);
    doc.setFontSize(8);
    doc.setTextColor(85);
    doc.text(`Página ${i} de ${paginas}`, anchoPagina - MARGEN, doc.internal.pageSize.getHeight() - 18, { align: "right" });
  }

  descargar(doc.output("blob"), nombreArchivo(datos.filtros, "pdf"));
}
