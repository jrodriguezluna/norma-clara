import { diffWords } from "diff";

// Diff a nivel de palabra. Además del color, antepone "-" y "+" para que la
// diferencia no dependa solo del color (Req. 13.4, 13.5).
export function WordDiff({ before, after, side }: { before: string; after: string; side: "before" | "after" }) {
  const parts = diffWords(before, after);
  return (
    <p className="whitespace-pre-wrap leading-relaxed">
      {parts.map((part, i) => {
        if (part.added) {
          if (side === "before") return null;
          return (
            <ins key={i} className="rounded bg-green-200 px-0.5 font-medium text-green-900 no-underline">
              <span aria-hidden className="font-mono text-green-700">
                +
              </span>
              <span className="sr-only">insertado: </span>
              {part.value}
            </ins>
          );
        }
        if (part.removed) {
          if (side === "after") return null;
          return (
            <del key={i} className="rounded bg-red-200 px-0.5 font-medium text-red-900 no-underline">
              <span aria-hidden className="font-mono text-red-700">
                -
              </span>
              <span className="sr-only">eliminado: </span>
              {part.value}
            </del>
          );
        }
        return <span key={i}>{part.value}</span>;
      })}
    </p>
  );
}
