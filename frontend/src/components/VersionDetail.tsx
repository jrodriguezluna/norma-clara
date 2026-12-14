import type { Change, EventDetail, ProposedAction, TimelineVersion } from "../api/client";
import { processedAt, shortDay } from "../lib/dates";
import { type NoticeTone, noticeLine } from "../lib/notice";
import { HUMAN_REVIEW_LABEL, citedPages } from "../lib/review";
import { formatMs } from "../lib/trace";
import { useNav } from "../nav";
import { ActionCard } from "./ActionCard";
import { ProcessTrace, StageFallback } from "./ProcessTrace";
import { ImportedTag, Loading, Notice } from "./ui";
import { WordDiff } from "./WordDiff";

const STAGE_TEXT: Record<string, string> = {
  STAGE_1_DIFF: "Se descartó al comparar los párrafos: el texto es el mismo, solo cambió el formato.",
  STAGE_2_COSMETIC: "Se descartó al analizar el cambio: el texto cambió, pero no obliga a hacer nada distinto.",
};

/** "Vigente desde" para BCN (fecha de vigencia) y "Publicada el" para los demás (Req. 36.6). */
function docDateLabel(note: string | null): string {
  return note && /vigente/i.test(note) ? "Vigente desde" : "Publicada el";
}

const NOTICE_TONE: Record<NoticeTone, string> = {
  ok: "text-[#1f6f3a]",
  pending: "text-alerta",
  failed: "text-falla",
  muted: "text-grafito",
};

/** Estado del Aviso por correo, bajo las fechas del detalle crítico (Req. 42.3 a 42.5). */
function NoticeStatus({ event }: { event: EventDetail }) {
  const { profile } = useNav();
  const line = noticeLine(event.notification, event.ingest_mode, profile);
  if (!line) return null;
  return (
    <p className="-mt-2 mb-4 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm" role="status">
      <span className={`font-bold ${NOTICE_TONE[line.tone]}`}>
        <span aria-hidden className="font-extrabold">
          {line.icon}{" "}
        </span>
        {line.text}
      </span>
      {line.recipient && <span className="text-grafito">Para: {line.recipient}</span>}
      {line.emlUrl && (
        <a className="enlace" href={line.emlUrl} target="_blank" rel="noreferrer">
          Ver copia del aviso (.eml)
        </a>
      )}
    </p>
  );
}

function Meta({ v, event }: { v: TimelineVersion; event: EventDetail | null }) {
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-x-7 gap-y-1.5 text-sm text-grafito">
        <span>
          <b className="text-tinta">{v.version_label}</b>
          {event?.v1_label ? ` comparada con ${event.v1_label}` : ""}
        </span>
        <span>
          {v.published_at ? (
            <>
              {docDateLabel(v.origin_note)} <b className="text-tinta">{shortDay(v.published_at)}</b>
            </>
          ) : (
            "El portal no informa la fecha del documento"
          )}
        </span>
        <span>Procesada por Norma Clara el {processedAt(v.processed_at)}</span>
        {v.event?.ingest_mode === "BACKFILL" && <ImportedTag />}
      </div>
      {event?.event_type === "CRITICAL" && <NoticeStatus event={event} />}
    </>
  );
}

function pdfPage(url: string | null, page: number | null) {
  return url ? `${url}#page=${page ?? 1}` : undefined;
}

