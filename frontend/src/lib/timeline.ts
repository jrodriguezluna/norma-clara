// Lógica pura de la Linea_de_Tiempo (Req. 34).
import type { TimelineVersion } from "../api/client";
import { HUMAN_REVIEW_LABEL } from "./review";
import { monthsBetween, santiagoDay, shortDay, shortDayLines } from "./dates";

export type NodeKind = "initial" | "noise" | "critical" | "pending";

export const KIND_LABEL: Record<NodeKind, string> = {
  initial: "Versión inicial",
  noise: "Ruido descartado",
  critical: "Cambio crítico",
  pending: "Análisis pendiente",
};

export interface TimelineNode {
  label: string;
  kind: NodeKind;
  day: string | null; // Fecha_del_Documento o, si falta, día de procesamiento
  hasDocDate: boolean;
  dateLines: [string, string];
  ariaLabel: string;
  tooltip: string;
  longGapBefore: boolean;
  version: TimelineVersion;
}

export const LONG_GAP_MONTHS = 12;

export function kindOf(v: TimelineVersion, index: number): NodeKind {
  if (v.event?.event_type === "CRITICAL") return "critical";
  if (v.event?.event_type === "NOISE") return "noise";
  if (v.pipeline_outcome === "ANALYSIS_FAILED") return "pending";
  return index === 0 || v.pipeline_outcome === "INITIAL_SNAPSHOT" ? "initial" : "pending";
}

function tooltipOf(v: TimelineVersion, kind: NodeKind): string {
  if (kind === "critical") return v.event?.summary_title || KIND_LABEL.critical;
  if (kind === "noise" && v.event?.human_review) return `${HUMAN_REVIEW_LABEL}: ${v.event.human_review.reason}`;
  if (kind === "noise") return v.event?.noise_reason || KIND_LABEL.noise;
  if (kind === "pending") return "El análisis falló; se reintentará en la próxima revisión";
  return v.origin_note || "Primera versión registrada";
}

/** Versiones en orden cronológico (por `version_ts`), con su forma y textos. */
export function buildNodes(versions: TimelineVersion[]): TimelineNode[] {
  const sorted = [...versions].sort((a, b) => a.version_ts.localeCompare(b.version_ts));
  return sorted.map((v, i) => {
    const kind = kindOf(v, i);
    const day = v.published_at ?? (v.processed_at ? santiagoDay(v.processed_at) : null);
    const prev = i > 0 ? (sorted[i - 1].published_at ?? santiagoDay(sorted[i - 1].processed_at)) : null;
    const dateText = v.published_at ? shortDay(v.published_at) : `procesada el ${shortDay(day)}`;
    return {
      label: v.version_label,
      kind,
      day,
      hasDocDate: v.published_at != null,
      dateLines: shortDayLines(day),
      ariaLabel: `${v.version_label}, ${dateText}, ${(kind === "noise" && v.event?.human_review ? HUMAN_REVIEW_LABEL : KIND_LABEL[kind]).toLowerCase()}`,
      tooltip: tooltipOf(v, kind),
      longGapBefore: prev != null && day != null && monthsBetween(prev, day) > LONG_GAP_MONTHS,
      version: v,
    };
  });
}

const DOC_DATE = /^\d{4}-\d{2}-\d{2}$/;
/** Verdadero si el segmento de la URL es una Fecha_del_Documento (AAAA-MM-DD) y no una etiqueta. */
export const isDocDate = (label: string | undefined): label is string => label != null && DOC_DATE.test(label);
/**
 * Índice de la versión pedida; si no existe o no se pidió, la última.
 * `label` puede ser una etiqueta ("v8") o una Fecha_del_Documento ("2026-11-01"). La fecha
 * no cambia si la Carga_Historica vuelve a numerar las versiones, por eso los enlaces fijos
 * (Inicio, guion) la usan. Si dos versiones comparten fecha, gana la más reciente.
 */
export function selectedIndex(nodes: TimelineNode[], label: string | undefined): { index: number; found: boolean } {
  if (nodes.length === 0) return { index: -1, found: false };
  if (!label || label === "ultima") return { index: nodes.length - 1, found: true };
  let i = -1;
  if (isDocDate(label)) {
    nodes.forEach((n, j) => {
      if (n.version.published_at === label) i = j;
    });
  } else {
    i = nodes.findIndex((n) => n.label === label);
  }
  return i >= 0 ? { index: i, found: true } : { index: nodes.length - 1, found: false };
}

/** Teclado: ← → mueven, Inicio y Fin saltan a los extremos. Devuelve null si la tecla no aplica. */
export function moveIndex(current: number, key: string, n: number): number | null {
  if (n === 0) return null;
  switch (key) {
    case "ArrowLeft":
      return Math.max(0, current - 1);
    case "ArrowRight":
      return Math.min(n - 1, current + 1);
    case "Home":
      return 0;
    case "End":
      return n - 1;
    default:
      return null;
  }
}

/**
 * Ventana de `capacity` puntos centrada en `selected` y acotada a [0, n).
 * Si todo cabe, la ventana es completa y `fits` es verdadero.
 */
export function visibleWindow(n: number, selected: number, capacity: number): { start: number; end: number; fits: boolean } {
  const cap = Math.max(1, Math.floor(capacity));
  if (n <= cap) return { start: 0, end: n, fits: true };
  const start = Math.min(Math.max(0, selected - Math.floor(cap / 2)), n - cap);
  return { start, end: start + cap, fits: false };
}
