import { describe, expect, it } from "vitest";
import type { RadarResponse, Source } from "../api/client";
import { hideManualSources } from "./radar";

const src = (source_id: string, connector_type: Source["connector_type"]) => ({ source_id, connector_type }) as Source;

describe("hideManualSources", () => {
  it("oculta las fuentes de carga manual y recalcula los documentos vigilados", () => {
    const r: RadarResponse = {
      metrics: { watched: 3, noise_discarded: 1, critical_pending: 2, noise_events: 4 },
      sources: [src("ordenanza", "CHILE_BCN"), src("manual", "MANUAL"), src("bases", "CHILE_HTTP")],
    };
    const out = hideManualSources(r);
    expect(out.sources.map((s) => s.source_id)).toEqual(["ordenanza", "bases"]);
    expect(out.metrics).toEqual({ watched: 2, noise_discarded: 1, critical_pending: 2, noise_events: 4 });
  });
});
