import { Link } from "react-router-dom";
import { HeroChange } from "../components/HeroChange";
import { CRITICAL_EXAMPLE, exampleHref, NOISE_EXAMPLE } from "../lib/homeExamples";
// Inicio (prototipo). Todo el contenido es estático y sale de eventos reales de la
// demo: textos copiados tal cual de las versiones publicadas en BCN y la DT.
// La hoja de la portada está en components/HeroChange.tsx.
// Los enlaces usan la fecha de vigencia (lib/homeExamples.ts), no la etiqueta.
// Código del Trabajo (edición DT), v3 (07-10-2026) -> v4 (02-11-2026), evento de ruido.
// Ley 19.886, art. 3 bis, v3 (05-02-2026) -> v4 (01-11-2026).
function Removed({ children }: { children: string }) {
  return (
    <span>
      <span aria-hidden className="mr-0.5 font-app text-[0.75em] font-extrabold text-grafito">
        −
      </span>
      <del className="tachado">
        <span className="sr-only">eliminado: </span>
        {children}
      </del>
    </span>
  );
}
function Added({ children }: { children: string }) {
  return (
    <ins className="marca">
      <span aria-hidden className="mr-0.5 font-app text-[0.75em] font-extrabold">
        +
      </span>
      <span className="sr-only">agregado: </span>
      {children}
    </ins>
  );
}
const STEPS = [
  {
    title: "Revisa los documentos oficiales",
    text: "Cada 6 horas consulta el PDF en el sitio del Estado. Si el documento no cambió, no lo vuelve a descargar.",
  },
  {
    title: "Descarta lo que es solo forma",
    text: "Compara con la versión anterior. Un cambio de portada, de ISBN o de formato queda registrado como ruido y no genera alerta.",
  },
  {
    title: "Te avisa por correo",
    text: "Si un cambio te obliga a actuar, te llega un correo con qué cambió, desde cuándo rige y el enlace para revisarlo. No tienes que entrar a revisar.",
  },
  {
    title: "Tú decides qué se envía",
    text: "En la app ves la cita exacta del documento y las acciones propuestas: un correo, un recordatorio o un ítem de checklist. Nada sale hasta que una persona lo aprueba.",
  },
];
const AUDIENCES = [
  {
    who: "Importadores y agentes de aduanas",
    docs: ["Ordenanza de Aduanas (DFL 30)", "Apéndice X del Compendio de Normas Aduaneras"],
  },
  {
    who: "Proveedores del Estado",
    docs: ["Ley 19.886 de Compras Públicas", "Ley 21.131 de Pago a 30 Días", "Bases Tipo de ChileCompra"],
  },
  {
    who: "Empleadores",
    docs: ["Código del Trabajo, edición de la Dirección del Trabajo"],
  },
];
export default function Home() {
  return (
    <div className="space-y-16">
      <section className="grid items-start gap-10 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:gap-14">
        <div className="pt-2">
          <h1 className="font-ley text-[34px] leading-[1.15] font-[650] tracking-[-0.015em] text-balance sm:text-[42px]">
            Las normas cambian sin aviso. Entérate antes del trámite.
          </h1>
          <p className="mt-5 max-w-[46ch] text-[17px] leading-relaxed text-grafito">
            Norma Clara vigila leyes, normas aduaneras y bases de compras públicas en los sitios del Estado. Descarta los
            cambios de forma y te avisa por correo cuando uno te obliga a actuar.
          </p>
          <div className="mt-7 flex flex-wrap gap-3">
            <Link to="/radar" className="boton-primario">
              Ver los documentos vigilados
            </Link>
            <a href="#como-funciona" className="boton-secundario">
              Cómo funciona
            </a>
          </div>
        </div>
        <HeroChange />
      </section>
      <section aria-labelledby="ruido">
        <h2 id="ruido" className="font-ley text-[25px] leading-tight font-[650]">
          La mayoría de los cambios no te afectan
        </h2>
        <p className="mt-2 max-w-[62ch] text-grafito">
          Los documentos oficiales se reeditan seguido por motivos de forma. Norma Clara los revisa igual, pero solo te
          avisa cuando cambia una obligación.
        </p>
        <div className="mt-6 grid gap-5 md:grid-cols-2">
          <article className="hoja px-6 py-5">
            <p className="text-sm text-grafito">
              <strong className="text-tinta">Código del Trabajo</strong>, edición de noviembre de 2026
            </p>
            <p className="mt-3 font-ley text-[17px] leading-[1.7]">
              ISBN: <Removed>978-956-6098-95-9</Removed> <Added>978-956-6098-96-6</Added> Edición actualizada al{" "}
              <Removed>7 de octubre</Removed> <Added>2 de noviembre</Added> de 2026
            </p>
            <p className="mt-4 border-t border-linea-suave pt-3 text-sm">
              <strong className="block text-[15px]">Ruido descartado</strong>
              Cambió la portada, el ISBN y el comité editorial. Ningún artículo, plazo ni multa. Sin alerta.
            </p>
            <Link to={exampleHref(NOISE_EXAMPLE)} className="enlace mt-3 inline-block text-sm">
              Ver esta versión en el Radar
            </Link>
          </article>
          <article className="hoja px-6 py-5">
            <p className="text-sm text-grafito">
              <strong className="text-tinta">Ley 19.886 de Compras Públicas</strong>, versión vigente desde el 01-11-2026
            </p>
            <p className="mt-3 font-ley text-[17px] leading-[1.7]">
              …el inciso séptimo del artículo 25 bis<Removed> y</Removed>
              <Added>,</Added> los artículos 35 bis<Added>, 35 ter</Added> y 35 sexies, sin perjuicio de las sanciones que
              sean procedentes.
            </p>
            <p className="mt-4 border-t border-linea-suave pt-3 text-sm">
              <span className="sello">
                <span aria-hidden>! </span>Cambio crítico
              </span>
              <span className="mt-1.5 block">
                Una coma y un número de artículo: las concesiones de obra pública quedan sujetas a una regla más. Te
                avisa y te propone qué hacer.
              </span>
            </p>
            <Link to={exampleHref(CRITICAL_EXAMPLE)} className="enlace mt-3 inline-block text-sm">
              Ver esta versión en el Radar
            </Link>
          </article>
        </div>
      </section>
      <section id="como-funciona" aria-labelledby="como-funciona-titulo" className="scroll-mt-6">
        <h2 id="como-funciona-titulo" className="font-ley text-[25px] leading-tight font-[650]">
          Cómo funciona
        </h2>
        <ol className="mt-6 grid gap-x-8 gap-y-7 sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map((step, i) => (
            <li key={step.title} className="border-t-[3px] border-tinta pt-3">
              <span className="font-ley text-[28px] leading-none font-[650]" aria-hidden>
                {i + 1}
              </span>
              <h3 className="mt-2 text-[17px] leading-snug font-bold">{step.title}</h3>
              <p className="mt-1.5 text-[15px] text-grafito">{step.text}</p>
            </li>
          ))}
        </ol>
      </section>
      <section aria-labelledby="para-quien" className="hoja px-6 py-6 sm:px-9">
        <h2 id="para-quien" className="font-ley text-[25px] leading-tight font-[650]">
          Qué vigila hoy
        </h2>
        <div className="mt-5 grid gap-6 md:grid-cols-3 md:gap-8">
          {AUDIENCES.map((a) => (
            <div key={a.who}>
              <h3 className="text-[17px] font-bold">{a.who}</h3>
              <ul className="mt-2 space-y-1 font-ley text-[16px]">
                {a.docs.map((d) => (
                  <li key={d}>{d}</li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <div className="mt-7 flex flex-col gap-3 border-t border-linea-suave pt-5 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-[15px] text-grafito">Cada documento muestra su historia de versiones con la fecha real de vigencia.</p>
          <Link to="/radar" className="boton-primario self-start sm:self-auto">
            Ver los documentos vigilados
          </Link>
        </div>
      </section>
    </div>
  );
}
