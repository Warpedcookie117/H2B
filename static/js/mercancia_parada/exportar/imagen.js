/* SVG de la gráfica → PNG (para meterlo al Excel y al PDF). */

const ESCALA = 2;            // nítida al imprimir
const PIXELES_MAXIMOS = 16e6; // límite de canvas de Safari en iPhone

export async function svgAPng({ svg, ancho, alto }) {
  let escala = ESCALA;
  while (ancho * alto * escala * escala > PIXELES_MAXIMOS && escala > 1) escala -= 0.25;

  const img = new Image();
  img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
  await img.decode();

  const canvas = document.createElement("canvas");
  canvas.width = Math.round(ancho * escala);
  canvas.height = Math.round(alto * escala);
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height);

  return { dataUrl: canvas.toDataURL("image/png"), ancho, alto };
}
