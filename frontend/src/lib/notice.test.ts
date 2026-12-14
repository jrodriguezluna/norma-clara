import { describe, expect, it } from "vitest";
import type { Notification } from "../api/client";
import { DEMO_RECIPIENT, mailReceipt, noticeLine } from "./notice";

const base: Notification = {
  status: "PENDING",
  attempts: 0,
  recipient: null,
  claimed_at: null,
  sent_at: null,
  message_id: null,
  artifact_key: null,
  reason: null,
  artifact_url: null,
};
const n = (patch: Partial<Notification>): Notification => ({ ...base, ...patch });

describe("noticeLine", () => {
  it("aceptado por SES con MessageId: fecha de Chile, enlace y destinatario", () => {
    const sent = n({
      status: "SENT",
      sent_at: "2026-12-13T21:05:00Z",
      message_id: "0100019b-id-de-ses",
      recipient: "compliance@empresa.cl",
      artifact_url: "https://s3/notice.eml",
    });
    expect(noticeLine(sent, "SCHEDULED", "produccion")).toEqual({
      tone: "ok",
      icon: "✓",
      text: "Aviso automático: Aceptado por SES (13 dic 2026, 18:05)",
      recipient: "compliance@empresa.cl",
      emlUrl: "https://s3/notice.eml",
    });
    expect(noticeLine(sent, "LIVE", "demo")?.recipient).toBe(DEMO_RECIPIENT);
  });

  it("no equipara un .eml local o un registro sin identificador con aceptación por SES", () => {
    expect(mailReceipt("<local-123@norma-clara.local>")).toBe("Guardado como .eml local");
    expect(noticeLine(n({ status: "SENT" }), "LIVE", "demo")?.text).toBe("Aviso automático: Sin confirmación de SES");
  });

  it("pendiente o tomado por otro proceso: por enviar", () => {
    for (const status of ["PENDING", "SENDING"] as const) {
      const line = noticeLine(n({ status }), "LIVE", "demo");
      expect(line?.text).toBe("Aviso automático pendiente de envío");
      expect(line?.tone).toBe("pending");
    }
  });

  it("fallido, tope diario y sin destinatario", () => {
    expect(noticeLine(n({ status: "FAILED", attempts: 3 }), "LIVE", "demo")).toMatchObject({
      tone: "failed",
      icon: "!",
      text: "No se pudo enviar el aviso automático",
    });
    expect(noticeLine(n({ status: "SKIPPED", reason: "DAILY_CAP" }), "LIVE", "demo")?.text).toBe(
      "Aviso automático no enviado: se alcanzó el tope diario",
    );
    expect(noticeLine(n({ status: "SKIPPED", reason: "NO_RECIPIENT" }), "LIVE", "demo")?.text).toBe(
      "Aviso automático no enviado: la fuente no tiene destinatario",
    );
  });

  it("importado del historial: sin aviso, aunque no tenga estado", () => {
    expect(noticeLine(null, "BACKFILL", "demo")).toMatchObject({
      tone: "muted",
      text: "Sin aviso automático: evento importado del historial",
      emlUrl: null,
    });
  });

  it("evento en vivo anterior al aviso: no muestra nada", () => {
    expect(noticeLine(null, "LIVE", "demo")).toBeNull();
    expect(noticeLine(undefined, "SCHEDULED", "produccion")).toBeNull();
  });
});
