import { useMemo, useState } from "react";
import { absoluteApiUrl, api, ApiError, type ActionPayload, type ProposedAction } from "../api/client";
import { useNav } from "../nav";
import { processedAt } from "../lib/dates";
import { mailReceipt, noticeRecipient } from "../lib/notice";
import { ErrorBox } from "./ui";

const TYPE_LABEL: Record<ProposedAction["type"], string> = {
  DRAFT_EMAIL: "Correo propuesto",
  CREATE_DEADLINE_EVENT: "Recordatorio de plazo propuesto",
  UPDATE_CHECKLIST: "Ítem de checklist propuesto",
};
const APPROVE_LABEL: Record<ProposedAction["type"], string> = {
  DRAFT_EMAIL: "Aprobar y enviar",
  CREATE_DEADLINE_EVENT: "Aprobar y agendar",
  UPDATE_CHECKLIST: "Aprobar y agregar",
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
  const { profile, readOnly } = useNav();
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
  const superseded = action.status === "SUPERSEDED";
  const awaitingApproval = action.status === "PENDING_APPROVAL";
  const pending = awaitingApproval && !readOnly;
  const artifactUrl = action.ics_path ? absoluteApiUrl(action.ics_path) : action.external_url;
  const title = action.payload.subject || action.payload.title || action.payload.item_label || TYPE_LABEL[action.type];
  const fieldCls =
    "mt-1 block w-full rounded-[2px] border border-linea bg-papel px-2.5 py-1.5 text-[15px] disabled:bg-[#f6f6f4] disabled:text-grafito";
  return (
    <article className={`rounded-[2px] border-[1.5px] px-[18px] py-4 ${awaitingApproval ? "border-tinta" : "border-linea"}`}>
      <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0">
          <p className="text-[13px] text-grafito">
            {TYPE_LABEL[action.type]} para {action.target_role}
          </p>
          <h4 className="font-bold">{title}</h4>
        </div>
        {dispatched && (
          <span className="text-sm font-bold text-[#1f6f3a]">
            {action.type === "DRAFT_EMAIL" ? mailReceipt(action.external_id) : "Ejecutada"}
          </span>
        )}
        {dismissed && <span className="text-sm font-bold text-grafito">Descartada</span>}
        {awaitingApproval && readOnly && <span className="text-sm font-bold text-grafito">Por aprobar</span>}
        {superseded && <span className="text-sm font-bold text-grafito">Reemplazada por una versión posterior</span>}
      </header>

      {action.type !== "UPDATE_CHECKLIST" && (
        <p className="mt-2 text-[13px] text-grafito">
          Destinatario: <span className="text-tinta">{noticeRecipient(recipient, profile) || (readOnly ? "no visible en la demo pública" : "sin destinatario")}</span>
        </p>
      )}

      {!superseded && (
        <details className="group mt-3" open={pending && action.type !== "DRAFT_EMAIL" ? true : undefined}>
          <summary className="cursor-pointer text-sm font-bold select-none">
            {pending ? "Revisar y editar antes de aprobar" : "Ver contenido"}
          </summary>
          <div className="mt-2 space-y-3">
            {fields.map((f) => (
              <label key={f} className="block">
                <span className="text-[13px] font-bold">{FIELD_LABEL[f]}</span>
                {f === "body" ? (
                  <textarea
                    className={fieldCls}
                    rows={action.type === "DRAFT_EMAIL" ? 8 : 3}
                    maxLength={MAX_LEN[f]}
                    value={draft[f] ?? ""}
                    disabled={!pending}
                    onChange={(e) => setDraft({ ...draft, [f]: e.target.value })}
                  />
                ) : (
                  <input
                    type={f === "due_date" ? "date" : "text"}
                    className={fieldCls}
                    maxLength={MAX_LEN[f]}
                    value={f === "due_date" ? (draft[f] ?? "").slice(0, 10) : (draft[f] ?? "")}
                    disabled={!pending}
                    onChange={(e) => setDraft({ ...draft, [f]: e.target.value })}
                  />
                )}
              </label>
            ))}
          </div>
        </details>
      )}

      {pending && action.due_date_past && dateBlocked && (
        <p className="mt-3 border-l-4 border-alerta bg-alerta-fondo px-3 py-2 text-[13px] text-alerta">
          La fecha del documento ya pasó: edítala antes de aprobar.
        </p>
      )}
      {error && (
        <div className="mt-3">
          <ErrorBox message={error} />
        </div>
      )}
      {dispatched && (
        <div className="mt-3 space-y-1 text-[13px]">
          <p>{action.type === "DRAFT_EMAIL" ? "Acción aprobada y procesada" : "Ejecutada"} el {processedAt(action.dispatched_at)}</p>
          {action.external_id && <p className="break-all text-grafito">ID externo: {action.external_id}</p>}
          {artifactUrl && (
            <a href={artifactUrl} target="_blank" rel="noreferrer" className="enlace font-bold">
              {action.type === "CREATE_DEADLINE_EVENT" ? "Descargar el evento (.ics)" : "Ver copia del correo (.eml)"}
            </a>
          )}
        </div>
      )}
      {pending && (
        <div className="mt-4 flex flex-wrap gap-2">
          <button
            type="button"
            className="boton-primario"
            disabled={busy !== null || dateBlocked}
            onClick={() => run("dispatch")}
          >
            {busy === "dispatch" ? "Ejecutando…" : APPROVE_LABEL[action.type]}
          </button>
          <button type="button" className="boton-secundario" disabled={busy !== null} onClick={() => run("dismiss")}>
            {busy === "dismiss" ? "Descartando…" : "Descartar"}
          </button>
        </div>
      )}
    </article>
  );
}
