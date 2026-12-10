/*
 * En vivo: escucha el mismo WebSocket del inventario (un grupo por
 * ubicación, inventario/consumers.py) y avisa cada cambio de piezas.
 * Si se cae, se vuelve a conectar sola, cada vez esperando un poco más.
 */
const ESPERA_INICIAL_MS = 2000;
const ESPERA_MAXIMA_MS = 30000;

export function crearEnVivo({ alCambiarPiezas, alCambiarEstado }) {
  const conexiones = new Map();   // ubicacion_id → { ws, espera, reloj, cerrada }

  function avisarEstado() {
    const lista = [...conexiones.values()];
    const conectadas = lista.filter((c) => c.ws?.readyState === WebSocket.OPEN).length;
    alCambiarEstado(lista.length > 0 && conectadas === lista.length ? "conectado" : "reconectando");
  }

  function abrir(id, c) {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    c.ws = new WebSocket(`${proto}//${location.host}/ws/inventario/${id}/`);
    c.ws.onopen = () => {
      c.espera = ESPERA_INICIAL_MS;
      avisarEstado();
    };
    c.ws.onmessage = (e) => {
      let msg;
      try { msg = JSON.parse(e.data); } catch { return; }
      if (msg.tipo !== "stock_update") return;
      alCambiarPiezas({ productoId: msg.producto_id, ubicacionId: msg.ubicacion_id, piezas: msg.cantidad_actual });
    };
    c.ws.onclose = () => {
      avisarEstado();
      if (c.cerrada) return;
      c.reloj = setTimeout(() => abrir(id, c), c.espera);
      c.espera = Math.min(c.espera * 2, ESPERA_MAXIMA_MS);
    };
  }

  /** Escucha exactamente estas ubicaciones (cierra las que sobran). */
  function escuchar(ubicacionIds) {
    const quiero = new Set(ubicacionIds);
    for (const [id, c] of conexiones) {
      if (quiero.has(id)) continue;
      c.cerrada = true;
      clearTimeout(c.reloj);
      c.ws?.close();
      conexiones.delete(id);
    }
    for (const id of quiero) {
      if (conexiones.has(id)) continue;
      const c = { ws: null, espera: ESPERA_INICIAL_MS, reloj: null, cerrada: false };
      conexiones.set(id, c);
      abrir(id, c);
    }
    avisarEstado();
  }

  return { escuchar };
}
