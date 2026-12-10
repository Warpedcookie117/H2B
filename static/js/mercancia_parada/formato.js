/* Formatos para pantalla: números, fechas y texto seguro para HTML. */

const NUMERO = new Intl.NumberFormat("es-MX");
const FECHA = new Intl.DateTimeFormat("es-MX", { day: "numeric", month: "short", year: "numeric" });
const FECHA_SIN_ANIO = new Intl.DateTimeFormat("es-MX", { day: "numeric", month: "short" });
const MES = new Intl.DateTimeFormat("es-MX", { month: "long", year: "numeric" });

export const numero = (n) => NUMERO.format(n || 0);

/** Los nombres vienen de la base de datos: nunca se meten crudos al HTML. */
export function escapar(texto) {
  return String(texto ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function plural(n, uno, varios) {
  return `${numero(n)} ${n === 1 ? uno : varios}`;
}

export function recortar(texto, max) {
  const t = String(texto ?? "");
  return t.length > max ? `${t.slice(0, max - 1).trimEnd()}…` : t;
}

/** "AAAA-MM-DD" → Date local (sin el brinco de zona horaria de new Date("AAAA-MM-DD")). */
export function diaLocal(iso) {
  const [a, m, d] = iso.split("-").map(Number);
  return new Date(a, m - 1, d);
}

/** Date → "AAAA-MM-DD" en hora local. */
export function isoLocal(fecha) {
  const m = String(fecha.getMonth() + 1).padStart(2, "0");
  const d = String(fecha.getDate()).padStart(2, "0");
  return `${fecha.getFullYear()}-${m}-${d}`;
}

export function sumarDias(fecha, dias) {
  const f = new Date(fecha);
  f.setDate(f.getDate() + dias);
  return f;
}

export function diasEntre(desde, hasta) {
  return Math.round((diaLocal(hasta) - diaLocal(desde)) / 86400000) + 1;
}

/** Fecha con hora (ISO del servidor) → "18 oct 2026". */
export function fecha(isoConHora) {
  return isoConHora ? FECHA.format(new Date(isoConHora)) : "";
}

export function mesConAnio(fechaDelMes) {
  const t = MES.format(fechaDelMes);
  return t.charAt(0).toUpperCase() + t.slice(1);
}

/** Periodo "AAAA-MM-DD" a "AAAA-MM-DD" → "10 nov al 9 dic 2026". */
export function periodo(desde, hasta) {
  const a = diaLocal(desde);
  const b = diaLocal(hasta);
  if (desde === hasta) return FECHA.format(b);
  const inicio = a.getFullYear() === b.getFullYear() ? FECHA_SIN_ANIO.format(a) : FECHA.format(a);
  return `${inicio} al ${FECHA.format(b)}`;
}

export function haceDias(dias) {
  if (dias <= 0) return "hoy";
  if (dias === 1) return "ayer";
  if (dias < 60) return `hace ${dias} días`;
  const meses = Math.round(dias / 30);
  return meses < 24 ? `hace ${meses} meses` : `hace ${Math.round(dias / 365)} años`;
}

export function diasDesde(isoConHora, hoyIso) {
  if (!isoConHora) return null;
  const d = new Date(isoConHora);
  const dia = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  return Math.round((diaLocal(hoyIso) - dia) / 86400000);
}
