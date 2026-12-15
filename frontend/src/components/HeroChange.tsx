import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { exampleHref, HERO } from "../lib/homeExamples";
import { NoiseFilterSketch } from "./NoiseFilterSketch";
// Hoja de la portada, en cuatro pasos:
// 1. comparación de las páginas (p5), con la hoja a tamaño completo;
// 2. la hoja se ajusta al texto del artículo, que aparece sin cambios;
// 3. "podrá" se tacha y aparece "deberá" resaltado;
// 4. la hoja vuelve a crecer y aparece la explicación.
// Un contenedor reserva el alto completo: lo que está fuera de la hoja no se mueve.
// Texto real: Ordenanza de Aduanas, art. 178, v7 (17-09-2025) -> v8 (01-11-2026), pág. 58.
// "waiting": la hoja aún no está en pantalla (en móvil queda bajo el título).
type Stage = "waiting" | "pages" | "leaving" | "text" | "strike" | "insert" | "done";
// Cuánto dura cada paso antes de pasar al siguiente (ms). "pages" termina cuando lo dice p5.
const NEXT: Partial<Record<Stage, [Stage, number]>> = {
  leaving: ["text", 400],
  text: ["strike", 900],
  strike: ["insert", 500],
  insert: ["done", 1000],
};
const BEFORE = "En caso de mercancía afecta a tributación especial o adicional, el Ministerio Público";
const REMOVED = "podrá";
const ADDED = "deberá";
const AFTER = "solicitar, por el período que dure la investigación, la incautación de los vehículos que hubiesen sido utilizados para perpetrar el ilícito.";
const sign = "mr-0.5 font-app text-[0.75em] font-extrabold";
const prefersReduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
export function HeroChange() {
  const [stage, setStage] = useState<Stage>(() => (prefersReduced() ? "done" : "waiting"));
  const [run, setRun] = useState(0);
  const [fullHeight, setFullHeight] = useState<number | null>(null);
  const figure = useRef<HTMLElement>(null);
  const fold = useRef<HTMLDivElement>(null);
  const detail = useRef<HTMLDivElement>(null);
  // Alto de la hoja completa = alto actual - lo plegado + el alto natural de la explicación.
  useLayoutEffect(() => {
    const f = figure.current;
    const fo = fold.current;
    const d = detail.current;
    if (!f || !fo || !d) return;
    const measure = () => setFullHeight(f.offsetHeight - fo.offsetHeight + d.offsetHeight);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(f);
    observer.observe(d);
    return () => observer.disconnect();
  }, []);
  // La animación parte cuando la hoja se ve, no al cargar la página.
  useEffect(() => {
    const el = figure.current;
    if (stage !== "waiting" || !el) return;
    const observer = new IntersectionObserver((entries) => entries.some((e) => e.isIntersecting) && setStage("pages"), {
      threshold: 0.4,
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [stage]);
  useEffect(() => {
    const step = NEXT[stage];
    if (!step) return;
    const id = window.setTimeout(() => setStage(step[0]), step[1]);
    return () => window.clearTimeout(id);
  }, [stage]);
  const replay = () => {
    setStage("pages");
    setRun((r) => r + 1);
  };
  const onPages = stage === "waiting" || stage === "pages" || stage === "leaving";
  const struck = stage === "strike" || stage === "insert" || stage === "done";
  const inserted = stage === "insert" || stage === "done";
  const open = onPages || stage === "done";
  return (
    <div style={{ minHeight: fullHeight != null ? fullHeight + 10 : undefined }}>
      <figure ref={figure} className="hoja pila mr-[10px] mb-[10px] px-6 pt-5 pb-6 sm:px-8">
        <figcaption className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-linea-suave pb-3 text-sm text-grafito">
          <span>
            <strong className="text-tinta">Ordenanza de Aduanas</strong>, artículo 178, página 58
          </span>
          <span className="etiqueta-importado">importado del historial</span>
        </figcaption>
        <div className="relative">
          <div
            className={`relative mt-5 font-ley text-[21px] leading-[1.65] transition-opacity duration-500 sm:text-[23px] ${onPages ? "opacity-0" : "opacity-100"}`}
          >
            {/* Cita final: fija el alto del texto y es lo que leen los lectores de pantalla. */}
            <blockquote className="opacity-0">
              {BEFORE}{" "}
              <span>
                <span aria-hidden className={sign}>
                  −
                </span>
                <del className="tachado">
                  <span className="sr-only">eliminado: </span>
                  {REMOVED}
                </del>
              </span>{" "}
              <ins className="marca">
                <span aria-hidden className={sign}>
                  +
                </span>
                <span className="sr-only">agregado: </span>
                {ADDED}
              </ins>{" "}
              {AFTER}
            </blockquote>
            {/* Capa animada: al terminar queda igual a la cita. */}
            <p aria-hidden className="absolute inset-0">
              {BEFORE}{" "}
              <span>
                {struck && <span className={`${sign} text-grafito`}>−</span>}
                <span className={struck ? "tachar text-grafito" : ""}>{REMOVED}</span>
              </span>{" "}
              {inserted && (
                <>
                  <ins className="marca marca-animada">
                    <span className={sign}>+</span>
                    {ADDED}
                  </ins>{" "}
                </>
              )}
              {AFTER}
            </p>
          </div>
          {/* Explicación: se pliega mientras se muestra el cambio y vuelve a abrirse al final. */}
          <div
            ref={fold}
            className={`grid transition-[grid-template-rows] duration-500 ease-out ${open ? "grid-rows-[1fr]" : "grid-rows-[0fr]"}`}
          >
            <div className="min-h-0 overflow-hidden">
              <div
                ref={detail}
                className={`flow-root transition-opacity duration-500 ${stage === "done" ? "visible opacity-100 delay-200" : "invisible opacity-0"}`}
              >
                <div className="mt-6 grid gap-4 border-t border-linea-suave pt-4 text-[15px] sm:grid-cols-[auto_minmax(0,1fr)] sm:gap-x-6">
                  <span className="sello self-start justify-self-start">
                    <span aria-hidden>! </span>Cambio crítico
                  </span>
                  <div>
                    <p>
                      Si se investiga un contrabando de mercancías con impuestos especiales, como el tabaco, la Fiscalía
                      ahora tiene que pedir que se incauten los vehículos usados, y quedan retenidos mientras dure la
                      investigación. Si tu carga viaja en vehículos propios o de un transportista, revisa con tu asesor qué
                      pasa con ellos en ese caso.
                    </p>
                    <p className="mt-2 text-sm text-grafito">Vigente desde el 01-11-2026.</p>
                  </div>
                </div>
                <div className="mt-4 flex items-center justify-between gap-3">
                  <Link to={exampleHref(HERO)} className="enlace text-sm">
                    Ver esta versión en el Radar
                  </Link>
                  {!prefersReduced() && (
                    <button type="button" className="boton-chico" onClick={replay}>
                      Ver de nuevo
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
          {(stage === "pages" || stage === "leaving") && (
            <div
              className={`absolute inset-x-0 top-5 bottom-0 transition-opacity duration-400 ${stage === "pages" ? "opacity-100" : "opacity-0"}`}
            >
              <NoiseFilterSketch key={run} onDone={() => setStage("leaving")} />
            </div>
          )}
        </div>
      </figure>
    </div>
  );
}
