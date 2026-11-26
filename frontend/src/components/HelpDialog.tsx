import { panel } from "../format";
import { useStore } from "../store";

const KEYS: [string, string][] = [
  ["N", "Next scenario step"],
  ["R", "Reset the scenario"],
  ["1 / 2 / 3", "Camera bookmarks"],
  ["T", "3D terrain"],
  ["K", "Risk layer"],
  ["A", "Villages and hospitals"],
  ["P", "Projector theme"],
  ["H", "Hide the panels"],
  ["?", "This help"],
  ["Esc", "Clear the selection / close"],
];

const REAL = [
  "Road network: OpenStreetMap, 23.6k road segments (NH-10) and 61k (NH-6/NH-27)",
  "Terrain and slopes: Copernicus GLO-30 elevation model",
  "Routing: Dijkstra over the whole corridor graph, live road status, bridge limits and vehicle weight (p95 under 30 ms)",
  "Rainfall and soil moisture: live from Open-Meteo, hourly",
];

const SIMULATED = [
  "Trucks, their cargo and GPS positions",
  "Scenario rainfall and the landslide / bridge incidents",
  "Telecom dead zones (trucks go silent, then flush buffered positions)",
];

export default function HelpDialog() {
  const set = useStore((s) => s.set);
  const close = () => set({ helpOpen: false });
  return (
    <div className="absolute inset-0 z-50 flex items-center justify-center bg-black/50" onClick={close}>
      <div className={`${panel} max-h-[85vh] w-[min(56rem,92vw)] overflow-y-auto p-6`} onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-cyan-300">About this demo</div>
            <h2 className="mt-1 text-2xl font-semibold text-slate-50">NER Logistics Control Tower</h2>
            <p className="mt-1 max-w-2xl text-sm text-slate-300">
              One live picture of road status, convoys and disruption risk on North-East India's hill corridors, with
              rerouting in under a second when a road closes.
            </p>
          </div>
          <button onClick={close} className="rounded-md border border-white/10 px-2 py-1 text-sm text-slate-300 hover:bg-white/5">Close</button>
        </div>

        <div className="mt-5 grid gap-5 md:grid-cols-3">
          <section>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-emerald-300">Real</h3>
            <ul className="mt-2 space-y-1.5 text-[13px] text-slate-200">{REAL.map((t) => <li key={t}>{t}</li>)}</ul>
          </section>
          <section>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-violet-300">Simulated (labelled on screen)</h3>
            <ul className="mt-2 space-y-1.5 text-[13px] text-slate-200">{SIMULATED.map((t) => <li key={t}>{t}</li>)}</ul>
            <h3 className="mt-4 text-xs font-semibold uppercase tracking-wider text-slate-300">Map legend</h3>
            <ul className="mt-2 space-y-1 text-[13px] text-slate-200">
              <li><span className="mr-2 inline-block h-1 w-6 rounded bg-teal-400 align-middle" />Open</li>
              <li><span className="mr-2 inline-block h-1 w-6 rounded border-t-2 border-dashed border-amber-400 align-middle" />Restricted (one lane / weight limit)</li>
              <li><span className="mr-2 inline-block h-1.5 w-6 rounded bg-rose-500 align-middle" />Blocked</li>
              <li><span className="mr-2 inline-block h-2 w-6 rounded bg-orange-500/50 blur-[2px] align-middle" />Glow: disruption risk</li>
            </ul>
          </section>
          <section>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-cyan-300">Presenter keys</h3>
            <table className="mt-2 w-full text-[13px]">
              <tbody>
                {KEYS.map(([k, v]) => (
                  <tr key={k}>
                    <td className="py-0.5 pr-3"><kbd className="rounded border border-white/20 bg-white/5 px-1.5 font-mono text-[12px] text-slate-100">{k}</kbd></td>
                    <td className="py-0.5 text-slate-300">{v}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </div>
        <p className="mt-5 border-t border-white/10 pt-3 text-[11px] text-slate-500">
          Governance: the risk model is advisory and never closes a road by itself. Road status changes only through a
          control-room action or verified field reports. Data © OpenStreetMap contributors (ODbL); Copernicus DEM © DLR / Airbus,
          provided under COPERNICUS by the EU and ESA; weather by Open-Meteo.
        </p>
      </div>
    </div>
  );
}
