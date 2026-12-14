import { describe, expect, it } from "vitest";
import historyYaml from "../../../config/history.demo.yaml?raw";
import sourcesYaml from "../../../config/sources.demo.yaml?raw";
import { exampleHref, HERO, HERO_DIFF, HOME_EXAMPLES } from "./homeExamples";
// Lectura mínima del Archivo_de_Historial: fuente -> fechas `published_at`.
function historyDates(yaml: string): Map<string, string[]> {
  const out = new Map<string, string[]>();
  let current: string | null = null;
  for (const line of yaml.split("\n")) {
    const source = line.match(/^ {2}([a-z0-9_-]+):\s*$/);
    if (source) {
      current = source[1];
      out.set(current, []);
      continue;
    }
    const date = line.match(/^\s+- published_at:\s*"?(\d{4}-\d{2}-\d{2})"?/);
    if (date && current) out.get(current)!.push(date[1]);
  }
  return out;
}
describe("ejemplos del Inicio", () => {
  const dates = historyDates(historyYaml);
  const sourceIds = [...sourcesYaml.matchAll(/^\s+- source_id:\s*(\S+)/gm)].map((m) => m[1]);
  it.each(HOME_EXAMPLES)("$sourceId $publishedAt existe en la demo", (e) => {
    expect(sourceIds).toContain(e.sourceId);
    expect(dates.get(e.sourceId)).toContain(e.publishedAt);
  });
  it("cada fecha identifica una sola versión de su fuente", () => {
    for (const e of HOME_EXAMPLES) {
      expect(dates.get(e.sourceId)!.filter((d) => d === e.publishedAt)).toHaveLength(1);
    }
  });
  it("el enlace usa la fecha y no la etiqueta", () => {
    expect(exampleHref(HERO)).toBe("/fuentes/ordenanza-aduanas/2026-11-01");
  });
  it("los bloques de la animación caen dentro del documento", () => {
    expect(HERO_DIFF.reflowPages).toHaveLength(34);
    for (const p of [...HERO_DIFF.reflowPages, ...HERO_DIFF.textPages]) {
      expect(p).toBeGreaterThanOrEqual(1);
      expect(p).toBeLessThanOrEqual(HERO_DIFF.pages);
    }
    expect(HERO_DIFF.textPages).toContain(HERO_DIFF.criticalPage);
  });
});
