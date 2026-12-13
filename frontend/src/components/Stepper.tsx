import { Link } from "react-router-dom";
import type { CycleResult, StageInfo } from "../api/client";
import { Mono } from "./ui";

const LABELS: Record<StageInfo["stage"], string> = {
  hash: "1. SHA-256",
  diff: "2. Diff estructural",
  semantic: "3. Bedrock semántico",
  guardrail: "4. Guardrail de citas",
};

const COSMETIC = "Cosmético descartado — 0 alertas";
const PENDING = "Análisis pendiente, se reintentará en el próximo ciclo";

function styleFor(status: StageInfo["status"]): { box: string; icon: string } {
  switch (status) {
    case "passed":
      return { box: "border-emerald-300 bg-emerald-50 text-emerald-800", icon: "✓" };
    case "stopped":
      return { box: "border-slate-300 bg-slate-100 text-slate-600", icon: "■" };
    case "failed":
      return { box: "border-red-300 bg-red-50 text-red-700", icon: "✕" };
    case "warning":
      return { box: "border-amber-300 bg-amber-50 text-amber-800", icon: "!" };
    default:
      return { box: "border-dashed border-slate-200 bg-white text-slate-400", icon: "·" };
  }
}

function stageNote(stage: StageInfo, result: CycleResult): string | null {
  if (stage.stage === "semantic") {
    if (stage.status === "failed") return PENDING;
    if (stage.status === "stopped") return COSMETIC;
    if (stage.status === "passed") {
      const pct = result.token_reduction_pct != null ? `${result.token_reduction_pct}% menos tokens` : null;
      const cache = result.analysis_cached ? "(análisis en caché)" : null;
      return [pct, cache].filter(Boolean).join(" ");
    }
  }
  if (stage.stage === "diff" && stage.status === "stopped") return COSMETIC;
  return stage.detail;
}

export function Stepper({ result }: { result: CycleResult }) {
  return (
    <div className="space-y-3" aria-live="polite">
      <ol className="flex flex-wrap items-stretch gap-2">
        {result.stages.map((stage, i) => {
          const s = styleFor(stage.status);
          const note = stageNote(stage, result);
          return (
            <li key={stage.stage} className="flex items-center gap-2">
              <div className={`min-w-44 rounded-md border px-3 py-2 text-sm ${s.box}`}>
                <div className="font-medium">
                  <span aria-hidden className="mr-1">
                    {s.icon}
                  </span>
                  {LABELS[stage.stage]}
                </div>
                {note && <div className="mt-0.5 text-xs">{note}</div>}
              </div>
              {i < result.stages.length - 1 && (
                <span aria-hidden className="text-slate-300">
                  →
                </span>
              )}
            </li>
          );
        })}
      </ol>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-600">
        <span>
          Resultado: <Mono className="text-slate-900">{result.outcome}</Mono>
        </span>
        {result.stage_stopped && (
          <span>
            Etapa: <Mono>{result.stage_stopped}</Mono>
          </span>
        )}
        <span>
          Latencia: <Mono>{result.latency_ms} ms</Mono>
        </span>
        {result.message && <span className="text-red-700">{result.message}</span>}
        {result.outcome === "CRITICAL" && result.event_id && (
          <Link
            to={`/eventos/${result.source_id}/${result.event_id}`}
            className="font-medium text-red-700 underline underline-offset-2"
          >
            Ver Legal PR Diff →
          </Link>
        )}
      </div>
    </div>
  );
}
