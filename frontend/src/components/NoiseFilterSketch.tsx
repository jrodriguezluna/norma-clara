import { useEffect, useRef, useState } from "react";
import type p5 from "p5";
import { HERO_DIFF } from "../lib/homeExamples";
// Primer paso de la portada (p5.js): la comparación real entre dos versiones de la
// Ordenanza de Aduanas. Cada hoja es una página; cada marca, un bloque que cambió. Los
// bloques que solo cambiaron de página se desvanecen y queda resaltada la página que
// obliga a actuar. Ocupa todo su contenedor, que reserva el alto de la cita.
const C = {
  linea: "#cfcfcc",
  lineaSuave: "#ececea",
  grafito: "#575757",
  tinta: "#000000",
  resaltador: "#ffe500",
};
// Tiempos en ms. Cada leyenda queda en pantalla el tiempo suficiente para leerla, y
// "36 bloques distintos" aparece recién cuando ya están todas las marcas.
const T = {
  pages: 600, // las hojas aparecen
  scanEnd: 2600, // la última marca ya se ve completa
  found: 3000, // leyenda: bloques distintos
  discard: 4600, // leyenda: se descartan
  fadeStart: 4900,
  fadeEnd: 5700,
  result: 7000, // leyenda: queda la página crítica
  markEnd: 7700,
  hold: 9400,
};
const MARK_IN = 220;
const CAPTIONS = [
  `Comparando las ${HERO_DIFF.pages} páginas con la versión anterior…`,
  `${HERO_DIFF.reflowPages.length + HERO_DIFF.textPages.length} bloques distintos.`,
  `${HERO_DIFF.reflowPages.length} solo cambiaron de página por el formato. Se descartan.`,
  `Quedan ${HERO_DIFF.textPages.length} con cambios de texto. El de la página ${HERO_DIFF.criticalPage} obliga a actuar.`,
];
const CAPTION_H = 30;
interface Layout {
  cols: number;
  pw: number;
  ph: number;
  gap: number;
  top: number;
}
/** La grilla de hojas más grande que cabe en el espacio disponible (hoja de 1:1,3). */
function layoutFor(width: number, height: number): Layout {
  const gap = width < 440 ? 4 : 6;
  let best: Layout = { cols: 25, pw: 1, ph: 1.3, gap, top: 0 };
  for (let cols = 8; cols <= 25; cols++) {
    const rows = Math.ceil(HERO_DIFF.pages / cols);
    const pw = Math.min((width - gap * (cols - 1)) / cols, (height - gap * (rows - 1)) / rows / 1.3);
    if (pw > best.pw) best = { cols, pw, ph: pw * 1.3, gap, top: 0 };
  }
  const rows = Math.ceil(HERO_DIFF.pages / best.cols);
  best.top = Math.max(0, (height - (rows * best.ph + (rows - 1) * gap)) / 2);
  return best;
}
interface Mark {
  page: number;
  slot: number; // altura dentro de la hoja (ilustrativa)
  text: boolean; // cambio de texto: sobrevive al filtro
}
function buildMarks(): Mark[] {
  const seen = new Map<number, number>();
  const slot = (page: number) => {
    const n = seen.get(page) ?? 0;
    seen.set(page, n + 1);
    return n;
  };
  return [
    ...HERO_DIFF.reflowPages.map((page) => ({ page, slot: slot(page), text: false })),
    ...HERO_DIFF.textPages.map((page) => ({ page, slot: slot(page), text: true })),
  ];
}
const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
const ease = (x: number) => 1 - Math.pow(1 - clamp01(x), 3);
function phaseAt(t: number): number {
  if (t < T.found) return 0;
  if (t < T.discard) return 1;
  if (t < T.result) return 2;
  return 3;
}
export function NoiseFilterSketch({ onDone }: { onDone: () => void }) {
  const box = useRef<HTMLDivElement>(null);
  const [phase, setPhase] = useState(0);
  const done = useRef(onDone);
  done.current = onDone;
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const canvasH = () => Math.max(40, el.clientHeight - CAPTION_H);
    let layout = layoutFor(el.clientWidth, canvasH());
    let sketch: p5 | null = null;
    let cancelled = false;
    const marks = buildMarks();
    const observer = new ResizeObserver(() => {
      layout = layoutFor(el.clientWidth, canvasH());
      sketch?.resizeCanvas(el.clientWidth, canvasH());
    });
    observer.observe(el);
    import("p5")
      .then(({ default: P5 }) => {
        if (cancelled) return;
        sketch = new P5((p: p5) => {
          let start = 0;
          let lastPhase = -1;
          const origin = (page: number) => {
            const i = page - 1;
            return {
              x: (i % layout.cols) * (layout.pw + layout.gap),
              y: layout.top + Math.floor(i / layout.cols) * (layout.ph + layout.gap),
            };
          };
          const withAlpha = (hex: string, a: number) => {
            const c = p.color(hex);
            c.setAlpha(255 * a);
            return c;
          };
          // Hoja con la esquina doblada, para que se lea como página y no como casilla.
          const drawPage = (page: number, alpha: number) => {
            const { x, y } = origin(page);
            const { pw, ph } = layout;
            const f = pw * 0.24;
            p.strokeWeight(1);
            p.stroke(withAlpha(C.linea, alpha));
            p.fill(255, 255, 255, 255 * alpha);
            p.beginShape();
            p.vertex(x + 0.5, y + 0.5);
            p.vertex(x + pw - f, y + 0.5);
            p.vertex(x + pw - 0.5, y + f);
            p.vertex(x + pw - 0.5, y + ph - 0.5);
            p.vertex(x + 0.5, y + ph - 0.5);
            p.endShape(p.CLOSE);
            p.fill(withAlpha(C.lineaSuave, alpha));
            p.triangle(x + pw - f, y + 0.5, x + pw - f, y + f, x + pw - 0.5, y + f);
            p.stroke(withAlpha(C.lineaSuave, alpha));
            p.strokeWeight(Math.max(1, ph * 0.035));
            for (let k = 0; k < 6; k++) {
              const ly = y + ph * (0.3 + k * 0.1);
              p.line(x + pw * 0.16, ly, x + pw * (k === 5 ? 0.55 : 0.84), ly);
            }
          };
          const markY = (m: Mark) => origin(m.page).y + layout.ph * (0.3 + ((m.slot * 2 + (m.page % 3)) % 6) * 0.1);
          const drawFrame = (t: number) => {
            p.clear();
            for (let page = 1; page <= HERO_DIFF.pages; page++) drawPage(page, ease((t - page * 4) / T.pages));
            // La página crítica se resalta de izquierda a derecha, como el marcador.
            const sweep = ease((t - T.result) / (T.markEnd - T.result));
            if (sweep > 0) {
              const { x, y } = origin(HERO_DIFF.criticalPage);
              const { pw, ph } = layout;
              const f = pw * 0.24;
              p.noStroke();
              p.fill(C.resaltador);
              p.rect(x + 1, y + f, (pw - 2) * sweep, ph - f - 1);
              p.rect(x + 1, y + 1, Math.min(pw - f - 1, (pw - 2) * sweep), f);
              p.noFill();
              p.stroke(withAlpha(C.tinta, sweep));
              p.strokeWeight(1.5);
              p.beginShape();
              p.vertex(x + 0.75, y + 0.75);
              p.vertex(x + pw - f, y + 0.75);
              p.vertex(x + pw - 0.75, y + f);
              p.vertex(x + pw - 0.75, y + ph - 0.75);
              p.vertex(x + 0.75, y + ph - 0.75);
              p.endShape(p.CLOSE);
            }
            for (const m of marks) {
              const appear = ease((t - (T.pages + (m.page / HERO_DIFF.pages) * (T.scanEnd - T.pages - MARK_IN))) / MARK_IN);
              if (appear <= 0) continue;
              const fade = m.text ? 1 : 1 - ease((t - T.fadeStart) / (T.fadeEnd - T.fadeStart));
              if (fade <= 0) continue;
              const { x } = origin(m.page);
              const y = markY(m);
              p.stroke(withAlpha(m.text && t >= T.fadeStart ? C.tinta : C.grafito, appear * fade));
              p.strokeWeight(Math.max(2, layout.ph * 0.06));
              p.strokeCap(p.SQUARE);
              p.line(x + layout.pw * 0.16, y, x + layout.pw * (0.16 + 0.68 * appear), y);
            }
          };
          p.setup = () => {
            p.createCanvas(el.clientWidth, canvasH());
            p.pixelDensity(Math.min(2, window.devicePixelRatio || 1));
            start = p.millis();
          };
          p.draw = () => {
            const t = p.millis() - start;
            const ph = phaseAt(t);
            if (ph !== lastPhase) {
              lastPhase = ph;
              setPhase(ph);
            }
            drawFrame(t);
            if (t >= T.hold) {
              p.noLoop();
              done.current();
            }
          };
        }, el);
      })
      .catch(() => {
        // Sin p5 la portada pasa directo al texto del documento.
        if (!cancelled) done.current();
      });
    return () => {
      cancelled = true;
      observer.disconnect();
      sketch?.remove();
    };
  }, []);
  return (
    <div ref={box} className="absolute inset-0 [&_canvas]:block" aria-hidden>
      <p key={phase} className={`aparecer absolute inset-x-0 bottom-0 text-sm ${phase === 3 ? "text-tinta" : "text-grafito"}`}>
        {CAPTIONS[phase]}
      </p>
    </div>
  );
}