function Clause({ change, event }: { change: Change; event: EventDetail }) {
  const pages = citedPages(change);
  const page = pages.v2 || pages.v1;
  return (
    <section className="border-t border-tinta pt-3.5 not-first:mt-7">
      <header className="mb-2.5 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h4 className="text-[15px] font-bold">
          {change.clause_ref}, página {page}
        </h4>
        {change.citation_verified ? (
          <span className="text-[13px] text-[#1f6f3a]">
            <span aria-hidden className="font-extrabold">
              ✓{" "}
            </span>
            Cita verificada en el PDF
          </span>
        ) : (
          <span className="text-[13px] font-bold text-alerta">
            <span aria-hidden>! </span>
            {change.numeric_mismatch ? "Un número citado no coincide con el PDF" : "Cita no verificada: revísala en el PDF"}
          </span>
        )}
      </header>
      {change.verbatim_before || change.verbatim_after ? (
        <WordDiff before={change.verbatim_before} after={change.verbatim_after} className="max-w-[68ch]" />
      ) : null}
      {!change.verbatim_before && <p className="mt-1 text-[13px] text-grafito">Texto agregado en esta versión.</p>}
      {!change.verbatim_after && <p className="mt-1 text-[13px] text-grafito">Texto eliminado en esta versión.</p>}
      <p className="mt-4 max-w-[64ch] text-[15px]">
        <b>Qué hacer:</b> {change.action_required}
      </p>
      <p className="mt-2 flex flex-wrap gap-x-4 text-[13px]">
        <a className="enlace" href={pdfPage(event.presigned_url_v1, pages.v1)} target="_blank" rel="noreferrer">
          Ver {event.v1_label} en la página {pages.v1}
        </a>
        <a className="enlace" href={pdfPage(event.presigned_url_v2, pages.v2)} target="_blank" rel="noreferrer">
          Ver {event.v2_label} en la página {pages.v2}
        </a>
      </p>
    </section>
  );
}

/** Lo que dijo el modelo antes de que una persona reclasificara el Evento. Se muestra marcado como tal. */
function ModelAnalysis({ event }: { event: EventDetail }) {
  if (!event.summary_title && event.changes.length === 0) return null;
  return (
    <details className="mt-8 border-t border-linea pt-3">
      <summary className="cursor-pointer font-bold">Ver el análisis original del modelo</summary>
      <div className="mt-3">
        <Notice>
          Esto lo escribió el modelo antes de la revisión. Una persona decidió después que no obliga a actuar, así que no es la
          conclusión de Norma Clara.
        </Notice>
        <p className="mt-4 mb-1 text-[13px] text-grafito">Título que propuso el modelo</p>
        <p className="mb-4 max-w-[64ch] text-[17px] font-bold">{event.summary_title}</p>
        {event.business_impact && (
          <>
            <p className="mb-1 text-[13px] text-grafito">Impacto que describió el modelo</p>
            <p className="mb-6 max-w-[64ch] text-[15px]">{event.business_impact}</p>
          </>
        )}
        {event.changes.map((c, i) => (
          <Clause key={i} change={c} event={event} />
        ))}
      </div>
    </details>
  );
}

function HumanReviewBox({ event }: { event: EventDetail }) {
  const r = event.human_review;
  if (!r) return null;
  const discarded = r.discarded_actions;
  return (
    <div className="mb-6 max-w-[64ch] border-l-4 border-grafito bg-papel px-4 py-3">
      <p className="mb-1 text-[13px] font-bold">Revisión humana el {shortDay(r.reviewed_at)}</p>
      <p className="text-[17px]">{r.reason}</p>
      <p className="mt-2 text-[13px] text-grafito">
        La decisión es de una persona, no del modelo. No se envió ninguna alerta
        {discarded > 0
          ? ` y se descartaron ${discarded} ${discarded === 1 ? "acción propuesta" : "acciones propuestas"} por el modelo.`
          : "."}
      </p>
    </div>
  );
}

