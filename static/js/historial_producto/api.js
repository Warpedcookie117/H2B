/* Única puerta al servidor del historial. */

const SESION_VENCIDA = "Se venció tu sesión. Recarga la página.";

export async function pedirHistorial(url, { clase = "", antes = null, signal } = {}) {
  const q = new URLSearchParams();
  if (clase) q.set("clase", clase);
  if (antes) q.set("antes", String(antes));

  let respuesta;
  try {
    respuesta = await fetch(`${url}?${q}`, {
      signal,
      credentials: "same-origin",
      headers: { "X-Requested-With": "XMLHttpRequest", Accept: "application/json" },
    });
  } catch (err) {
    if (err.name === "AbortError") throw err;
    throw new Error("No hay conexión. Revisa el internet e intenta otra vez.");
  }

  // Sesión vencida: Django redirige al login y contesta HTML, no JSON.
  const tipo = respuesta.headers.get("content-type") || "";
  if (!tipo.includes("application/json")) throw new Error(SESION_VENCIDA);

  const datos = await respuesta.json();
  if (!respuesta.ok) throw new Error(datos.error || "No se pudo cargar el historial.");
  return datos;
}
