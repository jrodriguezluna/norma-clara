// Estado del Aviso por correo de un cambio crítico (Req. 42.3 a 42.5).
import type { DeploymentProfile, IngestMode, Notification } from "../api/client";
import { processedAt } from "./dates";

export type NoticeTone = "ok" | "pending" | "failed" | "muted";

export interface NoticeLine {
  tone: NoticeTone;
  icon: string;
  text: string;
  /** Destinatario a mostrar, o null si no corresponde. */
  recipient: string | null;
  /** Copia `.eml` del correo enviado. */
  emlUrl: string | null;
}

export const DEMO_RECIPIENT = "Casilla de la demo pública";

export function noticeRecipient(recipient: string | null, profile: DeploymentProfile): string | null {
  if (!recipient) return null;
  return profile === "demo" ? DEMO_RECIPIENT : recipient;
}

/** Línea bajo las fechas del detalle crítico. null = no hay nada que decir (Evento anterior al Aviso). */
export function noticeLine(
  notification: Notification | null | undefined,
  ingestMode: IngestMode,
  profile: DeploymentProfile,
): NoticeLine | null {
  if (ingestMode === "BACKFILL") {
    return { tone: "muted", icon: "–", text: "Sin aviso: evento importado del historial", recipient: null, emlUrl: null };
  }
  if (!notification) return null;
  const to = noticeRecipient(notification.recipient, profile);
  switch (notification.status) {
    case "SENT":
      return {
        tone: "ok",
        icon: "✓",
        text: `Aviso enviado por correo el ${processedAt(notification.sent_at)}`,
        recipient: to,
        emlUrl: notification.artifact_url ?? null,
      };
    case "PENDING":
    case "SENDING":
      return { tone: "pending", icon: "◷", text: "Aviso por enviar", recipient: null, emlUrl: null };
    case "FAILED":
      return { tone: "failed", icon: "!", text: "No se pudo enviar el aviso", recipient: to, emlUrl: null };
    case "SKIPPED":
      return {
        tone: "pending",
        icon: "–",
        text:
          notification.reason === "NO_RECIPIENT"
            ? "Aviso no enviado: la fuente no tiene destinatario"
            : "Aviso no enviado: se alcanzó el tope diario",
        recipient: null,
        emlUrl: null,
      };
  }
}
