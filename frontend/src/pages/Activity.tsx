import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, type ActivityFilter, type ActivityItem } from "../api/client";
import { ActivityList } from "../components/ActivityList";
import { ErrorBox, Loading } from "../components/ui";

const FILTERS: { value: ActivityFilter | null; label: string }[] = [
  { value: null, label: "Todo" },
  { value: "CRITICAL", label: "Críticos" },
  { value: "NOISE", label: "Ruido" },
  { value: "CHECK", label: "Revisiones" },
];
const PAGE = 25;

function parseFilter(v: string | null): ActivityFilter | null {
  return v === "CRITICAL" || v === "NOISE" || v === "CHECK" ? v : null;
}

/** Vista Actividad con filtros y carga progresiva (Req. 35.2). */
export default function Activity() {
  const [params, setParams] = useSearchParams();
  const filter = parseFilter(params.get("tipo"));
  const [items, setItems] = useState<ActivityItem[] | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (before: string | null) => {
      const res = await api.activity({ limit: PAGE, before, type: filter });
      setItems((prev) => (before && prev ? [...prev, ...res.items] : res.items));
      setCursor(res.next_cursor);
    },
    [filter],
  );

  useEffect(() => {
    setItems(null);
    setError(null);
    load(null).catch((e) => setError((e as Error).message));
  }, [load]);

  const more = async () => {
    setLoadingMore(true);
    try {
      await load(cursor);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoadingMore(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="font-ley text-[28px] leading-tight font-[650]">Actividad</h1>
      <p className="mt-1 mb-5 text-grafito">Lo que Norma Clara revisó y encontró en todos tus documentos, de lo más reciente a lo más antiguo.</p>
      <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Filtrar la actividad">
        {FILTERS.map((f) => {
          const active = f.value === filter;
          return (
            <button
              key={f.label}
              type="button"
              aria-pressed={active}
              className={active ? "boton-primario py-1" : "boton-secundario py-1"}
              onClick={() => setParams(f.value ? { tipo: f.value } : {}, { replace: true })}
            >
              {f.label}
            </button>
          );
        })}
      </div>
      {error && <ErrorBox message={error} />}
      <section className="hoja px-[22px] pt-5 pb-3">
        {!items && !error && <Loading text="Cargando actividad…" />}
        {items && items.length === 0 && <p className="pb-2 text-grafito">No hay actividad con este filtro.</p>}
        {items && items.length > 0 && <ActivityList items={items} now={new Date()} headingLevel={2} />}
        {cursor && (
          <button type="button" className="boton-secundario my-3" disabled={loadingMore} onClick={more}>
            {loadingMore ? "Cargando…" : "Cargar más"}
          </button>
        )}
      </section>
    </div>
  );
}
