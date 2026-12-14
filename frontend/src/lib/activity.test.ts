import { describe, expect, it } from "vitest";
import type { ActivityChecks, ActivityEvent, ActivityItem } from "../api/client";
import { HUMAN_REVIEW_LABEL } from "./review";
import { actionsText, describe as describeItem, groupByDay } from "./activity";

const NOW = new Date("2026-12-13T21:00:00Z"); // 18:00 en Santiago (UTC-3)

function ev(over: Partial<ActivityEvent> = {}): ActivityEvent {
  return {
    kind: "event",
    id: "e1",
    occurred_at: "2026-11-01T00:00:00Z",
    source_id: "ordenanza-aduanas",
    source_name: "Ordenanza de Aduanas",
    event_type: "CRITICAL",
    severity: "HIGH",
    summary_title: "Sube la multa mínima",
    noise_reason: null,
    v1_label: "v7",
    v2_label: "v8",
    published_at: "2026-11-01",
    processed_at: "2026-12-13T10:00:00Z",
    ingest_mode: "BACKFILL",
    hunks_truncated: false,
    actions: { total: 3, PENDING_APPROVAL: 2, DISPATCHED: 1, DISMISSED: 0, SUPERSEDED: 0 },
    ...over,
  };
}

const checks: ActivityChecks = {
  kind: "checks",
  id: "r1",
  occurred_at: "2026-12-13T21:00:00Z",
  oldest_at: "2026-12-13T03:00:00Z",
  count: 4,
  sources_checked: 7,
};

describe("groupByDay", () => {
  it("agrupa por día sin reordenar y nombra Hoy y Ayer", () => {
    const items: ActivityItem[] = [
      checks,
      ev({ id: "live", ingest_mode: "LIVE", occurred_at: "2026-12-12T15:00:00Z" }),
      ev(),
      ev({ id: "e2", source_name: "Ley 19.886" }),
    ];
    const groups = groupByDay(items, NOW);
    expect(groups.map((g) => g.label)).toEqual(["Hoy", "Ayer", "1 nov 2026"]);
    expect(groups.map((g) => g.items.length)).toEqual([1, 1, 2]);
  });

  it("lo importado se agrupa por la Fecha_del_Documento, no por la hora UTC", () => {
    // 2026-11-01T00:00Z es el 31 de octubre en Santiago: debe seguir en el 1 nov.
    expect(groupByDay([ev()], NOW)[0].key).toBe("2026-11-01");
  });

  it("un evento en vivo usa el día en Santiago", () => {
    const late = ev({ ingest_mode: "LIVE", occurred_at: "2026-12-14T02:00:00Z" }); // 23:00 del 13
    expect(groupByDay([late], NOW)[0].label).toBe("Hoy");
  });
});

describe("textos", () => {
  it("resume las acciones", () => {
    expect(actionsText(ev().actions)).toBe("1 de 3 acciones ejecutadas");
    expect(actionsText({ total: 3, PENDING_APPROVAL: 0, DISPATCHED: 0, DISMISSED: 0, SUPERSEDED: 3 })).toBe(
      "Acciones reemplazadas por una versión posterior",
    );
    expect(actionsText({ total: 0, PENDING_APPROVAL: 0, DISPATCHED: 0, DISMISSED: 0, SUPERSEDED: 0 })).toBeNull();
  });

  it("describe un crítico importado con enlace a su versión", () => {
    const t = describeItem(ev());
    expect(t).toMatchObject({ what: "Cambio crítico", doc: "Ordenanza de Aduanas", imported: true,
      href: "/fuentes/ordenanza-aduanas/v8" });
    expect(t.detail).toBe("Sube la multa mínima. 1 de 3 acciones ejecutadas");
  });

  it("describe el ruido con su motivo", () => {
    const t = describeItem(ev({ event_type: "NOISE", noise_reason: "Solo cambió la portada", ingest_mode: "LIVE" }));
    expect(t).toMatchObject({ what: "Ruido descartado", detail: "Solo cambió la portada", imported: false });
  });

  it("describe las revisiones agrupadas con su rango", () => {
    const t = describeItem(checks);
    expect(t.what).toBe("4 revisiones sin cambios");
    expect(t.detail).toBe("7 documentos revisados entre las 00:00 y las 18:00");
    expect(describeItem({ ...checks, count: 1 }).what).toBe("1 revisión sin cambios");
  });

  it("describe una revisión con problemas", () => {
    const t = describeItem({
      kind: "check", id: "r2", occurred_at: NOW.toISOString(), trigger: "SCHEDULED", sources_checked: 7,
      issues: [{ source_id: "ley", source_name: "Ley 19.886", outcome: "FETCH_FAILED", message: "HTTP 503" }],
    });
    expect(t).toMatchObject({ what: "Revisión con un problema", detail: "Ley 19.886: no se pudo descargar",
      href: "/fuentes/ley" });
  });
});

describe("revisión humana", () => {
  it("un ruido reclasificado por una persona lo dice y muestra el motivo, no el título del modelo", () => {
    const t = describeItem(
      ev({
        event_type: "NOISE",
        summary_title: "Título del modelo",
        noise_reason: "Reclasificado como ruido en revisión humana: regla interna",
        human_review: { decision: "NOISE", reason: "Regla interna del tribunal", reviewed_at: "2026-12-14" },
      }),
    );
    expect(t.what).toBe(HUMAN_REVIEW_LABEL);
    expect(t.what).toBe("Reclasificado como ruido en revisión humana");
    expect(t.detail).toBe("Regla interna del tribunal");
    expect(t.tone).toBe("noise");
  });
  it("el ruido normal sigue igual", () => {
    expect(describeItem(ev({ event_type: "NOISE", noise_reason: "Solo paginación" })).what).toBe("Ruido descartado");
  });
});
