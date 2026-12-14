import { useCallback, useEffect, useState } from "react";
import { Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { api, type DeploymentProfile } from "./api/client";
import { DemoMenu } from "./components/DemoMenu";
import { Footer } from "./components/Footer";
import { longToday } from "./lib/dates";
import { NavContext } from "./nav";
import Activity from "./pages/Activity";
import EventRedirect from "./pages/EventRedirect";
import Home from "./pages/Home";
import Radar from "./pages/Radar";

const linkCls = ({ isActive }: { isActive: boolean }) =>
  `pb-[3px] ${isActive ? "border-b-[3px] border-resaltador font-bold" : "border-b-[3px] border-transparent"}`;

export default function App() {
  const [watched, setWatched] = useState<number | null>(null);
  // Si /api/health falla se asume "demo": es la opción conservadora para una URL pública.
  const [profile, setProfile] = useState<DeploymentProfile>("demo");
  const [readOnly, setReadOnly] = useState(true);
  const [resetCount, setResetCount] = useState(0);
  const location = useLocation();
  const onRadar = location.pathname === "/radar" || location.pathname.startsWith("/fuentes");

  useEffect(() => {
    api
      .health()
      .then((h) => {
        setProfile(h.deployment_profile === "produccion" ? "produccion" : "demo");
        setReadOnly(h.read_only ?? false);
      })
      .catch(() => setProfile("demo"));
  }, []);

  const refresh = useCallback(() => {
    api
      .radar()
      .then((r) => setWatched(r.metrics.watched))
      .catch(() => {});
  }, []);
  useEffect(refresh, [refresh]);

  return (
    <NavContext.Provider value={{ watched, profile, readOnly, refresh }}>
      <div className="mx-auto max-w-[1180px] px-4 pb-20 sm:px-7">
        <header className="flex flex-col items-start justify-between gap-4 border-b-[3px] border-tinta pt-7 pb-[18px] md:flex-row md:items-end">
          <div>
            <NavLink to="/" className="inline-flex items-center gap-3 font-ley text-[30px] leading-none font-bold tracking-[-0.01em]">
              <img src="/norma-clara-anteojos.svg" alt="" className="h-[38px] w-auto" />
              Norma Clara
            </NavLink>
            <p className="mt-1.5 text-[15px] text-grafito">Cambios silenciosos en normas chilenas, explicados</p>
          </div>
          <nav className="flex items-center gap-[22px] text-[15px]" aria-label="Principal">
            <NavLink to="/" end className={linkCls}>
              Inicio
            </NavLink>
            <NavLink to="/radar" className={() => linkCls({ isActive: onRadar })} aria-current={onRadar ? "page" : undefined}>
              Radar
            </NavLink>
            <NavLink to="/actividad" className={linkCls}>
              Actividad
            </NavLink>
            {profile === "demo" && (readOnly ? <span className="text-grafito">Demo pública · solo lectura</span> : <DemoMenu onReset={() => setResetCount((n) => n + 1)} />)}
          </nav>
        </header>
        <div className="flex flex-col justify-between gap-0.5 pt-2 pb-[30px] text-sm text-grafito md:flex-row">
          <span>{longToday(new Date())}</span>
          {watched != null && (
            <span>
              {watched === 1 ? "1 documento vigilado" : `${watched} documentos vigilados`}, revisados cada 6 horas
            </span>
          )}
        </div>
        <main key={resetCount}>
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/radar" element={<Radar />} />
            <Route path="/inicio" element={<Navigate to="/" replace />} />
            <Route path="/fuentes/:sourceId" element={<Radar />} />
            <Route path="/fuentes/:sourceId/:label" element={<Radar />} />
            <Route path="/actividad" element={<Activity />} />
            <Route path="/eventos/:sourceId/:eventId" element={<EventRedirect />} />
            <Route path="/ruido" element={<Navigate to="/actividad?tipo=NOISE" replace />} />
            <Route
              path="*"
              element={
                <p className="text-grafito">
                  Esta página no existe.{" "}
                  <NavLink to="/radar" className="enlace text-tinta">
                    Ve al Radar
                  </NavLink>
                </p>
              }
            />
          </Routes>
        </main>
        <Footer />
      </div>
    </NavContext.Provider>
  );
}
