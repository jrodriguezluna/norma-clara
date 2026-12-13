import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, type CycleResult, type RadarResponse, type Source } from "../api/client";
import { Stepper } from "../components/Stepper";
import { Card, ErrorBox, Mono, StatusBadge, timeAgo } from "../components/ui";
import { useNav } from "../nav";

function Metric({ label, value, tone }: { label: string; value: number; tone: string }) {
  return (
    <Card className="px-5 py-4">
      <div className="text-xs font-semibold tracking-wide text-slate-500 uppercase">{label}</div>
      <div className={`mt-1 font-mono text-3xl font-semibold ${tone}`}>{value}</div>
    </Card>
  );
}

function ActionLink({ source }: { source: Source }) {
  if (source.current_status === "CRITICAL_CHANGE" && source.latest_critical_event_id) {
    return (
      <Link
        className="font-medium text-red-700 hover:underline"
        to={`/eventos/${source.source_id}/${source.latest_critical_event_id}`}
      >
        Ver →
      </Link>
    );
  }
  if (source.current_status === "NOISE_FILTERED") {
    return (
      <Link className="font-medium text-slate-600 hover:underline" to="/ruido">
        Log →
      </Link>
    );
  }
  return <span className="text-slate-400">OK</span>;
}

export default function Radar() {
  const { refresh: refreshNav, profile } = useNav();
  const [data, setData] = useState<RadarResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState<string | null>(null);
  const [result, setResult] = useState<CycleResult | null>(null);
  const [resetMsg, setResetMsg] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const [uploadTarget, setUploadTarget] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await api.radar());
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const after = async () => {
    await load();
    refreshNav();
  };

  const runCycle = async (sourceId: string) => {
    setRunning(sourceId);
    setResult(null);
    setError(null);
    try {
      setResult(await api.check(sourceId));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setRunning(null);
      await after();
    }
  };

  const onFile = async (file: File | undefined) => {
    if (!file || !uploadTarget) return;
    setRunning(uploadTarget);
    setResult(null);
    setError(null);
    try {
      setResult(await api.upload(uploadTarget, file));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setRunning(null);
      setUploadTarget(null);
      if (fileInput.current) fileInput.current.value = "";
      await after();
    }
  };

  const resetDemo = async () => {
    setResetMsg("Reiniciando la demo…");
    setResult(null);
    try {
      await api.resetDemo();
      setResetMsg("Demo reiniciada: v1 procesado en cada caso y caso 2 ya filtrado como ruido.");
    } catch (e) {
      setResetMsg((e as Error).message);
    }
    await after();
  };

  const runningName = data?.sources.find((s) => s.source_id === (result?.source_id ?? running))?.name;

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <Metric label="Documentos vigilados" value={data?.metrics.watched ?? 0} tone="text-slate-900" />
        <Metric label="Ruido descartado (0 spam)" value={data?.metrics.noise_discarded ?? 0} tone="text-slate-500" />
        <Metric label="Cambios críticos" value={data?.metrics.critical_pending ?? 0} tone="text-red-600" />
      </div>

      {error && <ErrorBox message={error} />}

      {(running || result) && (
        <Card className="px-5 py-4">
          <div className="mb-3 text-sm font-medium text-slate-900">
            Ciclo en vivo{runningName ? `: ${runningName}` : ""}
          </div>
          {running && !result ? (
            <p className="text-sm text-slate-600">Ejecutando embudo anti-ruido…</p>
          ) : (
            result && <Stepper result={result} />
          )}
        </Card>
      )}

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-5 py-3">
          <h2 className="text-sm font-semibold text-slate-900">Fuentes oficiales monitoreadas</h2>
          <div className="flex items-center gap-3">
            {resetMsg && <span className="text-xs text-slate-600">{resetMsg}</span>}
            {profile === "demo" && (
              <button
                type="button"
                onClick={resetDemo}
                className="rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Reiniciar demo
              </button>
            )}
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs text-slate-500 uppercase">
              <tr>
                <th className="px-5 py-2 font-medium">Documento / Organismo</th>
                <th className="px-3 py-2 font-medium">Versión</th>
                <th className="px-3 py-2 font-medium">Última rev.</th>
                <th className="px-3 py-2 font-medium">Estado</th>
                <th className="px-3 py-2 font-medium">Acción</th>
                <th className="px-5 py-2 text-right font-medium">Vigilancia</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data?.sources.map((s) => (
                <tr key={s.source_id} className="align-middle">
                  <td className="px-5 py-3">
                    <div className="font-medium text-slate-900">{s.name}</div>
                    <div className="text-xs text-slate-500">
                      {s.agency} · <Mono>{s.connector_type}</Mono>
                    </div>
                  </td>
                  <td className="px-3 py-3">
                    <Mono>{s.latest_version_label ?? "—"}</Mono>
                  </td>
                  <td className="px-3 py-3 text-slate-600">{timeAgo(s.last_checked_at)}</td>
                  <td className="px-3 py-3">
                    <StatusBadge status={s.current_status} />
                  </td>
                  <td className="px-3 py-3">
                    <ActionLink source={s} />
                  </td>
                  <td className="px-5 py-3 text-right whitespace-nowrap">
                    {s.connector_type === "MANUAL" && (
                      <button
                        type="button"
                        className="mr-2 rounded-md border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                        disabled={running !== null}
                        onClick={() => {
                          setUploadTarget(s.source_id);
                          fileInput.current?.click();
                        }}
                      >
                        Subir PDF
                      </button>
                    )}
                    <button
                      type="button"
                      className="rounded-md bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-slate-700 disabled:opacity-50"
                      disabled={running !== null}
                      onClick={() => runCycle(s.source_id)}
                    >
                      {running === s.source_id ? "Ejecutando…" : "▶ Ejecutar ciclo en vivo"}
                    </button>
                  </td>
                </tr>
              ))}
              {data && data.sources.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-5 py-6 text-center text-slate-500">
                    No hay fuentes registradas. Ejecuta <Mono>scripts/seed.py</Mono>.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
      <input
        ref={fileInput}
        type="file"
        accept="application/pdf"
        className="hidden"
        onChange={(e) => onFile(e.target.files?.[0])}
      />
    </div>
  );
}
