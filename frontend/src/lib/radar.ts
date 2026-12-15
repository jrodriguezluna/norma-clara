// La carga manual de PDF no se ofrece por ahora en la interfaz: cualquiera podría subir dos
// documentos sin relación y generar un evento falso. Las fuentes MANUAL se ocultan del Radar
// y no cuentan como documentos vigilados.
import type { RadarResponse } from "../api/client";

export function hideManualSources(r: RadarResponse): RadarResponse {
  const sources = r.sources.filter((s) => s.connector_type !== "MANUAL");
  return { ...r, sources, metrics: { ...r.metrics, watched: sources.length } };
}
