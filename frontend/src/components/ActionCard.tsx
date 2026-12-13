import { useMemo, useState } from "react";
import { absoluteApiUrl, api, ApiError, type ActionPayload, type ProposedAction } from "../api/client";
import { useNav } from "../nav";
import { ErrorBox, Mono, formatDate } from "./ui";

const TYPE_LABEL: Record<ProposedAction["type"], string> = {
  DRAFT_EMAIL: "Borrador de correo",
  CREATE_DEADLINE_EVENT: "Evento en calendario",
  UPDATE_CHECKLIST: "Ítem de checklist",
};

const FIELDS: Record<ProposedAction["type"], (keyof ActionPayload)[]> = {
  DRAFT_EMAIL: ["subject", "body"],
  CREATE_DEADLINE_EVENT: ["title", "due_date", "body"],
  UPDATE_CHECKLIST: ["item_label"],
};

const FIELD_LABEL: Record<keyof ActionPayload, string> = {
  subject: "Asunto",
  body: "Cuerpo",
  title: "Título",
  due_date: "Fecha límite",
  item_label: "Ítem",
};

const MAX_LEN: Partial<Record<keyof ActionPayload, number>> = {
  subject: 200,
  body: 5000,
  title: 200,
  item_label: 300,
};

const todayIso = () => {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};

interface Props {
  action: ProposedAction;
  sourceId: string;
  eventId: string;
  recipient: string;
  onChange: (a: ProposedAction) => void;
}

export function ActionCard({ action, sourceId, eventId, recipient, onChange }: Props) {
  const { profile } = useNav();
  const fields = FIELDS[action.type];
  const [draft, setDraft] = useState<ActionPayload>(() =>
    Object.fromEntries(fields.map((f) => [f, action.payload[f] ?? ""])),
  );
  const [busy, setBusy] = useState<"dispatch" | "dismiss" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const dateBlocked = useMemo(() => {
    if (action.type !== "CREATE_DEADLINE_EVENT") return false;
    const due = (draft.due_date ?? "").slice(0, 10);
    if (!due) return true;
    return due < todayIso();
  }, [action.type, draft.due_date]);

  const run = async (kind: "dispatch" | "dismiss") => {
    setBusy(kind);
    setError(null);
    try {
      const updated =
        kind === "dispatch"
          ? await api.dispatch(sourceId, eventId, action.action_id, draft)
          : await api.dismiss(sourceId, eventId, action.action_id);
      onChange(updated);
    } catch (e) {
      const err = e as ApiError;
      const prefix: Record<number, string> = {
        409: "La acción ya fue procesada",
        422: "Revisa los datos",
        429: "Límite alcanzado",
        502: "El servicio externo falló",
      };
      setError(prefix[err.status] ? `${prefix[err.status]}: ${err.message}` : err.message);
    } finally {
      setBusy(null);
    }
  };

  const dispatched = action.status === "DISPATCHED";
  const dismissed = action.status === "DISMISSED";
  const pending = action.status === "PENDING_APPROVAL";
  const border = dispatched ? "border-emerald-300 bg-emerald-50/40" : dismissed ? "border-slate-200 bg-slate-50" : "border-slate-200 bg-white";
  const artifactUrl = action.ics_path ? absoluteApiUrl(action.ics_path) : action.external_url;

  return (
    <article className={`flex flex-col rounded-lg border ${border}`}>
      <header className="flex items-start justify-between gap-2 border-b border-slate-200 px-4 py-3">
        <div>
          <h4 className="text-sm font-semibold text-slate-900">{TYPE_LABEL[action.type]}</h4>
          <p className="text-xs text-slate-600">{action.target_role}</p>
        </div>
        {dispatched && <span className="rounded bg-emerald-600 px-2 py-0.5 text-xs font-semibold text-white">Ejecutado ✓</span>}
        {dismissed && <span className="rounded bg-slate-200 px-2 py-0.5 text-xs font-medium text-slate-700">Descartada</span>}
      </header>

      <div className="flex-1 space-y-3 px-4 py-3 text-sm">
        {profile === "demo" && action.type !== "UPDATE_CHECKLIST" && (
          <div className="rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
            Demo pública: el correo se envía a la casilla del equipo de demo. Abre el .eml o el .ics para ver
            exactamente lo que se envió.
          </div>
        )}
        {action.type !== "UPDATE_CHECKLIST" && (
          <div>
            <div className="text-xs font-medium text-slate-500">Destinatario (fijo)</div>
            <Mono className="text-slate-800">{recipient || "sin owner_email"}</Mono>
          </div>
        )}
        {fields.map((f) => (
          <label key={f} className="block">
            <span className="text-xs font-medium text-slate-500">{FIELD_LABEL[f]}</span>
            {f === "body" ? (
              <textarea
                className="mt-1 block w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm disabled:bg-slate-50"
                rows={f === "body" && action.type === "DRAFT_EMAIL" ? 7 : 3}
                maxLength={MAX_LEN[f]}
                value={draft[f] ?? ""}
                disabled={!pending}
                onChange={(e) => setDraft({ ...draft, [f]: e.target.value })}
              />
            ) : (
              <input
                type={f === "due_date" ? "date" : "text"}
                className="mt-1 block w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm disabled:bg-slate-50"
                maxLength={MAX_LEN[f]}
                value={f === "due_date" ? (draft[f] ?? "").slice(0, 10) : (draft[f] ?? "")}
                disabled={!pending}
                onChange={(e) => setDraft({ ...draft, [f]: e.target.value })}
              />
            )}
          </label>
        ))}
        {pending && action.due_date_past && dateBlocked && (
          <div className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
            La fecha del documento ya pasó: edítala antes de aprobar
          </div>
        )}
        {error && <ErrorBox message={error} />}
        {dispatched && (
          <div className="space-y-1 text-xs text-emerald-900">
            <div>
              Ejecutado el <Mono>{formatDate(action.dispatched_at)}</Mono>
            </div>
            {action.external_id && (
              <div className="break-all">
                ID externo: <Mono>{action.external_id}</Mono>
              </div>
            )}
            {artifactUrl && (
              <a href={artifactUrl} target="_blank" rel="noreferrer" className="font-medium underline underline-offset-2">
                {action.type === "CREATE_DEADLINE_EVENT" ? "Descargar evento .ics ↗" : "Ver correo .eml ↗"}
              </a>
            )}
          </div>
        )}
      </div>

      {pending && (
        <footer className="flex gap-2 border-t border-slate-200 px-4 py-3">
          <button
            type="button"
            className="rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-50"
            disabled={busy !== null || dateBlocked}
            onClick={() => run("dispatch")}
          >
            {busy === "dispatch" ? "Ejecutando…" : "Aprobar y ejecutar"}
          </button>
          <button
            type="button"
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            disabled={busy !== null}
            onClick={() => run("dismiss")}
          >
            {busy === "dismiss" ? "Descartando…" : "Descartar"}
          </button>
        </footer>
      )}
    </article>
  );
}
