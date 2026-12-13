import { useCallback, useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import { api, type DeploymentProfile } from "./api/client";
import { NavContext } from "./nav";
import Inspector from "./pages/Inspector";
import NoiseLog from "./pages/NoiseLog";
import Radar from "./pages/Radar";

const linkCls = ({ isActive }: { isActive: boolean }) =>
  `rounded-md px-3 py-1.5 text-sm font-medium ${isActive ? "bg-slate-100 text-slate-900" : "text-slate-600 hover:text-slate-900"}`;

export default function App() {
  const [noiseCount, setNoiseCount] = useState(0);
  // Si /api/health falla se asume "demo": es la opción conservadora para una URL pública.
  const [profile, setProfile] = useState<DeploymentProfile>("demo");
  useEffect(() => {
    api
      .health()
      .then((h) => setProfile(h.deployment_profile === "produccion" ? "produccion" : "demo"))
      .catch(() => setProfile("demo"));
  }, []);
  const refresh = useCallback(() => {
    api
      .radar()
      .then((r) => setNoiseCount(r.metrics.noise_events))
      .catch(() => {});
  }, []);
  useEffect(refresh, [refresh]);

  return (
    <NavContext.Provider value={{ noiseCount, profile, refresh }}>
      <div className="min-h-screen bg-slate-50 text-slate-900">
        <header className="border-b border-slate-200 bg-white">
          <nav className="mx-auto flex max-w-6xl items-center gap-6 px-6 py-3" aria-label="Principal">
            <NavLink to="/" className="flex items-center gap-2">
              <span className="grid h-7 w-7 place-items-center rounded-md bg-slate-900 font-mono text-xs font-bold text-white">
                §
              </span>
              <span className="text-base font-semibold tracking-tight">Norma Clara</span>
            </NavLink>
            <div className="flex items-center gap-1">
              <NavLink to="/" end className={linkCls}>
                Radar
              </NavLink>
              <NavLink to="/ruido" className={linkCls}>
                Registro de Ruido <span className="font-mono text-slate-500">({noiseCount})</span>
              </NavLink>
            </div>
            <span className="ml-auto hidden items-center gap-2 text-xs text-slate-500 sm:flex">
              Vigilancia de documentos oficiales · Chile
              {profile === "demo" && (
                <span className="rounded bg-amber-100 px-1.5 py-0.5 font-medium text-amber-900">Demo pública</span>
              )}
            </span>
          </nav>
        </header>
        <main className="mx-auto max-w-6xl px-6 py-6">
          <Routes>
            <Route path="/" element={<Radar />} />
            <Route path="/eventos/:sourceId/:eventId" element={<Inspector />} />
            <Route path="/ruido" element={<NoiseLog />} />
            <Route path="*" element={<p className="text-sm text-slate-600">Página no encontrada.</p>} />
          </Routes>
        </main>
      </div>
    </NavContext.Provider>
  );
}
