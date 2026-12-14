import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { santiagoDay, shortDayLines, timeHM } from "../lib/dates";
import { KIND_LABEL, moveIndex, visibleWindow, type NodeKind, type TimelineNode } from "../lib/timeline";

const NODE_W = 76; // ancho mínimo de cada punto en px

function Shape({ kind, selected }: { kind: NodeKind | "next"; selected?: boolean }) {
  const scale = selected ? "scale-[1.3]" : "";
  const base = `grid h-[26px] w-[26px] place-items-center bg-papel transition-transform ${scale}`;
  switch (kind) {
    case "initial":
      return <span aria-hidden className={`${base} rounded-full border-2 border-tinta`} />;
    case "noise":
      return (
        <span aria-hidden className={base}>
          <span className="h-2.5 w-2.5 rounded-full bg-grafito" />
        </span>
      );
    case "critical":
      return (
        <span
          aria-hidden
          className={`${base} bg-tinta text-[15px] font-extrabold text-resaltador [clip-path:polygon(50%_0,100%_50%,50%_100%,0_50%)]`}
        >
          !
        </span>
      );
    case "pending":
      return (
        <span aria-hidden className={`${base} border-2 border-alerta text-[13px] font-extrabold text-alerta`}>
          ?
        </span>
      );
    default:
      return <span aria-hidden className={`${base} rounded-full border-2 border-dashed border-grafito`} />;
  }
}

function MiniShape({ kind }: { kind: NodeKind | "next" }) {
  switch (kind) {
    case "initial":
      return <i aria-hidden className="inline-block h-3 w-3 rounded-full border-2 border-tinta" />;
    case "noise":
      return <i aria-hidden className="inline-block h-2 w-2 rounded-full bg-grafito" />;
    case "critical":
      return <i aria-hidden className="inline-block h-3 w-3 bg-tinta [clip-path:polygon(50%_0,100%_50%,50%_100%,0_50%)]" />;
    case "pending":
      return <i aria-hidden className="inline-block h-3 w-3 border-2 border-alerta" />;
    default:
      return <i aria-hidden className="inline-block h-3 w-3 rounded-full border-2 border-dashed border-grafito" />;
  }
}

/** Segmentos de la línea a cada lado del punto; punteados en tramos de más de 12 meses. */
function Segments({ incoming, outgoing }: { incoming: "solid" | "dashed" | null; outgoing: "solid" | "dashed" | null }) {
  const cls = (s: "solid" | "dashed") => (s === "solid" ? "border-tinta border-solid" : "border-grafito border-dashed");
  return (
    <>
      {incoming && <span aria-hidden className={`absolute top-[13px] right-1/2 left-0 border-t-2 ${cls(incoming)}`} />}
      {outgoing && <span aria-hidden className={`absolute top-[13px] right-0 left-1/2 border-t-2 ${cls(outgoing)}`} />}
    </>
  );
}

function nextLines(iso: string | null): [string, string] {
  if (!iso) return ["cada", "6 horas"];
  const today = santiagoDay(new Date().toISOString());
  const day = santiagoDay(iso);
  return [day === today ? "hoy" : shortDayLines(day)[0], timeHM(iso)];
}

interface Props {
  title: string;
  nodes: TimelineNode[];
  selected: number;
  onSelect: (index: number) => void;
  showNext: boolean;
  nextCheckAt: string | null;
  /** Acción del encabezado, por ejemplo "Revisar ahora". */
  extra?: ReactNode;
}

