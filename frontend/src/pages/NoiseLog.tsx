import { useEffect, useState } from "react";
import { api, type NoiseEntry } from "../api/client";
import { Card, ErrorBox, Mono, formatDate } from "../components/ui";

const STAGE_LABEL: Record<string, string> = {
  STAGE_1_DIFF: "Etapa 1: Diff",
  STAGE_2_COSMETIC: "Etapa 2: Semántico",
};

export default function NoiseLog() {
  const [events, setEvents] = useState<NoiseEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .noiseLog()
      .then((r) => setEvents(r.events))
      .catch((e) => setError((e as Error).message));
  }, []);

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-lg font-semibold text-slate-900">Registro de ruido descartado</h1>
        <p className="text-sm text-slate-600">
          Re-subidas y cambios de formato que el embudo descartó sin alertar al equipo.
        </p>
      </div>
      {error && <ErrorBox message={error} />}
      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs text-slate-500 uppercase">
              <tr>
                <th className="px-5 py-2 font-medium">Fecha</th>
                <th className="px-3 py-2 font-medium">Documento</th>
                <th className="px-3 py-2 font-medium">Versión</th>
                <th className="px-3 py-2 font-medium">Etapa de corte</th>
                <th className="px-3 py-2 font-medium">Motivo</th>
                <th className="px-5 py-2 text-right font-medium">Alertas enviadas</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {events?.map((e) => (
                <tr key={`${e.source_id}/${e.event_id}`}>
                  <td className="px-5 py-3 whitespace-nowrap">
                    <Mono>{formatDate(e.created_at)}</Mono>
                  </td>
                  <td className="px-3 py-3 text-slate-900">{e.source_name}</td>
                  <td className="px-3 py-3 whitespace-nowrap">
                    <Mono>
                      {e.v1_label} → {e.v2_label}
                    </Mono>
                  </td>
                  <td className="px-3 py-3 whitespace-nowrap text-slate-600">
                    {STAGE_LABEL[e.stage_stopped] ?? e.stage_stopped}
                  </td>
                  <td className="px-3 py-3 text-slate-700">{e.noise_reason}</td>
                  <td className="px-5 py-3 text-right">
                    <Mono className="font-semibold text-slate-900">{e.alerts_sent}</Mono>
                  </td>
                </tr>
              ))}
              {events && events.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-5 py-6 text-center text-slate-500">
                    Aún no hay ruido descartado.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
