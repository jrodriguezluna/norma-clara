import { describe, expect, it } from "vitest";
import type { Notification } from "../api/client";
import { DEMO_RECIPIENT, noticeLine } from "./notice";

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
  it("enviado: fecha y hora de Chile, enlace al correo y destinatario", () => {
    const sent = n({
      status: "SENT",
      sent_at: "2026-12-13T21:05:00Z",
      recipient: "compliance@empresa.cl",
      artifact_url: "https://s3/notice.eml",
    });
    expect(noticeLine(sent, "SCHEDULED", "produccion")).toEqual({
      tone: "ok",
      icon: "✓",
      text: "Aviso enviado por correo el 13 dic 2026, 18:05",
      recipient: "compliance@empresa.cl",
      emlUrl: "https://s3/notice.eml",
    });
    expect(noticeLine(sent, "LIVE", "demo")?.recipient).toBe(DEMO_RECIPIENT);
  });

  it("pendiente o tomado por otro proceso: por enviar", () => {
    for (const status of ["PENDING", "SENDING"] as const) {
      const line = noticeLine(n({ status }), "LIVE", "demo");
      expect(line?.text).toBe("Aviso por enviar");
      expect(line?.tone).toBe("pending");
    }
  });

  it("fallido, tope diario y sin destinatario", () => {
    expect(noticeLine(n({ status: "FAILED", attempts: 3 }), "LIVE", "demo")).toMatchObject({
      tone: "failed",
      icon: "!",
      text: "No se pudo enviar el aviso",
    });
    expect(noticeLine(n({ status: "SKIPPED", reason: "DAILY_CAP" }), "LIVE", "demo")?.text).toBe(
      "Aviso no enviado: se alcanzó el tope diario",
    );
    expect(noticeLine(n({ status: "SKIPPED", reason: "NO_RECIPIENT" }), "LIVE", "demo")?.text).toBe(
      "Aviso no enviado: la fuente no tiene destinatario",
    );
  });

  it("importado del historial: sin aviso, aunque no tenga estado", () => {
    expect(noticeLine(null, "BACKFILL", "demo")).toMatchObject({
      tone: "muted",
      text: "Sin aviso: evento importado del historial",
      emlUrl: null,
    });
  });

  it("evento en vivo anterior al aviso: no muestra nada", () => {
    expect(noticeLine(null, "LIVE", "demo")).toBeNull();
    expect(noticeLine(undefined, "SCHEDULED", "produccion")).toBeNull();
  });
});
