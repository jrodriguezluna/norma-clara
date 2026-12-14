import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  api,
  ApiError,
  type ActivityItem,
  type CycleResult,
  type EventDetail,
  type ProposedAction,
  type RadarResponse,
  type Source,
  type TimelineResponse,
} from "../api/client";
import { ActivityList } from "../components/ActivityList";
import { ProcessTrace } from "../components/ProcessTrace";
import { ErrorBox, Loading, Notice } from "../components/ui";
import { VersionDetail } from "../components/VersionDetail";
import { VersionTimeline } from "../components/VersionTimeline";
import { checkMessage, COOLDOWN_TEXT, type CheckMessage } from "../lib/checks";
import { tableDay, timeAgo, timeHM } from "../lib/dates";
import { buildNodes, isDocDate, selectedIndex } from "../lib/timeline";
import { useNav } from "../nav";

const MSG_CLS: Record<CheckMessage["tone"], string> = {
  ok: "text-tinta",
  critical: "font-bold text-tinta",
  warning: "text-alerta",
  error: "text-falla",
};

function dateWord(s: Source): string {
  return s.connector_type === "CHILE_BCN" ? "vigente desde" : "publicada el";
}

function SourceStatus({ s }: { s: Source }) {
  if (!s.latest_version_label) {
    return (
      <>
        <strong className="block text-[15px]">Aún sin revisar</strong>
        <span className="text-grafito">la primera revisión registra la versión base</span>
      </>
    );
  }
  const version = s.latest_published_at
    ? `${s.latest_version_label}, ${dateWord(s)} ${tableDay(s.latest_published_at)}`
    : s.latest_version_label;
  if (s.current_status === "CRITICAL_CHANGE") {
    return (
      <>
        <span className="sello">
          <span aria-hidden>! </span>Cambio crítico
        </span>
        <span className="mt-1 block">{version}</span>
      </>
    );
  }
  return (
    <>
      <strong className="block text-[15px]">{s.current_status === "NOISE_FILTERED" ? "Ruido descartado" : "Sin cambios"}</strong>
      <span>{version}</span>
      <span className="block text-grafito">revisado {timeAgo(s.last_checked_at)}</span>
    </>
  );
}

interface RowProps {
  s: Source;
  selected: boolean;
  busy: boolean;
  disabled: boolean;
  message: CheckMessage | null;
  onCheck: () => void;
  onUpload: () => void;
}

function SourceRow({ s, selected, busy, disabled, message, onCheck, onUpload }: RowProps) {
  return (
    <li
      aria-current={selected ? "true" : undefined}
      className={`relative grid grid-cols-1 gap-x-5 gap-y-1 border-t border-linea px-5 py-4 first:border-t-0 hover:bg-[#fafafa] md:grid-cols-[minmax(0,1fr)_auto] ${
        selected ? "shadow-[inset_5px_0_0_var(--color-resaltador)]" : ""
      }`}
    >
      <div className="min-w-0">
        <h3 className="font-ley text-lg leading-snug font-semibold">
          <Link to={`/fuentes/${s.source_id}`} className="after:absolute after:inset-0 after:content-['']">
            {s.name}
          </Link>
        </h3>
        <p className="text-sm text-grafito">
          {s.agency}
          {s.reference_url && (
            <>
              {", "}
              <a href={s.reference_url} target="_blank" rel="noreferrer" className="enlace relative z-10">
                página oficial
              </a>
            </>
          )}
        </p>
      </div>
      <div className="relative z-10 text-sm md:row-span-2 md:self-center md:text-right">
        <SourceStatus s={s} />
        <div className="mt-1.5">
          {s.connector_type === "MANUAL" ? (
            <button type="button" className="boton-chico" disabled={disabled} onClick={onUpload}>
              {busy ? "Analizando…" : "Subir PDF"}
            </button>
          ) : (
            <button type="button" className="boton-chico" disabled={disabled} onClick={onCheck}>
              {busy ? "Revisando…" : "Revisar ahora"}
            </button>
          )}
        </div>
      </div>
      <p className={`relative z-10 text-sm md:col-start-1 ${message ? MSG_CLS[message.tone] : ""}`} aria-live="polite">
        {message?.text}
        {message?.label && message.tone !== "ok" && (
          <>
            {" "}
            <Link to={`/fuentes/${s.source_id}/${message.label}`} className="enlace">
              Ver la versión {message.label}
            </Link>
          </>
        )}
      </p>
    </li>
  );
}

