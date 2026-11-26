import HealthPanel from "./components/HealthPanel";
import MapView from "./components/MapView";

export default function App() {
  return (
    <div className="relative h-full w-full">
      <MapView />
      <header className="pointer-events-none absolute left-4 top-4 rounded-xl border border-white/10 bg-slate-900/70 px-4 py-3 backdrop-blur">
        <h1 className="text-sm font-semibold tracking-wide text-cyan-300">NER LOGISTICS CONTROL TOWER</h1>
        <p className="text-xs text-slate-400">NH-10 Sevoke–Gangtok · NH-27/NH-6 Guwahati–Silchar</p>
      </header>
      <HealthPanel />
    </div>
  );
}
