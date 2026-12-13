import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type Change, type EventDetail, type ProposedAction } from "../api/client";
import { ActionCard } from "../components/ActionCard";
import { WordDiff } from "../components/WordDiff";
import { Card, ErrorBox, Mono, SeverityBadge, formatDate } from "../components/ui";
import { useNav } from "../nav";

const DELTA_LABEL: Record<string, string> = {
  THRESHOLD_INCREASED: "Umbral modificado",
  DEADLINE_SHORTENED: "Plazo modificado",
  NEW_REQUIREMENT_ADDED: "Requisito nuevo",
  REQUIREMENT_REMOVED: "Requisito eliminado",
  PENALTY_MODIFIED: "Multa modificada",
  OTHER_OPERATIONAL: "Cambio operativo",
};

function pdfLink(url: string | null, page: number) {
  return url ? `${url}#page=${page}` : undefined;
}

function PdfButton({ url, page, label }: { url: string | null; page: number; label: string }) {
  return (
    <a
      href={pdfLink(url, page)}
      target="_blank"
      rel="noreferrer"
      className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
    >
      {label}
    </a>
  );
}

function ChangeBlock({ change, event }: { change: Change; event: EventDetail }) {
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-2.5">
        <div className="flex items-center gap-2">
          <Mono className="font-semibold text-slate-900">{change.clause_ref}</Mono>
          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-600">
            {DELTA_LABEL[change.delta_type] ?? change.delta_type}
          </span>
        </div>
        <div className="flex items-center gap-2 text-xs">
          {change.citation_verified ? (
            <span className="font-medium text-emerald-700">
              ✓ Score <Mono>{change.verification_score}/100</Mono>
            </span>
          ) : (
            <span className="rounded bg-amber-100 px-2 py-0.5 font-semibold text-amber-900">
              ⚠ Cita no verificada — score <Mono>{change.verification_score}/100</Mono>
            </span>
          )}
          <PdfButton url={event.presigned_url_v1} page={change.page_v1} label={`v1 pág. ${change.page_v1}`} />
          <PdfButton url={event.presigned_url_v2} page={change.page_v2} label={`v2 pág. ${change.page_v2}`} />
        </div>
      </div>
      {!change.citation_verified && change.numeric_mismatch && (
        <div className="border-b border-amber-200 bg-amber-50 px-4 py-2 text-xs font-medium text-amber-900">
          Un número citado no coincide con el PDF
        </div>
      )}
      <div className="grid md:grid-cols-2">
        <div className="border-slate-200 bg-red-50 p-4 text-sm text-red-950 md:border-r">
          <div className="mb-2 text-xs font-semibold tracking-wide text-red-800 uppercase">
            Antes ({event.v1_label} — Pág. {change.page_v1})
          </div>
          {change.verbatim_before ? (
            <WordDiff before={change.verbatim_before} after={change.verbatim_after} side="before" />
          ) : (
            <p className="text-red-800 italic">(no existía en la versión anterior)</p>
          )}
        </div>
        <div className="bg-green-50 p-4 text-sm text-green-950">
          <div className="mb-2 text-xs font-semibold tracking-wide text-green-800 uppercase">
            Después ({event.v2_label} — Pág. {change.page_v2})
          </div>
          {change.verbatim_after ? (
            <WordDiff before={change.verbatim_before} after={change.verbatim_after} side="after" />
          ) : (
            <p className="text-green-800 italic">(eliminado en la nueva versión)</p>
          )}
        </div>
      </div>
      <div className="border-t border-slate-200 px-4 py-2.5 text-sm text-slate-700">
        <span className="font-medium text-slate-900">Acción requerida: </span>
        {change.action_required}
      </div>
    </Card>
  );
}

