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
  /** Copia registrada en formato `.eml`. */
  emlUrl: string | null;
}

export const DEMO_RECIPIENT = "Casilla de la demo pública";

export function noticeRecipient(recipient: string | null, profile: DeploymentProfile): string | null {
  if (!recipient) return null;
  return profile === "demo" ? DEMO_RECIPIENT : recipient;
}

export function mailReceipt(messageId: string | null | undefined): string {
  const id = messageId?.trim();
  if (!id) return "Sin confirmación de SES";
  // Los adaptadores locales guardan un Message-ID RFC en el .eml, no un ID devuelto por SES.
  return id.endsWith("@norma-clara.local>") ? "Guardado como .eml local" : "Aceptado por SES";
}

/** Línea bajo las fechas del detalle crítico. null = no hay nada que decir (Evento anterior al Aviso). */
export function noticeLine(
  notification: Notification | null | undefined,
  ingestMode: IngestMode,
  profile: DeploymentProfile,
): NoticeLine | null {
  if (ingestMode === "BACKFILL") {
    return { tone: "muted", icon: "–", text: "Sin aviso automático: evento importado del historial", recipient: null, emlUrl: null };
  }
  if (!notification) return null;
  const to = noticeRecipient(notification.recipient, profile);
  switch (notification.status) {
    case "SENT":
      return {
        tone: "ok",
        icon: "✓",
        text: `Aviso automático: ${notification.accepted_by_ses ? "Aceptado por SES" : mailReceipt(notification.message_id)}${notification.sent_at ? ` (${processedAt(notification.sent_at)})` : ""}`,
        recipient: to,
        emlUrl: notification.artifact_url ?? null,
      };
    case "PENDING":
    case "SENDING":
      return { tone: "pending", icon: "◷", text: "Aviso automático pendiente de envío", recipient: null, emlUrl: null };
    case "FAILED":
      return { tone: "failed", icon: "!", text: "No se pudo enviar el aviso automático", recipient: to, emlUrl: null };
    case "SKIPPED":
      return {
        tone: "pending",
        icon: "–",
        text:
          notification.reason === "NO_RECIPIENT"
            ? "Aviso automático no enviado: la fuente no tiene destinatario"
            : notification.reason === "DAILY_CAP"
              ? "Aviso automático no enviado: se alcanzó el tope diario"
              : "Aviso automático omitido",
        recipient: null,
        emlUrl: null,
      };
  }
}
