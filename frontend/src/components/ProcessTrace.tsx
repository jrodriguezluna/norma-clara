import { useLayoutEffect, useRef, useState } from "react";
import type { TraceStep } from "../api/client";
import {
  DEMO_NOTE,
  REVEAL_PAUSE_MS,
  STEP_LABEL,
  formatMs,
  revealSchedule,
  serviceParts,
  stagesFromEvent,
  traceDetail,
} from "../lib/trace";

const ICON: Record<string, { mark: string; cls: string; text: string }> = {
  passed: { mark: "✓", cls: "text-[#1f6f3a]", text: "hecho" },
  stopped: { mark: "■", cls: "text-tinta", text: "se detuvo aquí" },
  warning: { mark: "!", cls: "text-alerta", text: "con advertencia" },
  failed: { mark: "✕", cls: "text-falla", text: "falló" },
  skipped: { mark: "·", cls: "text-grafito", text: "omitido" },
};

function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

interface Props {
  trace: TraceStep[];
  latencyMs: number;
  analysisCached: boolean;
  /** Solo el resultado de una revisión recién completada se reproduce. */
  animate?: boolean;
}

/** Recorrido del Proceso (Req. 40.5 a 40.8). */
export function ProcessTrace({ trace, latencyMs, analysisCached, animate = false }: Props) {
  const n = trace.length;
  const [revealed, setRevealed] = useState(n);
  const [animating, setAnimating] = useState(false);
  const [played, setPlayed] = useState(false);
  const timers = useRef<number[]>([]);

  const clear = () => {
    timers.current.forEach((t) => window.clearTimeout(t));
    timers.current = [];
  };

  // useLayoutEffect evita que los pasos aparezcan todos un instante antes de empezar.
  useLayoutEffect(() => {
    if (!animate || n === 0 || prefersReducedMotion()) {
      setRevealed(n);
      setAnimating(false);
      setPlayed(false);
      return;
    }
    const schedule = revealSchedule(n, false);
    setRevealed(1);
    setAnimating(true);
    setPlayed(true);
    schedule.slice(1).forEach((at, i) => {
      timers.current.push(window.setTimeout(() => setRevealed(i + 2), at));
    });
    timers.current.push(
      window.setTimeout(() => setAnimating(false), schedule[n - 1] + REVEAL_PAUSE_MS),
    );
    return clear;
  }, [animate, n]);

  const showAll = () => {
    clear();
    setRevealed(n);
    setAnimating(false);
  };

  const done = revealed >= n;
  return (
    <div>
      {played && (
        <div className="mb-3 flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
          <p className="max-w-[60ch] text-[13px] text-grafito">{DEMO_NOTE}</p>
          {animating && (
            <button type="button" className="boton-chico shrink-0" onClick={showAll}>
              Ver todo
            </button>
          )}
        </div>
      )}
      <ol className="divide-y divide-linea-suave border-y border-linea">
        {trace.map((step, i) => {
          const icon = ICON[step.status] ?? ICON.skipped;
          const visible = i < revealed;
          const skipped = step.status === "skipped";
          const detail = traceDetail(step, analysisCached);
          const components = skipped ? [] : serviceParts(step.service);
          return (
            <li
              key={step.step}
              className={`grid grid-cols-[1.5rem_minmax(0,1fr)_auto] gap-x-3 motion-safe:transition-opacity duration-300 ${
                skipped ? "py-1.5" : "py-2.5"
              } ${
                visible ? "opacity-100" : "opacity-0"
              }`}
            >
              <span aria-hidden className={`pt-0.5 text-center font-extrabold ${icon.cls}`}>
                {icon.mark}
              </span>
              <div className="min-w-0">
                <div className={skipped ? "text-grafito" : "font-bold"}>
                  {STEP_LABEL[step.step] ?? step.step}
                  <span className={`text-[13px] font-normal ${icon.cls}`}>: {icon.text}</span>
                </div>
                {detail && <div className="text-[13px] text-grafito">{detail}</div>}
                {components.length > 0 && (
                  <ul className="mt-1 flex flex-wrap gap-1.5" aria-label="Componentes asociados">
                    {components.map((s) => (
                      <li key={s} className="rounded-[2px] border border-linea px-1.5 text-[12px] leading-5">
                        {s}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <span className={`pt-0.5 text-right text-sm whitespace-nowrap ${step.ms == null ? "text-grafito" : "font-bold"}`}>
                {skipped ? "" : formatMs(step.ms)}
              </span>
            </li>
          );
        })}
      </ol>
      <p className={`mt-2 text-[13px] text-grafito motion-safe:transition-opacity ${done ? "opacity-100" : "opacity-0"}`}>
        Duración registrada: <b className="text-tinta">{formatMs(latencyMs)}</b>. Las etiquetas identifican componentes, no confirman llamadas externas.
      </p>
    </div>
  );
}

const FALLBACK_ICON: Record<string, string> = { passed: "✓", stopped: "■", warning: "!", skipped: "·" };

/** Etapas sin tiempos para Eventos anteriores al Recorrido (Req. 40.11). */
export function StageFallback({ stageStopped, allVerified }: { stageStopped: string; allVerified: boolean }) {
  return (
    <ol className="divide-y divide-linea-suave border-y border-linea">
      {stagesFromEvent(stageStopped, allVerified).map((s) => (
        <li key={s.key} className="flex gap-3 py-2">
          <span aria-hidden className={`w-6 text-center font-extrabold ${ICON[s.status].cls}`}>
            {FALLBACK_ICON[s.status]}
          </span>
          <span className={s.status === "skipped" ? "text-grafito" : "font-bold"}>
            {s.label}
            <span className={`text-[13px] font-normal ${ICON[s.status].cls}`}>: {ICON[s.status].text}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}
