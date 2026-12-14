// Mensaje breve tras "Revisar ahora" (Req. 37.2 y 37.4).
import type { CycleResult, Source } from "../api/client";
import { tableDay } from "./dates";

export interface CheckMessage {
  text: string;
  tone: "ok" | "critical" | "warning" | "error";
  /** Versión a la que conviene ir, si la revisión creó una. */
  label: string | null;
}

export const COOLDOWN_TEXT = "Esta fuente se revisó hace menos de un minuto";

export function checkMessage(res: CycleResult, source: Pick<Source, "latest_published_at">): CheckMessage {
  switch (res.outcome) {
    case "NO_CHANGE": {
      const since = source.latest_published_at ? ` desde el ${tableDay(source.latest_published_at)}` : "";
      return { text: `Sin cambios${since}`, tone: "ok", label: null };
    }
    case "INITIAL_SNAPSHOT":
      return { text: "Primera versión registrada", tone: "ok", label: res.version_label };
    case "CRITICAL":
      return { text: "Nueva versión: cambio crítico", tone: "critical", label: res.version_label };
    case "NOISE":
      return {
        text: res.stage_stopped === "STAGE_1_DIFF"
          ? "Nueva versión: solo cambió el formato, sin alertas"
          : "Nueva versión: el cambio no requiere actuar, sin alertas",
        tone: "ok", label: res.version_label,
      };
    case "ANALYSIS_FAILED":
      return { text: "Nueva versión detectada: el análisis quedó pendiente y se reintentará", tone: "warning", label: res.version_label };
    case "DOCUMENT_REJECTED":
      return { text: "El portal entregó un documento vacío o incompleto: se mantiene la versión anterior", tone: "warning", label: null };
    case "FETCH_FAILED":
      return { text: "No se pudo descargar el documento: se reintentará en la próxima revisión", tone: "error", label: null };
    default:
      return { text: "Otra revisión actualizó esta fuente al mismo tiempo: vuelve a cargar la página", tone: "warning", label: null };
  }
}
