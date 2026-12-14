// Lógica pura del Recorrido del Proceso (Req. 40).
import type { TraceStep, TraceStepKey } from "../api/client";

export const STEP_LABEL: Record<TraceStepKey, string> = {
  fetch: "Obtener el documento",
  hash: "Comparar la huella",
  extract: "Extraer el texto",
  store: "Guardar la versión",
  diff: "Comparar párrafos",
  semantic: "Analizar el cambio",
  guardrail: "Verificar las citas",
  save: "Registrar el resultado",
};

export const REVEAL_PAUSE_MS = 500;
export const DEMO_NOTE =
  "Animación con fines demostrativos: el proceso real es mucho más rápido. Los tiempos que ves son los reales de cada paso.";

/** Instantes (ms desde el inicio) en que aparece cada paso. Sin animación, todos en 0. */
export function revealSchedule(n: number, reducedMotion: boolean, pause = REVEAL_PAUSE_MS): number[] {
  return Array.from({ length: n }, (_, i) => (reducedMotion ? 0 : i * pause));
}

/** Cuántos pasos se ven a los `elapsed` ms. */
export function revealedCount(schedule: number[], elapsed: number): number {
  return schedule.filter((t) => t <= elapsed).length;
}

const nf = new Intl.NumberFormat("es-CL");

/** "6.840 ms", "< 1 ms" o "sin medir". */
export function formatMs(ms: number | null): string {
  if (ms == null) return "sin medir";
  if (ms < 1) return "< 1 ms";
  return `${nf.format(ms)} ms`;
}

export function totalMs(trace: TraceStep[]): number {
  return trace.reduce((sum, s) => sum + (s.ms ?? 0), 0);
}

export function serviceParts(service: string | null): string[] {
  return service ? service.split(" · ").filter(Boolean) : [];
}

const STORAGE_PREFIX = "nc-recorrido:";

/** La animación corre una sola vez por Evento en la sesión (Req. 40.6). */
export function shouldAnimate(key: string, storage: Pick<Storage, "getItem"> | null): boolean {
  if (!storage) return true;
  try {
    return storage.getItem(STORAGE_PREFIX + key) == null;
  } catch {
    return true;
  }
}

export function markAnimated(key: string, storage: Pick<Storage, "setItem"> | null): void {
  try {
    storage?.setItem(STORAGE_PREFIX + key, "1");
  } catch {
    /* almacenamiento no disponible */
  }
}

export interface FallbackStage {
  key: "hash" | "diff" | "semantic" | "guardrail";
  label: string;
  status: "passed" | "stopped" | "warning" | "skipped";
}

/** Etapas derivadas de `stage_stopped` para Eventos sin Recorrido (Req. 40.11). */
export function stagesFromEvent(stageStopped: string, allVerified: boolean): FallbackStage[] {
  const order = ["STAGE_1_DIFF", "STAGE_2_COSMETIC", "STAGE_3_CRITICAL"];
  const reached = order.indexOf(stageStopped);
  const s = (i: number, last: FallbackStage["status"]): FallbackStage["status"] =>
    i < reached ? "passed" : i === reached ? last : "skipped";
  return [
    { key: "hash", label: "Comparar la huella", status: "passed" },
    { key: "diff", label: "Comparar párrafos", status: reached === 0 ? "stopped" : "passed" },
    { key: "semantic", label: "Analizar el cambio", status: reached < 1 ? "skipped" : reached === 1 ? "stopped" : "passed" },
    { key: "guardrail", label: "Verificar las citas", status: s(2, allVerified ? "passed" : "warning") },
  ];
}
