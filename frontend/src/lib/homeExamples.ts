// Ejemplos fijos del Inicio. Cada uno apunta a una versión por su Fecha_del_Documento,
// que es un dato del documento oficial y no cambia aunque se renumeren las versiones.
// homeExamples.test.ts comprueba que cada fecha exista en config/history.demo.yaml.
export interface HomeExample {
  sourceId: string;
  publishedAt: string; // AAAA-MM-DD, vigencia de la versión que trae el cambio
}
export const HERO: HomeExample = { sourceId: "ordenanza-aduanas", publishedAt: "2026-11-01" };
export const NOISE_EXAMPLE: HomeExample = { sourceId: "codigo-trabajo-dt", publishedAt: "2026-11-02" };
export const CRITICAL_EXAMPLE: HomeExample = { sourceId: "ley-compras-publicas", publishedAt: "2026-11-01" };
export const HOME_EXAMPLES = [HERO, NOISE_EXAMPLE, CRITICAL_EXAMPLE];
export const exampleHref = (e: HomeExample) => `/fuentes/${e.sourceId}/${e.publishedAt}`;
/**
 * Comparación real de la Ordenanza de Aduanas, versión vigente desde 17-09-2025 contra la
 * vigente desde 01-11-2026 (75 páginas). Reproducida con diff_engine.diff + drop_reflow
 * sobre los textos extraídos: 36 bloques distintos, 34 solo de paginación.
 * Cada número es la página (de la versión nueva) donde cae un bloque.
 */
export const HERO_DIFF = {
  pages: 75,
  reflowPages: [1, 3, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 61, 63, 65, 65, 66, 70, 73, 74],
  textPages: [1, 58],
  criticalPage: 58,
};
