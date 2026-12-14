// Lógica pura de la Actividad_Reciente (Req. 35).
import type { ActionsSummary, ActivityItem } from "../api/client";
import { santiagoDay, shortDay, timeHM } from "./dates";
import { HUMAN_REVIEW_LABEL } from "./review";

export interface DayGroup {
  key: string;
  label: string;
  items: ActivityItem[];
}

export interface ItemText {
  what: string;
  doc: string | null;
  detail: string | null;
  imported: boolean;
  href: string | null;
  tone: "critical" | "noise" | "check" | "issue";
}

const OUTCOME_LABEL: Record<string, string> = {
  FETCH_FAILED: "no se pudo descargar",
  ANALYSIS_FAILED: "análisis pendiente",
  DOCUMENT_REJECTED: "documento descartado por venir vacío o incompleto",
  CONCURRENT_UPDATE: "otra revisión la actualizó al mismo tiempo",
};

/** Día con que se agrupa: la Fecha_del_Documento en lo importado, el día en Santiago en lo demás. */
export function dayKey(item: ActivityItem): string {
  if (item.kind === "event" && item.ingest_mode === "BACKFILL" && item.published_at) return item.published_at;
  return santiagoDay(item.occurred_at);
}

export function dayLabel(key: string, now: Date): string {
  const today = santiagoDay(now.toISOString());
  const yesterday = santiagoDay(new Date(now.getTime() - 86_400_000).toISOString());
  if (key === today) return "Hoy";
  if (key === yesterday) return "Ayer";
  return shortDay(key);
}

/** Agrupa elementos consecutivos del mismo día, sin reordenar. */
export function groupByDay(items: ActivityItem[], now: Date): DayGroup[] {
  const groups: DayGroup[] = [];
  for (const item of items) {
    const key = dayKey(item);
    const last = groups[groups.length - 1];
    if (last && last.key === key) last.items.push(item);
    else groups.push({ key, label: dayLabel(key, now), items: [item] });
  }
  return groups;
}

export function actionsText(a: ActionsSummary): string | null {
  if (a.total === 0) return null;
  if (a.SUPERSEDED === a.total) return "Acciones reemplazadas por una versión posterior";
  const done = a.DISPATCHED;
  return `${done} de ${a.total} ${a.total === 1 ? "acción ejecutada" : "acciones ejecutadas"}`;
}

function between(from: string, to: string): string {
  const d1 = santiagoDay(from);
  const d2 = santiagoDay(to);
  if (d1 === d2) return `entre las ${timeHM(from)} y las ${timeHM(to)}`;
  return `entre el ${shortDay(d1)} y el ${shortDay(d2)}`;
}

export function describe(item: ActivityItem): ItemText {
  if (item.kind === "event") {
    const critical = item.event_type === "CRITICAL";
    const actions = critical ? actionsText(item.actions) : null;
    const review = item.human_review;
    // Con revisión humana, el motivo es el de la persona; el título del modelo no se presenta como resultado.
    const base = critical ? item.summary_title : review ? review.reason : item.noise_reason;
    return {
      what: critical ? "Cambio crítico" : review ? HUMAN_REVIEW_LABEL : "Ruido descartado",
      doc: item.source_name,
      detail: [base, actions].filter(Boolean).join(". ") || null,
      imported: item.ingest_mode === "BACKFILL",
      href: item.v2_label ? `/fuentes/${item.source_id}/${item.v2_label}` : `/fuentes/${item.source_id}`,
      tone: critical ? "critical" : "noise",
    };
  }
  if (item.kind === "checks") {
    const docs = item.sources_checked === 1 ? "1 documento revisado" : `${item.sources_checked} documentos revisados`;
    const when = item.count === 1 ? `a las ${timeHM(item.occurred_at)}` : between(item.oldest_at, item.occurred_at);
    return {
      what: item.count === 1 ? "1 revisión sin cambios" : `${item.count} revisiones sin cambios`,
      doc: null,
      detail: `${docs} ${when}`,
      imported: false,
      href: null,
      tone: "check",
    };
  }
  const issues = item.issues.map((i) => `${i.source_name}: ${OUTCOME_LABEL[i.outcome] ?? i.outcome}`);
  return {
    what: item.issues.length === 1 ? "Revisión con un problema" : `Revisión con ${item.issues.length} problemas`,
    doc: null,
    detail: issues.join(". "),
    imported: false,
    href: item.issues.length === 1 ? `/fuentes/${item.issues[0].source_id}` : null,
    tone: "issue",
  };
}
