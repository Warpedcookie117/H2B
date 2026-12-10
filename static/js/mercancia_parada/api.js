/* Única puerta al servidor de esta sección. */

const SESION_VENCIDA = "Se venció tu sesión. Recarga la página.";

export function parametros(filtros, limite = filtros.limite) {
  const q = new URLSearchParams({ alcance: filtros.alcance, limite: String(limite) });
  if (filtros.desde && filtros.hasta) {
    q.set("desde", filtros.desde);
    q.set("hasta", filtros.hasta);
  }
  if (filtros.nuevos) q.set("nuevos", "1");
  const t = filtros.tipo;
  if (t?.categoria) {
    q.set("modo", t.modo);
    q.set("categoria", t.categoria);
    if (t.subcategoria) q.set("subcategoria", t.subcategoria);
    if (t.atributo && t.valor) {
      q.set("atributo", t.atributo);
      q.set("valor", t.valor);
    }
  }
  return q;
}

export function pedirMercancia(url, filtros, { limite, signal } = {}) {
  return pedirJSON(`${url}?${parametros(filtros, limite)}`, { signal });
}

/** Categorías con sus subcategorías, para el filtro por tipo de producto. */
export function pedirCategorias(url) {
  return pedirJSON(url);
}

/** Atributos de una subcategoría con los valores que se pueden elegir. */
export function pedirAtributos(url, subcategoriaId, { signal } = {}) {
  return pedirJSON(`${url}?${new URLSearchParams({ subcategoria: String(subcategoriaId) })}`, { signal });
}

async function pedirJSON(direccion, { signal } = {}) {
  let respuesta;
  try {
    respuesta = await fetch(direccion, {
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
  if (!respuesta.ok) throw new Error(datos.error || "No se pudo cargar. Intenta otra vez.");
  return datos;
}