interface LiveCheck {
  sourceId: string;
  result: CycleResult;
  at: string;
  message: CheckMessage;
}

export default function Radar() {
  const { sourceId, label } = useParams();
  const navigate = useNavigate();
  const { refresh: refreshNav } = useNav();
  const [radar, setRadar] = useState<RadarResponse | null>(null);
  const [activity, setActivity] = useState<ActivityItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [timeline, setTimeline] = useState<TimelineResponse | null>(null);
  const [timelineError, setTimelineError] = useState<string | null>(null);
  const [event, setEvent] = useState<EventDetail | null>(null);
  const [eventLoading, setEventLoading] = useState(false);
  const [eventError, setEventError] = useState<string | null>(null);
  const [checking, setChecking] = useState<string | null>(null);
  const [messages, setMessages] = useState<Record<string, CheckMessage>>({});
  const [live, setLive] = useState<LiveCheck | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const uploadTarget = useRef<string | null>(null);
  const historyRef = useRef<HTMLDivElement>(null);
  const scrollPending = useRef(false);
  const liveRef = useRef<HTMLElement>(null);

  const loadRadar = useCallback(async () => {
    try {
      const [r, a] = await Promise.all([api.radar(), api.activity({ limit: 10 })]);
      setRadar(r);
      setActivity(a.items);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  const loadTimeline = useCallback(async (sid: string) => {
    try {
      setTimeline(await api.timeline(sid));
      setTimelineError(null);
    } catch (e) {
      setTimeline(null);
      setTimelineError((e as ApiError).status === 404 ? "No encontramos esa fuente." : (e as Error).message);
    }
  }, []);

  useEffect(() => {
    loadRadar();
  }, [loadRadar]);

  useEffect(() => {
    setLive(null);
    if (!sourceId) {
      setTimeline(null);
      return;
    }
    scrollPending.current = true;
    setTimeline((t) => (t?.source.source_id === sourceId ? t : null));
    loadTimeline(sourceId);
  }, [sourceId, loadTimeline]);

  const nodes = useMemo(() => (timeline ? buildNodes(timeline.versions) : []), [timeline]);
  const { index: selected, found } = selectedIndex(nodes, label);
  const node = selected >= 0 ? nodes[selected] : null;
  const eventId = node?.version.event?.event_id ?? null;

  useEffect(() => {
    if (!sourceId || !eventId) {
      setEvent(null);
      return;
    }
    let cancelled = false;
    setEventLoading(true);
    setEventError(null);
    api
      .event(sourceId, eventId)
      .then((e) => !cancelled && setEvent(e))
      .catch((e) => !cancelled && setEventError((e as Error).message))
      .finally(() => !cancelled && setEventLoading(false));
    return () => {
      cancelled = true;
    };
  }, [sourceId, eventId]);

  // Al abrir una fuente, la historia queda a la vista (sobre todo en el teléfono).
  useEffect(() => {
    if (!timeline || !scrollPending.current) return;
    scrollPending.current = false;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    historyRef.current?.scrollIntoView({ block: "start", behavior: reduced ? "auto" : "smooth" });
  }, [timeline]);

  useEffect(() => {
    if (!live) return;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    liveRef.current?.scrollIntoView({ block: "nearest", behavior: reduced ? "auto" : "smooth" });
  }, [live]);

  const afterRun = async (sid: string, res: CycleResult | null, msg: CheckMessage) => {
    setMessages((m) => ({ ...m, [sid]: msg }));
    if (res && sid === sourceId) setLive({ sourceId: sid, result: res, at: new Date().toISOString(), message: msg });
    await loadRadar();
    refreshNav();
    if (sid === sourceId) {
      await loadTimeline(sid);
      if (msg.label) navigate(`/fuentes/${sid}/${msg.label}`, { preventScrollReset: true });
    }
  };

  const failMessage = (e: unknown): CheckMessage => {
    const err = e as ApiError;
    return err.status === 429
      ? { text: COOLDOWN_TEXT, tone: "warning", label: null }
      : { text: err.message, tone: "error", label: null };
  };

  const runCheck = async (s: Source) => {
    setChecking(s.source_id);
    try {
      const res = await api.check(s.source_id);
      const row = radar?.sources.find((x) => x.source_id === s.source_id) ?? s;
      await afterRun(s.source_id, res, checkMessage(res, row));
    } catch (e) {
      await afterRun(s.source_id, null, failMessage(e));
    } finally {
      setChecking(null);
    }
  };

  const onFile = async (file: File | undefined) => {
    const sid = uploadTarget.current;
    if (!file || !sid) return;
    const s = radar?.sources.find((x) => x.source_id === sid);
    setChecking(sid);
    try {
      const res = await api.upload(sid, file);
      await afterRun(sid, res, checkMessage(res, s ?? {}));
    } catch (e) {
      await afterRun(sid, null, failMessage(e));
    } finally {
      setChecking(null);
      uploadTarget.current = null;
      if (fileInput.current) fileInput.current.value = "";
    }
  };

  const startUpload = (sid: string) => {
    uploadTarget.current = sid;
    fileInput.current?.click();
  };

  const onActionChange = async (updated: ProposedAction) => {
    if (event) {
      setEvent({
        ...event,
        proposed_actions: event.proposed_actions.map((a) => (a.action_id === updated.action_id ? updated : a)),
      });
    }
    if (sourceId && eventId) api.event(sourceId, eventId).then(setEvent).catch(() => {});
    loadRadar();
    refreshNav();
  };

  const m = radar?.metrics;
  const source = timeline?.source;
  const now = new Date();

  return (
    <div className="grid items-start gap-9 lg:grid-cols-[minmax(0,1fr)_330px]">
      <div className="min-w-0">
        <h2 className="mb-1 font-ley text-[21px] leading-tight font-[650]">Documentos que vigilas</h2>
        {m && (
          <p className="mb-3.5 text-sm text-grafito">
            {m.critical_pending === 1
              ? "1 cambio crítico espera tu revisión."
              : `${m.critical_pending} cambios críticos esperan tu revisión.`}{" "}
            {m.noise_discarded === 1
              ? "1 cambio de formato se descartó sin avisarte."
              : `${m.noise_discarded} cambios de formato se descartaron sin avisarte.`}
          </p>
        )}
        {error && <ErrorBox message={error} />}
        {!radar && !error && <Loading text="Cargando documentos…" />}
        {radar && (
          <ul className="hoja">
            {radar.sources.map((s) => (
              <SourceRow
                key={s.source_id}
                s={s}
                selected={s.source_id === sourceId}
                busy={checking === s.source_id}
                disabled={checking !== null}
                message={messages[s.source_id] ?? null}
                onCheck={() => runCheck(s)}
                onUpload={() => startUpload(s.source_id)}
              />
            ))}
            {radar.sources.length === 0 && (
              <li className="px-5 py-6 text-grafito">
                No hay fuentes registradas. Decláralas en el Archivo de Fuentes y ejecuta scripts/seed.py.
              </li>
            )}
          </ul>
        )}

        <div ref={historyRef} className="scroll-mt-4 pt-10">
          {!sourceId && radar && radar.sources.length > 0 && (
            <p className="text-sm text-grafito">Elige un documento para ver su historia y qué cambió en cada versión.</p>
          )}
          {sourceId && timelineError && <ErrorBox message={timelineError} />}
          {sourceId && !timeline && !timelineError && <Loading text="Cargando la historia del documento…" />}
          {source && timeline && nodes.length === 0 && (
            <section className="hoja px-6 py-5">
              <h2 className="font-ley text-[21px] font-[650]">Historia de {source.name}</h2>
              <p className="mt-2 text-grafito">
                Todavía no hay versiones. {source.connector_type === "MANUAL" ? "Sube el PDF" : "Pulsa Revisar ahora"} para
                registrar la primera.
              </p>
            </section>
          )}
          {source && node && (
            <>
              {!found && (
                <div className="mb-3">
                  <Notice>
                    {isDocDate(label)
                      ? `No hay una versión vigente desde el ${tableDay(label)}. Te mostramos la más reciente.`
                      : `No existe la versión ${label}. Te mostramos la más reciente.`}
                  </Notice>
                </div>
              )}
              <VersionTimeline
                title={`Historia de ${source.name}`}
                nodes={nodes}
                selected={selected}
                onSelect={(i) => navigate(`/fuentes/${source.source_id}/${nodes[i].label}`, { preventScrollReset: true })}
                showNext={source.connector_type !== "MANUAL"}
                nextCheckAt={timeline!.next_check_at}
                extra={
                  source.connector_type === "MANUAL" ? (
                    <button type="button" className="boton-chico mr-1.5 h-[34px]" disabled={checking !== null}
                      onClick={() => startUpload(source.source_id)}>
                      {checking === source.source_id ? "Analizando…" : "Subir PDF"}
                    </button>
                  ) : (
                    <button type="button" className="boton-chico mr-1.5 h-[34px]" disabled={checking !== null}
                      onClick={() => runCheck(source)}>
                      {checking === source.source_id ? "Revisando…" : "Revisar ahora"}
                    </button>
                  )
                }
              />
              {live && live.sourceId === source.source_id && (
                <section ref={liveRef} className="hoja mt-[18px] scroll-mt-4 px-5 py-5 sm:px-9" aria-labelledby="revision-en-vivo">
                  <header className="mb-3 flex items-start justify-between gap-4">
                    <div>
                      <h2 id="revision-en-vivo" className="font-ley text-lg font-[650]">
                        Revisión de las {timeHM(live.at)}
                      </h2>
                      <p className={`text-sm ${MSG_CLS[live.message.tone]}`}>{live.message.text}</p>
                    </div>
                    <button type="button" className="boton-chico shrink-0" onClick={() => setLive(null)}>
                      Cerrar
                    </button>
                  </header>
                  <details open className="text-sm">
                    <summary className="cursor-pointer font-bold select-none">Cómo se analizó</summary>
                    <div className="mt-3">
                      {live.result.trace && live.result.trace.length > 0 ? (
                        <ProcessTrace
                          trace={live.result.trace}
                          latencyMs={live.result.latency_ms}
                          animKey={`revision-${live.at}`}
                          active
                        />
                      ) : (
                        <p className="text-grafito">Esta revisión no trae el detalle de sus pasos.</p>
                      )}
                    </div>
                  </details>
                </section>
              )}
              <VersionDetail
                version={node.version}
                event={event && event.event_id === eventId ? event : null}
                loading={eventLoading || (eventId != null && event?.event_id !== eventId && !eventError)}
                error={eventError}
                onActionChange={onActionChange}
              />
            </>
          )}
        </div>
      </div>

      <aside className="hoja px-[22px] pt-5 pb-2" aria-labelledby="actividad-reciente">
        <h2 id="actividad-reciente" className="mb-3 font-ley text-[21px] leading-tight font-[650]">
          Actividad reciente
        </h2>
        {!activity && !error && <Loading text="Cargando actividad…" />}
        {activity && activity.length === 0 && <p className="pb-3 text-sm text-grafito">Aún no hay actividad.</p>}
        {activity && activity.length > 0 && <ActivityList items={activity} now={now} />}
        <Link to="/actividad" className="enlace my-3 inline-block font-bold">
          Ver toda la actividad
        </Link>
      </aside>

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
