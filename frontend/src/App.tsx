import { useEffect, useState } from "react";

import AlertFeed from "./components/AlertFeed";
import HelpDialog from "./components/HelpDialog";
import LoginDialog from "./components/LoginDialog";
import MapView from "./components/MapView";
import ScenarioBar from "./components/ScenarioBar";
import SidePanel from "./components/SidePanel";
import TopBar from "./components/TopBar";
import { connectRealtime } from "./realtime";
import { useStore } from "./store";
import { useHotkeys } from "./useHotkeys";

export default function App() {
  const hudHidden = useStore((s) => s.hudHidden);
  const projector = useStore((s) => s.projector);
  const terrain3d = useStore((s) => s.terrain3d);
  const riskLayer = useStore((s) => s.riskLayer);
  const accessLayer = useStore((s) => s.accessLayer);
  const set = useStore((s) => s.set);
  const helpOpen = useStore((s) => s.helpOpen);
  const [loginOpen, setLoginOpen] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  useHotkeys();

  useEffect(() => {
    useStore
      .getState()
      .loadInitial()
      .then(connectRealtime)
      .catch((e) => setLoadError(String(e)));
  }, []);

  const openLogin = () => setLoginOpen(true);

  return (
    <div className={`relative h-full w-full overflow-hidden ${projector ? "projector" : ""}`}>
      <MapView />
      {loadError && (
        <div className="absolute left-1/2 top-1/2 z-50 -translate-x-1/2 -translate-y-1/2 rounded-lg bg-rose-950/90 p-4 text-sm text-rose-100">
          Couldn't reach the backend: {loadError}. Is <code>scripts\start-dev.cmd</code> running?
        </div>
      )}
      {!hudHidden && (
        <div className="pointer-events-none absolute inset-0">
          <TopBar onLogin={openLogin} />
          <AlertFeed />
          <SidePanel onLogin={openLogin} />
          <ScenarioBar onLogin={openLogin} />
          <div className="pointer-events-auto absolute bottom-[4.5rem] right-[19.5rem] z-10 flex gap-1 text-[11px] xl:right-[24.5rem]">
            <button onClick={() => set({ riskLayer: !riskLayer })} className={`rounded px-2 py-1 ${riskLayer ? "bg-rose-500/30 text-rose-100" : "bg-slate-900/80 text-slate-400"}`} title="Risk layer (K)">
              Risk
            </button>
            <button onClick={() => set({ accessLayer: !accessLayer })} className={`rounded px-2 py-1 ${accessLayer ? "bg-teal-500/30 text-teal-100" : "bg-slate-900/80 text-slate-400"}`} title="Villages and hospitals (A)">
              Access
            </button>
            <button onClick={() => set({ terrain3d: !terrain3d })} className={`rounded px-2 py-1 ${terrain3d ? "bg-cyan-500/30 text-cyan-100" : "bg-slate-900/80 text-slate-400"}`} title="3D terrain (T)">
              3D
            </button>
            <button onClick={() => set({ projector: !projector })} className={`rounded px-2 py-1 ${projector ? "bg-amber-500/30 text-amber-100" : "bg-slate-900/80 text-slate-400"}`} title="Projector theme (P)">
              Projector
            </button>
          </div>
        </div>
      )}
      {loginOpen && <LoginDialog onClose={() => setLoginOpen(false)} />}
      {helpOpen && <HelpDialog />}
    </div>
  );
}
