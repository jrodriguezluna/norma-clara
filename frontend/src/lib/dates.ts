// Fechas de la interfaz (steering ui-textos): "13-12-2026" en tablas, "13 dic 2026" en líneas
// de tiempo y horas en America/Santiago.
export const TZ = "America/Santiago";
const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
const MONTHS_LONG = [
  "enero", "febrero", "marzo", "abril", "mayo", "junio",
  "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
];

/** Partes de una fecha `YYYY-MM-DD` sin pasar por la zona horaria. */
export function parseDay(day: string): { y: number; m: number; d: number } | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(day);
  if (!m) return null;
  return { y: Number(m[1]), m: Number(m[2]), d: Number(m[3]) };
}

/** Día calendario en Santiago de un instante ISO. */
export function santiagoDay(iso: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" })
    .formatToParts(new Date(iso));
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  return `${get("year")}-${get("month")}-${get("day")}`;
}

/** "24 oct 2024" */
export function shortDay(day: string | null): string {
  const p = day ? parseDay(day) : null;
  return p ? `${p.d} ${MONTHS[p.m - 1]} ${p.y}` : "Sin fecha";
}

/** ["24 oct", "2024"], para la línea de tiempo. */
export function shortDayLines(day: string | null): [string, string] {
  const p = day ? parseDay(day) : null;
  return p ? [`${p.d} ${MONTHS[p.m - 1]}`, String(p.y)] : ["Sin", "fecha"];
}

/** "24-10-2024" */
export function tableDay(day: string | null): string {
  const p = day ? parseDay(day) : null;
  return p ? `${String(p.d).padStart(2, "0")}-${String(p.m).padStart(2, "0")}-${p.y}` : "—";
}

/** "18:00" en Santiago. */
export function timeHM(iso: string): string {
  return new Intl.DateTimeFormat("es-CL", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hour12: false })
    .format(new Date(iso));
}

/** "13 dic 2026, 18:00" para la fecha de procesamiento. */
export function processedAt(iso: string | null): string {
  if (!iso) return "—";
  return `${shortDay(santiagoDay(iso))}, ${timeHM(iso)}`;
}

/** "Domingo 13 de diciembre de 2026" */
export function longToday(now: Date): string {
  const day = santiagoDay(now.toISOString());
  const p = parseDay(day)!;
  const weekday = new Intl.DateTimeFormat("es-CL", { timeZone: TZ, weekday: "long" }).format(now);
  return `${weekday[0].toUpperCase()}${weekday.slice(1)} ${p.d} de ${MONTHS_LONG[p.m - 1]} de ${p.y}`;
}

/** Meses completos entre dos fechas `YYYY-MM-DD`. */
export function monthsBetween(a: string, b: string): number {
  const pa = parseDay(a);
  const pb = parseDay(b);
  if (!pa || !pb) return 0;
  let months = (pb.y - pa.y) * 12 + (pb.m - pa.m);
  if (pb.d < pa.d) months -= 1;
  return Math.abs(months);
}

/** "Hace 2 h" */
export function timeAgo(iso: string | null, now: Date = new Date()): string {
  if (!iso) return "nunca";
  const min = Math.floor(Math.max(0, now.getTime() - new Date(iso).getTime()) / 60000);
  if (min < 1) return "hace segundos";
  if (min < 60) return `hace ${min} min`;
  const h = Math.floor(min / 60);
  if (h < 24) return `hace ${h} h`;
  const d = Math.floor(h / 24);
  return d === 1 ? "hace 1 día" : `hace ${d} días`;
}