function HowAnalyzed({ event }: { event: EventDetail }) {
  const hasTrace = !!event.trace?.length;
  const allVerified = event.changes.length > 0 && event.changes.every((c) => c.citation_verified);
  return (
    <details key={event.event_id} className="mt-8 border-t border-linea pt-3">
      <summary className="cursor-pointer font-bold select-none">
        Recorrido guardado del evento
      </summary>
      <div className="mt-3 space-y-3 text-sm">
        <p className="text-grafito">
          {event.ingest_mode === "BACKFILL"
            ? "Este evento se registró durante la importación del historial, no durante una revisión en vivo."
            : event.ingest_mode === "SCHEDULED"
              ? "Este evento se registró en una revisión programada."
              : "Este evento se registró durante una revisión manual."}
        </p>
        {event.trace?.length ? (
          <ProcessTrace trace={event.trace} latencyMs={event.latency_ms} analysisCached={event.analysis_cached} />
        ) : (
          <>
            <p className="text-grafito">El registro solo conserva el resultado por etapa, no el detalle de cada paso.</p>
            <StageFallback stageStopped={event.stage_stopped} allVerified={allVerified} />
            <p className="text-grafito">Duración registrada: {formatMs(event.latency_ms)}.</p>
          </>
        )}
        <ul className="space-y-0.5 text-[13px] text-grafito">
          {!hasTrace && event.analysis_cached && <li>Se reutilizó un análisis en caché.</li>}
          {event.reflow_hunks_dropped > 0 && (
            <li>{event.reflow_hunks_dropped} bloque(s) que solo cambiaron de página se descartaron antes del análisis.</li>
          )}
          <li className="break-all">
            Huella SHA-256 de {event.v2_label}: {event.v2_sha256}
          </li>
        </ul>
      </div>
    </details>
  );
}

function Partial({ event }: { event: EventDetail }) {
  if (!event.hunks_truncated) return null;
  return (
    <div className="mb-5">
      <Notice>
        Análisis parcial: se analizaron {event.hunks_sent} de {event.hunks_total} bloques modificados. Revisa el PDF para ver el
        resto.
      </Notice>
    </div>
  );
}

interface Props {
  version: TimelineVersion;
  event: EventDetail | null;
  loading: boolean;
  error: string | null;
  onActionChange: (a: ProposedAction) => void;
}

