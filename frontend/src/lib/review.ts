// Revisión humana: una persona reclasificó un Evento como ruido (Req. 30.10, 36.8).
import type { Change } from "../api/client";

export const HUMAN_REVIEW_LABEL = "Reclasificado como ruido en revisión humana";

/** Página donde se encontró la cita: la siguiente a la citada por el modelo, si la cita estaba ahí (Req. 8.12). */
export function citedPages(c: Pick<Change, "page_v1" | "page_v2" | "verified_page_v1" | "verified_page_v2">) {
  return { v1: c.verified_page_v1 ?? c.page_v1, v2: c.verified_page_v2 ?? c.page_v2 };
}
