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
  "La revisión ya terminó. Esta animación muestra el recorrido registrado, no su progreso en vivo.";

export function traceDetail(step: TraceStep, analysisCached: boolean): string | null {
  if (step.step === "semantic" && (step.status === "passed" || step.status === "stopped")) {
    if (analysisCached) return "Se reutilizó el análisis en caché; no se consultó al modelo en esta revisión.";
    if (!step.detail || step.detail.includes("bloque(s) enviados")) {
      return "Este registro no confirma si se consultó a un modelo externo.";
    }
  }
  return step.detail === "Descargado por la Carga_Historica" ? "PDF obtenido durante la carga del historial" : step.detail;
}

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
