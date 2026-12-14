import { diffWords } from "diff";

// Diff por palabra en un solo párrafo: lo eliminado tachado con "−" y lo agregado
// resaltado con "+". El signo hace que la diferencia no dependa solo del color (Req. 13.4, 13.5).
export function WordDiff({ before, after, className = "" }: { before: string; after: string; className?: string }) {
  const parts = diffWords(before, after);
  return (
    <p className={`font-ley text-[17px] leading-[1.7] whitespace-pre-wrap ${className}`}>
      {parts.map((part, i) => {
        if (part.added) {
          return (
            <ins key={i} className="marca">
              <span aria-hidden className="mr-0.5 font-app text-[13px] font-extrabold">
                +
              </span>
              <span className="sr-only">agregado: </span>
              {part.value}
            </ins>
          );
        }
        if (part.removed) {
          // El signo va fuera del tachado para que no quede rayado.
          return (
            <span key={i}>
              <span aria-hidden className="mr-0.5 font-app text-[13px] font-extrabold text-grafito">
                −
              </span>
              <del className="tachado">
                <span className="sr-only">eliminado: </span>
                {part.value}
              </del>
            </span>
          );
        }
        return <span key={i}>{part.value}</span>;
      })}
    </p>
  );
}
