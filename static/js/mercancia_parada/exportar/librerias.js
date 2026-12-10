/*
 * ExcelJS y jsPDF pesan; solo se descargan cuando alguien pica Excel o PDF
 * (en el celular no se gastan datos si nadie exporta).
 */
const URLS = {
  excel: ["https://cdn.jsdelivr.net/npm/exceljs@4.4.0/dist/exceljs.min.js"],
  pdf: [
    "https://cdn.jsdelivr.net/npm/jspdf@2.5.2/dist/jspdf.umd.min.js",
    "https://cdn.jsdelivr.net/npm/jspdf-autotable@3.8.4/dist/jspdf.plugin.autotable.min.js",
  ],
};

const cargadas = new Map();

function cargarScript(url) {
  if (!cargadas.has(url)) {
    cargadas.set(url, new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = url;
      s.async = false;   // en orden: autotable necesita jsPDF primero
      s.crossOrigin = "anonymous";
      s.onload = resolve;
      s.onerror = () => {
        cargadas.delete(url);
        reject(new Error("No se pudo descargar lo necesario para exportar. Revisa el internet."));
      };
      document.head.appendChild(s);
    }));
  }
  return cargadas.get(url);
}

async function cargar(cual) {
  for (const url of URLS[cual]) await cargarScript(url);
}

export async function excelJS() {
  await cargar("excel");
  return window.ExcelJS;
}

export async function jsPDF() {
  await cargar("pdf");
  return window.jspdf.jsPDF;
}
