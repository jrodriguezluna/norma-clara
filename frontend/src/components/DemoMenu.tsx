import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";

/** Etiqueta "Demo pública" con su menú (Req. 38.1). */
export function DemoMenu({ onReset }: { onReset: () => void }) {
  const [open, setOpen] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => !root.current?.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const reset = async () => {
    setBusy(true);
    setMsg(null);
    try {
      await api.resetDemo();
      setMsg("Listo: las acciones del último cambio crítico de cada documento vuelven a estar por aprobar.");
      onReset();
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div ref={root} className="relative">
      <button
        type="button"
        aria-expanded={open}
        aria-controls="menu-demo"
        onClick={() => setOpen((o) => !o)}
        className="rounded-full border-[1.5px] border-tinta px-2.5 py-0.5 text-[13px] font-bold"
      >
        Demo pública
      </button>
      {open && (
        <div
          id="menu-demo"
          className="absolute right-0 z-20 mt-2 w-72 border-[1.5px] border-tinta bg-papel p-4 text-sm shadow-[4px_4px_0_var(--color-tinta)]"
        >
          <p>Los correos que apruebes llegan a una casilla fija de la demo, nunca a terceros.</p>
          <button type="button" className="boton-secundario mt-3 w-full" disabled={busy} onClick={reset}>
            {busy ? "Reiniciando…" : "Reiniciar demo"}
          </button>
          {msg && (
            <p className="mt-2 text-[13px] text-grafito" role="status">
              {msg}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
