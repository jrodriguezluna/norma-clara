import { describe, expect, it } from "vitest";
import type { TimelineVersion } from "../api/client";
import { buildNodes, moveIndex, selectedIndex, visibleWindow } from "./timeline";

function v(label: string, ts: string, published: string | null, kind?: "CRITICAL" | "NOISE", outcome?: string): TimelineVersion {
  return {
    version_label: label,
    version_ts: ts,
    published_at: published,
    processed_at: "2026-12-14T02:27:55Z",
    origin_note: null,
    origin_url: null,
    pipeline_outcome: outcome ?? (kind ? (kind === "CRITICAL" ? "SUBSTANTIVE_CHANGE" : "COSMETIC_DISCARDED") : "INITIAL_SNAPSHOT"),
    page_count: 1,
    sha256: "x",
    pdf_url: null,
    event: kind
      ? {
          event_id: `e-${label}`,
          event_type: kind,
          severity: "HIGH",
          summary_title: `Título ${label}`,
          noise_reason: kind === "NOISE" ? "Solo cambió la paginación" : null,
          ingest_mode: "BACKFILL",
          hunks_truncated: false,
          actions: { total: 0, PENDING_APPROVAL: 0, DISPATCHED: 0, DISMISSED: 0, SUPERSEDED: 0 },
        }
      : null,
  };
}

const VERSIONS = [
  v("v3", "20261214T000003Z", "2024-10-24", "CRITICAL"),
  v("v1", "20261214T000001Z", "2023-07-07"),
  v("v2", "20261214T000002Z", "2023-11-23", "NOISE"),
  v("v4", "20261214T000004Z", null, undefined, "ANALYSIS_FAILED"),
];

describe("buildNodes", () => {
  it("ordena por version_ts y asigna forma por tipo", () => {
    const nodes = buildNodes(VERSIONS);
    expect(nodes.map((n) => n.label)).toEqual(["v1", "v2", "v3", "v4"]);
    expect(nodes.map((n) => n.kind)).toEqual(["initial", "noise", "critical", "pending"]);
  });

  it("usa la Fecha_del_Documento y lo dice en el aria-label", () => {
    const [first, , third, fourth] = buildNodes(VERSIONS);
    expect(first.dateLines).toEqual(["7 jul", "2023"]);
    expect(third.ariaLabel).toBe("v3, 24 oct 2024, cambio crítico");
    expect(third.tooltip).toBe("Título v3");
    expect(fourth.hasDocDate).toBe(false);
    expect(fourth.ariaLabel).toContain("procesada el");
  });

  it("marca como punteado el tramo de más de 12 meses", () => {
    const nodes = buildNodes(VERSIONS);
    expect(nodes.map((n) => n.longGapBefore)).toEqual([false, false, false, true]);
    const close = buildNodes([v("v1", "1", "2024-01-10"), v("v2", "2", "2025-01-10", "NOISE")]);
    expect(close[1].longGapBefore).toBe(false);
    const far = buildNodes([v("v1", "1", "2024-01-10"), v("v2", "2", "2025-02-11", "NOISE")]);
    expect(far[1].longGapBefore).toBe(true);
  });
});

describe("selectedIndex", () => {
  const nodes = buildNodes(VERSIONS);
  it("elige la versión pedida", () => {
    expect(selectedIndex(nodes, "v2")).toEqual({ index: 1, found: true });
  });
  it("sin etiqueta o con 'ultima' elige la última", () => {
    expect(selectedIndex(nodes, undefined)).toEqual({ index: 3, found: true });
    expect(selectedIndex(nodes, "ultima")).toEqual({ index: 3, found: true });
  });
  it("acepta la fecha de vigencia en lugar de la etiqueta", () => {
    expect(selectedIndex(nodes, "2023-11-23")).toEqual({ index: 1, found: true });
    expect(selectedIndex(nodes, "2024-10-24")).toEqual({ index: 2, found: true });
    expect(selectedIndex(nodes, "2030-01-01")).toEqual({ index: 3, found: false });
  });
  it("si dos versiones comparten fecha elige la más reciente", () => {
    const twins = buildNodes([v("v1", "1", "2026-11-01"), v("v2", "2", "2026-11-01", "NOISE"), v("v3", "3", "2026-12-01")]);
    expect(selectedIndex(twins, "2026-11-01")).toEqual({ index: 1, found: true });
  });
  it("con una etiqueta inexistente cae en la última y lo informa", () => {
    expect(selectedIndex(nodes, "v99")).toEqual({ index: 3, found: false });
    expect(selectedIndex([], "v1")).toEqual({ index: -1, found: false });
  });
});

describe("moveIndex", () => {
  it("mueve con flechas sin salirse y salta con Inicio y Fin", () => {
    expect(moveIndex(0, "ArrowLeft", 4)).toBe(0);
    expect(moveIndex(1, "ArrowRight", 4)).toBe(2);
    expect(moveIndex(3, "ArrowRight", 4)).toBe(3);
    expect(moveIndex(2, "Home", 4)).toBe(0);
    expect(moveIndex(0, "End", 4)).toBe(3);
    expect(moveIndex(0, "a", 4)).toBeNull();
  });
});

describe("visibleWindow", () => {
  it("si todo cabe muestra todo", () => {
    expect(visibleWindow(5, 4, 9)).toEqual({ start: 0, end: 5, fits: true });
  });
  it("centra el seleccionado y se acota a los bordes", () => {
    expect(visibleWindow(10, 5, 4)).toEqual({ start: 3, end: 7, fits: false });
    expect(visibleWindow(10, 0, 4)).toEqual({ start: 0, end: 4, fits: false });
    expect(visibleWindow(10, 9, 4)).toEqual({ start: 6, end: 10, fits: false });
  });
  it("siempre contiene al seleccionado", () => {
    for (let n = 1; n < 15; n++)
      for (let cap = 1; cap < 12; cap++)
        for (let s = 0; s < n; s++) {
          const w = visibleWindow(n, s, cap);
          expect(w.start).toBeLessThanOrEqual(s);
          expect(w.end).toBeGreaterThan(s);
          expect(w.end - w.start).toBe(Math.min(n, cap));
        }
  });
});

describe("revisión humana en la línea de tiempo", () => {
  it("el nodo de ruido reclasificado lo dice en el aria-label y el tooltip", () => {
    const base = v("v2", "20261214T000002Z", "2025-07-11", "NOISE");
    const reviewed = {
      ...base,
      event: { ...base.event!, human_review: { decision: "NOISE" as const, reason: "Regla interna", reviewed_at: "2026-12-14" } },
    };
    const [node] = buildNodes([reviewed]);
    expect(node.kind).toBe("noise");
    expect(node.ariaLabel).toBe("v2, 11 jul 2025, reclasificado como ruido en revisión humana");
    expect(node.tooltip).toBe("Reclasificado como ruido en revisión humana: Regla interna");
  });
});
