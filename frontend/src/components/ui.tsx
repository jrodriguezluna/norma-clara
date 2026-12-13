import type { ReactNode } from "react";
import type { SourceStatus } from "../api/client";

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-lg border border-slate-200 bg-white ${className}`}>{children}</div>;
}

const STATUS: Record<SourceStatus, { label: string; cls: string }> = {
  CRITICAL_CHANGE: { label: "CRÍTICO", cls: "bg-red-50 text-red-700 ring-red-600/20" },
  NOISE_FILTERED: { label: "Ruido filtrado", cls: "bg-slate-100 text-slate-600 ring-slate-500/20" },
  OK: { label: "Sin cambios", cls: "bg-emerald-50 text-emerald-700 ring-emerald-600/20" },
};

export function StatusBadge({ status }: { status: SourceStatus }) {
  const s = STATUS[status];
  return (
    <span className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${s.cls}`}>
      {s.label}
    </span>
  );
}

const SEVERITY: Record<string, string> = {
  CRITICAL: "bg-red-600 text-white",
  HIGH: "bg-red-600 text-white",
  MEDIUM: "bg-amber-500 text-white",
  LOW: "bg-slate-500 text-white",
  NONE: "bg-slate-300 text-slate-800",
};

const SEVERITY_LABEL: Record<string, string> = {
  CRITICAL: "CRÍTICO",
  HIGH: "ALTO",
  MEDIUM: "MEDIO",
  LOW: "BAJO",
  NONE: "SIN IMPACTO",
};

export function SeverityBadge({ severity }: { severity: string }) {
  return (
    <span className={`rounded px-2 py-0.5 text-xs font-semibold tracking-wide ${SEVERITY[severity] ?? SEVERITY.NONE}`}>
      {SEVERITY_LABEL[severity] ?? severity}
    </span>
  );
}

export function Mono({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <span className={`font-mono text-[0.8125rem] ${className}`}>{children}</span>;
}

export function ErrorBox({ message }: { message: string }) {
  return (
    <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
      {message}
    </div>
  );
}

export function timeAgo(iso: string | null): string {
  if (!iso) return "Nunca";
  const diff = Math.max(0, Date.now() - new Date(iso).getTime());
  const min = Math.floor(diff / 60000);
  if (min < 1) return "Hace segundos";
  if (min < 60) return `Hace ${min} min`;
  const h = Math.floor(min / 60);
  if (h < 24) return `Hace ${h} h`;
  return `Hace ${Math.floor(h / 24)} d`;
}

export function formatDate(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("es-CL", { dateStyle: "short", timeStyle: "short" });
}
