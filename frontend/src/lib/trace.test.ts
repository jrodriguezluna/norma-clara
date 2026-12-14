import { describe, expect, it } from "vitest";
import type { TraceStep } from "../api/client";
import { formatMs, revealSchedule, revealedCount, serviceParts, totalMs, traceDetail } from "./trace";

describe("evidencia del análisis", () => {
  const semantic: TraceStep = { step: "semantic", status: "passed", service: "Amazon Bedrock", ms: 20, detail: null };

  it("una etiqueta de servicio no confirma una consulta al modelo", () => {
    const legacy = { ...semantic, detail: "2 de 2 bloque(s) enviados, 80% menos tokens" };
    expect(traceDetail(legacy, false)).toContain("no confirma");
    expect(traceDetail(legacy, true)).toContain("no se consultó al modelo");
  });

  it("conserva la evidencia y los errores registrados y no atribuye consultas a pasos omitidos", () => {
    const detail = "Respuesta del modelo registrada: 2 de 2 bloques enviados (reducción estimada de tokens: 80%).";
    expect(traceDetail({ ...semantic, detail }, false)).toBe(detail);
    expect(traceDetail({ ...semantic, status: "failed", detail: "Análisis pendiente" }, false)).toBe("Análisis pendiente");
    expect(traceDetail({ ...semantic, status: "skipped" }, false)).toBeNull();
  });
});

describe("revealSchedule", () => {
  it("revela un paso cada 500 ms", () => {
    expect(revealSchedule(4, false)).toEqual([0, 500, 1000, 1500]);
  });
  it("sin animación muestra todo de inmediato", () => {
    expect(revealSchedule(3, true)).toEqual([0, 0, 0]);
  });
  it("cuenta los pasos visibles", () => {
    const s = revealSchedule(8, false);
    expect(revealedCount(s, 0)).toBe(1);
    expect(revealedCount(s, 999)).toBe(2);
    expect(revealedCount(s, 10_000)).toBe(8);
  });
});

describe("formato", () => {
  it("muestra los ms reales", () => {
    expect(formatMs(6840)).toBe("6.840 ms");
    expect(formatMs(0)).toBe("< 1 ms");
    expect(formatMs(null)).toBe("sin medir");
  });
  it("suma solo lo medido", () => {
    const t = [{ ms: 10 }, { ms: null }, { ms: 5 }] as TraceStep[];
    expect(totalMs(t)).toBe(15);
  });
  it("separa los servicios", () => {
    expect(serviceParts("PyMuPDF · AWS Lambda")).toEqual(["PyMuPDF", "AWS Lambda"]);
    expect(serviceParts(null)).toEqual([]);
  });
});

import { stagesFromEvent } from "./trace";
describe("stagesFromEvent", () => {
  it("corta en la etapa indicada", () => {
    expect(stagesFromEvent("STAGE_1_DIFF", true).map((s) => s.status)).toEqual(["passed", "stopped", "skipped", "skipped"]);
    expect(stagesFromEvent("STAGE_2_COSMETIC", true).map((s) => s.status)).toEqual(["passed", "passed", "stopped", "skipped"]);
    expect(stagesFromEvent("STAGE_3_CRITICAL", false).map((s) => s.status)).toEqual(["passed", "passed", "passed", "warning"]);
  });
});
