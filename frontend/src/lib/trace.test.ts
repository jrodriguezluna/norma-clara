import { describe, expect, it } from "vitest";
import type { TraceStep } from "../api/client";
import { formatMs, markAnimated, revealSchedule, revealedCount, serviceParts, shouldAnimate, totalMs } from "./trace";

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

describe("una vez por sesión", () => {
  it("anima solo la primera vez", () => {
    const store = new Map<string, string>();
    const storage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) };
    expect(shouldAnimate("e1", storage)).toBe(true);
    markAnimated("e1", storage);
    expect(shouldAnimate("e1", storage)).toBe(false);
    expect(shouldAnimate("e2", storage)).toBe(true);
    expect(shouldAnimate("e1", null)).toBe(true);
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
