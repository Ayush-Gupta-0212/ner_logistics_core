import { panel } from "../format";
import { useStore } from "../store";
import type { Severity } from "../types";

const tone: Record<Severity, string> = {
  CRITICAL: "border-l-rose-500 bg-rose-500/10",
  WARNING: "border-l-amber-400 bg-amber-400/5",
  INFO: "border-l-cyan-400 bg-cyan-400/5",
};

export default function AlertFeed() {
  const alerts = useStore((s) => s.alerts);
  const select = useStore((s) => s.select);

  return (
    <aside className={`${panel} pointer-events-auto absolute left-3 top-[104px] bottom-24 z-10 hidden w-64 flex-col lg:flex xl:w-80`}>
      <div className="flex items-center justify-between border-b border-white/10 px-3 py-2">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">Alerts</h2>
        <span className="text-[10px] text-slate-500">{alerts.length}</span>
      </div>
      <ol className="flex-1 space-y-1.5 overflow-y-auto p-2">
        {alerts.length === 0 && <li className="p-3 text-xs text-slate-500">No alerts yet. Road status changes, reroutes and risk warnings appear here.</li>}
        {alerts.map((a) => (
          <li
            key={a.id}
            className={`alert-item cursor-pointer rounded-md border-l-4 px-2.5 py-1.5 ${tone[a.severity]} hover:bg-white/5`}
            onClick={() => {
              if (a.disruptionId) select({ kind: "disruption", id: a.disruptionId });
              else if (a.sectionId) select({ kind: "section", id: a.sectionId });
              else if (a.tripIds?.length === 1) select({ kind: "trip", id: a.tripIds[0] });
            }}
          >
            <div className="text-[13px] leading-snug text-slate-100">{a.text}</div>
            <div className="mt-0.5 text-[10px] text-slate-500">
              {a.severity} · {new Date(a.ts).toLocaleTimeString("en-IN", { hour12: false })}
            </div>
          </li>
        ))}
      </ol>
    </aside>
  );
}
