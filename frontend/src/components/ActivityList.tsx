import { Link } from "react-router-dom";
import type { ActivityItem } from "../api/client";
import { describe, groupByDay } from "../lib/activity";
import { processedAt } from "../lib/dates";
import { ImportedTag } from "./ui";

const WHAT_CLS: Record<string, string> = {
  critical: "font-bold",
  noise: "font-bold text-grafito",
  check: "font-bold",
  issue: "font-bold text-alerta",
};

function Item({ item }: { item: ActivityItem }) {
  const t = describe(item);
  const body = (
    <>
      <span className={WHAT_CLS[t.tone]}>
        {t.tone === "critical" && <span aria-hidden>! </span>}
        {t.what}
      </span>
      {t.doc && <span className="my-0.5 block font-ley text-[15px] leading-snug font-semibold">{t.doc}</span>}
      {t.detail && <span className={`text-grafito ${t.doc ? "block" : ""}`}> {t.detail}</span>}
    </>
  );
  return (
    <li className="border-b border-linea-suave py-2.5 text-sm last:border-b-0">
      {t.href ? (
        <Link to={t.href} className="block rounded-[2px] hover:bg-[#fafafa]">
          {body}
        </Link>
      ) : (
        <div>{body}</div>
      )}
      {t.imported && item.kind === "event" && (
        <span className="mt-1 flex flex-wrap items-center gap-x-2 text-[12px] text-grafito">
          <ImportedTag />
          procesado el {processedAt(item.processed_at)}
        </span>
      )}
    </li>
  );
}

export function ActivityList({ items, now, headingLevel = 3 }: { items: ActivityItem[]; now: Date; headingLevel?: 2 | 3 }) {
  const H = headingLevel === 2 ? "h2" : "h3";
  return (
    <div>
      {groupByDay(items, now).map((g, i) => (
        <section key={`${g.key}-${i}`} aria-label={g.label}>
          <H className={`border-b border-linea pb-1 font-ley text-[15px] font-semibold ${i === 0 ? "" : "mt-[18px]"} mb-1.5`}>
            {g.label}
          </H>
          <ul>
            {g.items.map((it) => (
              <Item key={`${it.kind}-${it.id}`} item={it} />
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