export function VersionTimeline({ title, nodes, selected, onSelect, showNext, nextCheckAt, extra }: Props) {
  const scroller = useRef<HTMLDivElement>(null);
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  const [focusIndex, setFocusIndex] = useState(selected);
  const [hover, setHover] = useState<number | null>(null);
  const [width, setWidth] = useState(0);
  const total = nodes.length + (showNext ? 1 : 0);
  const win = visibleWindow(total, selected, width / NODE_W || total);

  useEffect(() => setFocusIndex(selected), [selected]);

  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setWidth(el.clientWidth));
    ro.observe(el);
    setWidth(el.clientWidth);
    return () => ro.disconnect();
  }, []);

  // Centra la versión seleccionada cuando no caben todas (Req. 34.2).
  useEffect(() => {
    const el = scroller.current;
    const btn = buttons.current[selected];
    if (!el || !btn || win.fits) return;
    const li = btn.parentElement as HTMLElement;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    el.scrollTo({ left: li.offsetLeft - (el.clientWidth - li.offsetWidth) / 2, behavior: reduced ? "auto" : "smooth" });
  }, [selected, win.fits, width]);

  const onKeyDown = (e: React.KeyboardEvent) => {
    const next = moveIndex(focusIndex, e.key, nodes.length);
    if (next == null) return;
    e.preventDefault();
    setFocusIndex(next);
    buttons.current[next]?.focus();
  };

  const kinds = new Set(nodes.map((n) => n.kind));
  const legend: (NodeKind | "next")[] = ["initial", "noise", "critical"];
  if (kinds.has("pending")) legend.push("pending");
  if (showNext) legend.push("next");
  const described = hover ?? focusIndex;
  const caption = nodes[described] ?? nodes[selected];

  return (
    <section className="hoja px-5 pt-5 sm:px-6" aria-labelledby="historia-titulo">
      <header className="flex flex-col items-start justify-between gap-3 sm:flex-row sm:gap-4">
        <h2 id="historia-titulo" className="font-ley text-[21px] leading-tight font-[650]">
          {title}
        </h2>
        <div className="flex shrink-0 flex-wrap items-center gap-1.5 sm:justify-end">
          {extra}
          <button
            type="button"
            className="boton-chico h-[34px] w-[34px] p-0 text-base font-bold"
            aria-label="Versión anterior"
            disabled={selected <= 0}
            onClick={() => onSelect(selected - 1)}
          >
            ‹
          </button>
          <button
            type="button"
            className="boton-chico h-[34px] w-[34px] p-0 text-base font-bold"
            aria-label="Versión siguiente"
            disabled={selected >= nodes.length - 1}
            onClick={() => onSelect(selected + 1)}
          >
            ›
          </button>
        </div>
      </header>

      <div ref={scroller} className="-mx-2 mt-5 overflow-x-auto px-2 pb-1 [scrollbar-width:thin]">
        <ol
          className="grid pt-1.5 pb-4"
          style={{ gridTemplateColumns: `repeat(${total}, minmax(${NODE_W}px, 1fr))` }}
          onKeyDown={onKeyDown}
          aria-label="Versiones del documento"
        >
          {nodes.map((node, i) => {
            const isSel = i === selected;
            const incoming = i === 0 ? null : node.longGapBefore ? "dashed" : "solid";
            const after = nodes[i + 1];
            const outgoing = after ? (after.longGapBefore ? "dashed" : "solid") : showNext ? "dashed" : null;
            return (
              <li key={node.label} className="relative flex justify-center">
                <Segments incoming={incoming} outgoing={outgoing} />
                <button
                  ref={(el) => {
                    buttons.current[i] = el;
                  }}
                  type="button"
                  tabIndex={i === focusIndex ? 0 : -1}
                  aria-current={isSel ? "true" : undefined}
                  aria-label={node.ariaLabel}
                  aria-describedby="historia-descripcion"
                  onClick={() => onSelect(i)}
                  onMouseEnter={() => setHover(i)}
                  onMouseLeave={() => setHover(null)}
                  onFocus={() => setFocusIndex(i)}
                  className="relative z-[1] flex flex-col items-center gap-2 rounded-[2px] px-1 pb-1.5"
                >
                  <Shape kind={node.kind} selected={isSel} />
                  <span className={`text-sm font-bold ${isSel ? "rounded-[2px] bg-resaltador px-1.5" : ""}`}>{node.label}</span>
                  <span className={`text-center text-[13px] leading-tight ${node.hasDocDate ? "text-grafito" : "text-grafito italic"}`}>
                    {node.dateLines[0]}
                    <br />
                    {node.dateLines[1]}
                  </span>
                  {isSel && (
                    <span
                      aria-hidden
                      className="absolute -bottom-4 h-0 w-0 border-[10px] border-transparent border-b-linea"
                    />
                  )}
                </button>
              </li>
            );
          })}
          {showNext && (
            <li className="relative flex justify-center">
              <Segments incoming="dashed" outgoing={null} />
              <span className="relative z-[1] flex flex-col items-center gap-2 px-1 pb-1.5" aria-label="Próxima revisión programada">
                <Shape kind="next" />
                <span className="text-sm font-bold">Próxima</span>
                <span className="text-center text-[13px] leading-tight text-grafito">
                  {nextLines(nextCheckAt)[0]}
                  <br />
                  {nextLines(nextCheckAt)[1]}
                </span>
              </span>
            </li>
          )}
        </ol>
      </div>

      <p id="historia-descripcion" className="min-h-[2.75rem] border-t border-linea py-2.5 text-sm" aria-live="polite">
        {caption && (
          <>
            <b>{caption.label}</b>
            <span className="text-grafito">, {KIND_LABEL[caption.kind].toLowerCase()}: </span>
            {caption.tooltip}
          </>
        )}
      </p>
      <div className="flex flex-wrap gap-x-[18px] gap-y-1 border-t border-linea pt-2.5 pb-3.5 text-[13px] text-grafito">
        {legend.map((k) => (
          <span key={k} className="inline-flex items-center gap-1.5">
            <MiniShape kind={k} />
            {k === "next" ? "Próxima revisión" : KIND_LABEL[k]}
          </span>
        ))}
      </div>
    </section>
  );
}