export function VersionDetail({ version: v, event, loading, error, onActionChange }: Props) {
  const shell = (children: React.ReactNode) => (
    <article className="hoja pila mt-[18px] px-5 py-6 sm:px-9 sm:py-8" aria-labelledby="version-titulo">
      <Meta v={v} event={event} />
      {children}
    </article>
  );

  if (v.event && loading) return shell(<Loading text="Cargando el detalle de la versión…" />);
  if (v.event && error) return shell(<p className="text-falla">{error}</p>);

  if (!v.event || !event) {
    const pending = v.pipeline_outcome === "ANALYSIS_FAILED";
    return shell(
      <>
        <span className={pending ? "sello-suave border-alerta text-alerta" : "sello-suave"}>
          {pending ? "Análisis pendiente" : "Versión inicial"}
        </span>
        <h1 id="version-titulo" className="mt-2.5 mb-3 max-w-[30ch] font-ley text-[23px] leading-tight font-[650] sm:text-[28px]">
          {pending ? "Se detectó una versión nueva y su análisis quedó pendiente" : "Primera versión registrada"}
        </h1>
        <p className="mb-5 max-w-[64ch] text-[17px]">
          {pending
            ? "Norma Clara volverá a analizarla en la próxima revisión. Mientras tanto, la versión anterior sigue como base."
            : "Desde esta versión Norma Clara compara cada copia nueva del documento."}
        </p>
        <dl className="grid max-w-xl grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 text-[15px]">
          <dt className="text-grafito">{docDateLabel(v.origin_note)}</dt>
          <dd>{v.published_at ? shortDay(v.published_at) : "Sin fecha informada"}</dd>
          <dt className="text-grafito">Procedencia</dt>
          <dd>
            {v.origin_url && /^https?:/.test(v.origin_url) ? (
              <a className="enlace" href={v.origin_url} target="_blank" rel="noreferrer">
                {v.origin_note || "Portal oficial"}
              </a>
            ) : (
              v.origin_note || "Portal oficial"
            )}
          </dd>
          <dt className="text-grafito">Páginas</dt>
          <dd>{v.page_count}</dd>
          <dt className="text-grafito">PDF</dt>
          <dd>
            {v.pdf_url ? (
              <a className="enlace font-bold" href={v.pdf_url} target="_blank" rel="noreferrer">
                Abrir el PDF de {v.version_label}
              </a>
            ) : (
              "No disponible"
            )}
          </dd>
          <dt className="text-grafito">Huella</dt>
          <dd className="text-[13px] break-all text-grafito">{v.sha256}</dd>
        </dl>
      </>,
    );
  }

  if (event.event_type === "NOISE") {
    const reviewed = event.human_review != null;
    return shell(
      <>
        <span className="sello-suave text-grafito">{reviewed ? HUMAN_REVIEW_LABEL : "Ruido descartado"}</span>
        <h1 id="version-titulo" className="mt-2.5 mb-3 max-w-[30ch] font-ley text-[23px] leading-tight font-[650] sm:text-[28px]">
          {reviewed
            ? "Una persona decidió que este cambio no obliga a actuar"
            : event.stage_stopped === "STAGE_2_COSMETIC" && event.summary_title
              ? event.summary_title
              : "Solo cambió el formato"}
        </h1>
        {reviewed ? (
          <HumanReviewBox event={event} />
        ) : (
          <>
            {event.noise_reason && <p className="mb-2 max-w-[64ch] text-[17px]">{event.noise_reason}</p>}
            <p className="mb-6 max-w-[64ch] text-grafito">
              {STAGE_TEXT[event.stage_stopped] ? `${STAGE_TEXT[event.stage_stopped]} ` : ""}No se envió ninguna alerta.
            </p>
          </>
        )}
        <Partial event={event} />
        {event.noise_hunks.length > 0 && (
          <section>
            <h2 className="mb-3 font-ley text-lg font-[650]">Lo que cambió en el texto</h2>
            <div className="space-y-5">
              {event.noise_hunks.map((h, i) => (
                <div key={i} className="border-t border-linea pt-3">
                  <p className="mb-1 text-[13px] text-grafito">
                    Página {h.page_v2 ?? h.page_v1 ?? "sin dato"}
                  </p>
                  <WordDiff before={h.removed_text} after={h.added_text} className="max-w-[68ch]" />
                </div>
              ))}
            </div>
          </section>
        )}
        {reviewed && <ModelAnalysis event={event} />}
        <HowAnalyzed event={event} />
      </>,
    );
  }

  const unverified = event.changes.some((c) => !c.citation_verified);
  return shell(
    <>
      <span className="sello">
        <span aria-hidden>! </span>Cambio crítico
      </span>
      <h1 id="version-titulo" className="mt-2.5 mb-3 max-w-[30ch] font-ley text-[23px] leading-tight font-[650] tracking-[-0.005em] sm:text-[28px]">
        {event.summary_title}
      </h1>
      <p className="mb-6 max-w-[64ch] text-[17px]">{event.business_impact}</p>
      <Partial event={event} />
      {unverified && (
        <div className="mb-5">
          <Notice>Hay citas que no se encontraron tal cual en el PDF. Revísalas antes de actuar.</Notice>
        </div>
      )}
      {event.changes.map((c, i) => (
        <Clause key={i} change={c} event={event} />
      ))}
      {event.proposed_actions.length > 0 && (
        <section className="mt-8">
          <h2 className="mb-1 font-ley text-lg font-[650]">Acciones propuestas</h2>
          <p className="mb-3 text-[13px] text-grafito">Requieren tu aprobación y son independientes del aviso automático del evento.</p>
          <div className="space-y-3">
            {event.proposed_actions.map((a) => (
              <ActionCard
                key={a.action_id}
                action={a}
                sourceId={event.source_id}
                eventId={event.event_id}
                recipient={event.source?.owner_email ?? ""}
                onChange={onActionChange}
              />
            ))}
          </div>
        </section>
      )}
      <HowAnalyzed event={event} />
    </>,
  );
}
