import { describe, expect, it } from "vitest";
import type { CycleResult } from "../api/client";
import { checkMessage } from "./checks";

const base: Omit<CycleResult, "outcome"> = { source_id: "s", stage_stopped: null, event_id: null, token_reduction_pct: null,
  latency_ms: 1, analysis_cached: false, ocr_used: false, version_label: "v4", message: null, stages: [] };

describe("checkMessage", () => {
  it("sin cambios menciona la Fecha_del_Documento", () => {
    const m = checkMessage({ ...base, outcome: "NO_CHANGE" } as CycleResult, { latest_published_at: "2026-12-13" });
    expect(m).toEqual({ text: "Sin cambios desde el 13-12-2026", tone: "ok", label: null });
    expect(checkMessage({ ...base, outcome: "NO_CHANGE" } as CycleResult, { latest_published_at: null }).text).toBe("Sin cambios");
  });
  it("un crítico lleva a la versión nueva", () => {
    expect(checkMessage({ ...base, outcome: "CRITICAL" } as CycleResult, {})).toMatchObject({
      text: "Nueva versión: cambio crítico", label: "v4" });
  });
  it("una falla de descarga no apunta a ninguna versión", () => {
    expect(checkMessage({ ...base, outcome: "FETCH_FAILED" } as CycleResult, {}).label).toBeNull();
  });
  it("distingue formato de cambios de texto sin impacto", () => {
    expect(checkMessage({ ...base, outcome: "NOISE", stage_stopped: "STAGE_1_DIFF" } as CycleResult, {}).text).toContain("formato");
    expect(checkMessage({ ...base, outcome: "NOISE", stage_stopped: "STAGE_2_COSMETIC" } as CycleResult, {}).text).toContain("no requiere actuar");
  });
});
