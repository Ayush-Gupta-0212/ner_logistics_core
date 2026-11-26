import { clock, hm, panel } from "../format";
import { useStore } from "../store";

function Kpi({ label, value, tone = "text-slate-100", hint }: { label: string; value: string | number; tone?: string; hint?: string }) {
  return (
    <div className="min-w-[92px] px-3 py-1.5" title={hint}>
      <div className={`kpi-value font-semibold tabular-nums ${tone}`}>{value}</div>
      <div className="kpi-label text-slate-400">{label}</div>
    </div>
  );
}

export default function TopBar({ onLogin }: { onLogin: () => void }) {
  const corridors = useStore((s) => s.corridors);
  const corridor = useStore((s) => s.corridor);
  const sections = useStore((s) => s.sections);
  const trips = useStore((s) => s.trips);
  const connected = useStore((s) => s.connected);
  const simTs = useStore((s) => s.simTs);
  const speed = useStore((s) => s.speed);
  const scenario = useStore((s) => s.scenario);
  const user = useStore((s) => s.user);
  const lastReroute = useStore((s) => s.lastReroute);
  const access = useStore((s) => s.access);
  const set = useStore((s) => s.set);

  const mine = sections.filter((f) => f.properties.corridor === corridor);
  const blocked = mine.filter((f) => f.properties.status === "BLOCKED").length;
  const restricted = mine.filter((f) => f.properties.status === "RESTRICTED").length;
  const highRisk = mine.filter((f) => f.properties.risk_level === "HIGH").length;
  const fleet = Object.values(trips).filter((t) => t.corridor === corridor);
  const holding = fleet.filter((t) => t.state === "HOLDING").length;
  const delayAvoided = fleet.reduce((sum, t) => sum + t.delay_avoided_min, 0);
  const tonnes = fleet.reduce((sum, t) => sum + t.tonnes, 0);

  return (
    <header className="pointer-events-none absolute inset-x-3 top-3 z-20 flex items-start gap-3">
      <div className={`${panel} pointer-events-auto px-4 py-2`}>
        <div className="text-[11px] font-semibold tracking-[0.18em] text-cyan-300">NER LOGISTICS CONTROL TOWER</div>
        <div className="mt-1 flex items-center gap-2">
          <select
            className="rounded-md border border-white/10 bg-slate-900 px-2 py-1 text-sm text-slate-100"
            value={corridor}
            onChange={(e) => set({ corridor: e.target.value, plan: null })}
          >
            {corridors.map((c) => (
              <option key={c.slug} value={c.slug}>
                {c.name}
              </option>
            ))}
          </select>
          <span
            className={`h-2 w-2 rounded-full ${connected ? "bg-emerald-400" : "animate-pulse bg-rose-500"}`}
            title={connected ? "Live connection" : "Reconnecting…"}
          />
        </div>
      </div>

      <div className={`${panel} pointer-events-auto flex min-w-0 flex-1 items-center justify-center divide-x divide-white/10 overflow-x-auto`}>
        <Kpi label="trucks live" value={fleet.length} hint="Simulated fleet on this corridor" />
        <Kpi label="tonnes moving" value={Math.round(tonnes)} />
        <Kpi label="sections blocked" value={blocked} tone={blocked ? "text-rose-400" : "text-emerald-300"} />
        <Kpi label="restricted" value={restricted} tone={restricted ? "text-amber-300" : "text-slate-100"} />
        <Kpi label="high-risk sections" value={highRisk} tone={highRisk ? "text-rose-300" : "text-slate-100"} />
        <Kpi label="holding (no route)" value={holding} tone={holding ? "text-orange-300" : "text-slate-100"} />
        <Kpi
          label="delay avoided"
          value={delayAvoided ? hm(delayAvoided) : "–"}
          tone="text-cyan-300"
          hint="Time trucks would have lost without live road status: driving to a closure and back, or staying on a detour after the road reopened"
        />
        {access && (
          <Kpi
            label="cut off · longer trip to hospital"
            value={`${access.cut_off.count} · ${access.longer.count}`}
            tone={access.cut_off.count ? "text-rose-300" : access.longer.count ? "text-amber-300" : "text-slate-100"}
            hint={`Villages with no road to a hospital now: ${access.cut_off.count} (${access.cut_off.population.toLocaleString("en-IN")} people). Longer trip: ${access.longer.count} villages, +${access.longer.avg_extra_min} min on average. ${access.settlements} villages and ${access.hospitals} hospitals analysed.`}
          />
        )}
        {lastReroute && <Kpi label="last reroute" value={lastReroute.text} tone="text-cyan-200" />}
      </div>

      <div className={`${panel} pointer-events-auto px-4 py-2 text-right`}>
        <div className="text-lg font-semibold tabular-nums text-slate-100">{clock(simTs ?? new Date().toISOString())}</div>
        <div className="text-[11px] text-slate-400">
          {scenario ? "scenario time" : "simulation time"} {speed ? `· ×${speed}` : ""}
        </div>
        <button
          onClick={onLogin}
          className="mt-1 text-[11px] text-cyan-300 underline-offset-2 hover:underline"
          title={user ? "Signed in as control room" : "Sign in to change road status or run scenarios"}
        >
          {user ? `● ${user}` : "Control-room sign in"}
        </button>
        <button onClick={() => set({ helpOpen: true })} className="ml-2 mt-1 text-[11px] text-slate-400 hover:text-slate-200" title="About this demo (?)">
          About ?
        </button>
      </div>
    </header>
  );
}