export default function Inspector() {
  const { sourceId = "", eventId = "" } = useParams();
  const { refresh: refreshNav } = useNav();
  const [event, setEvent] = useState<EventDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .event(sourceId, eventId)
      .then(setEvent)
      .catch((e) => setError((e as Error).message));
  }, [sourceId, eventId]);

  if (error) return <ErrorBox message={error} />;
  if (!event) return <p className="text-sm text-slate-600">Cargando evento…</p>;

  const allVerified = event.changes.length > 0 && event.changes.every((c) => c.citation_verified);
  const tooltip = event.changes
    .map(
      (c) =>
        `${c.clause_ref}: verificado contra texto extraído de ${event.v1_label} (pág. ${c.page_v1}) y ${event.v2_label} (pág. ${c.page_v2}) — Score: ${c.verification_score}/100`,
    )
    .join("\n");
  const first = event.changes[0];

  const onActionChange = async (updated: ProposedAction) => {
    setEvent({
      ...event,
      proposed_actions: event.proposed_actions.map((a) => (a.action_id === updated.action_id ? updated : a)),
    });
    try {
      setEvent(await api.event(sourceId, eventId));
    } catch {
      /* se mantiene el estado local */
    }
    refreshNav();
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <Link to="/" className="text-slate-600 hover:text-slate-900">
          ← Volver al Radar
        </Link>
        <span className="text-slate-300">|</span>
        <span className="font-medium text-slate-900">
          {event.source?.name} ({event.v1_label} → {event.v2_label})
        </span>
      </div>

      <Card className="space-y-3 px-5 py-4">
        <div className="flex flex-wrap items-center gap-3">
          <SeverityBadge severity={event.severity} />
          <h1 className="text-lg font-semibold text-slate-900">{event.summary_title}</h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {allVerified ? (
            <span className="group relative">
              <span
                tabIndex={0}
                aria-describedby="verify-tip"
                className="inline-flex cursor-help items-center rounded-md bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white"
              >
                ✓ Citas verificadas determinísticamente
              </span>
              <span
                id="verify-tip"
                role="tooltip"
                className="pointer-events-none absolute top-full left-0 z-10 mt-2 hidden w-[28rem] rounded-md bg-slate-900 px-3 py-2 font-mono text-xs whitespace-pre-line text-white shadow-lg group-focus-within:block group-hover:block"
              >
                {tooltip}
              </span>
            </span>
          ) : (
            <span className="rounded-md bg-amber-100 px-2.5 py-1 text-xs font-semibold text-amber-900">
              ⚠ Hay citas sin verificar: revísalas contra el PDF
            </span>
          )}
          {first && (
            <>
              <PdfButton url={event.presigned_url_v1} page={first.page_v1} label="Abrir PDF v1" />
              <PdfButton url={event.presigned_url_v2} page={first.page_v2} label="Abrir PDF v2" />
            </>
          )}
        </div>
        <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-600">
          <span>
            Tokens ahorrados vs. PDF completo: <Mono className="text-slate-900">{event.token_reduction_pct}%</Mono>
          </span>
          <span>
            Latencia: <Mono>{event.latency_ms} ms</Mono>
          </span>
          <span>
            Detectado: <Mono>{formatDate(event.created_at)}</Mono>
          </span>
          {event.analysis_cached && <span>(análisis en caché)</span>}
          {event.hunks_truncated && <span className="text-amber-700">Diff truncado a 24.000 caracteres</span>}
        </div>
      </Card>

      <Card className="px-5 py-4">
        <div className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Impacto operativo</div>
        <p className="mt-1 text-sm text-slate-800">{event.business_impact}</p>
      </Card>

      <section className="space-y-4">
        {event.changes.map((c, i) => (
          <ChangeBlock key={i} change={c} event={event} />
        ))}
      </section>

      <section>
        <h2 className="mb-3 text-xs font-semibold tracking-wide text-slate-500 uppercase">
          Acciones propuestas por el agente (aprobación humana)
        </h2>
        <div className="grid gap-4 lg:grid-cols-3">
          {event.proposed_actions.map((a) => (
            <ActionCard
              key={a.action_id}
              action={a}
              sourceId={sourceId}
              eventId={eventId}
              recipient={event.source?.owner_email ?? ""}
              onChange={onActionChange}
            />
          ))}
        </div>
      </section>

      <footer className="space-y-0.5 text-xs text-slate-500">
        <div>
          SHA-256 v1: <Mono>{event.v1_sha256}</Mono>
        </div>
        <div>
          SHA-256 v2: <Mono>{event.v2_sha256}</Mono>
        </div>
      </footer>
    </div>
  );
}
