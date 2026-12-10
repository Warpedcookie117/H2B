/* Baja un archivo al teléfono o a la PC. */
export function descargar(blob, nombre) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = nombre;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

export function nombreArchivo({ desde, hasta, alcance }, extension) {
  const quien = alcance === "mios" ? "mis-productos" : "toda-la-tienda";
  return `mercancia-parada_${quien}_${desde}_a_${hasta}.${extension}`;
}
