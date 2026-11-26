import { useState } from "react";

import { api, ApiError } from "../api";
import { panel } from "../format";
import { useStore } from "../store";
import { CARGO_COLOR, STATUS_COLOR } from "./MapView";

export async function scenarioAction(name: string, action: "start" | "step" | "reset") {
  const store = useStore.getState();
  try {
    await api.post(`/api/scenarios/${name}/${action}/`);
    if (action === "reset") store.set({ scenario: null, plan: null, lastReroute: null, selection: null });
  } catch (e) {
    store.addAlert("WARNING", e instanceof ApiError && e.status === 403 ? "Sign in as control room to run scenarios" : `Scenario ${action} failed: ${e}`);
  }
}

export async function setSpeed(speed: number) {
  try {
    await api.post("/api/fleet/speed/", { speed });
  } catch {
    useStore.getState().addAlert("WARNING", "Sign in as control room to change the simulation speed");
  }
}

function Legend() {
  return (
    <div className="hidden items-center gap-3 text-[11px] text-slate-400 xl:flex">
      {(["OPEN", "RESTRICTED", "BLOCKED"] as const).map((s) => (
        <span key={s} className="flex items-center gap-1">
          <span className="inline-block h-1.5 w-5 rounded" style={{ background: STATUS_COLOR[s] }} />
          {s.toLowerCase()}
        </span>
      ))}
      <span className="mx-1 h-4 w-px bg-white/10" />
      {Object.entries(CARGO_COLOR).map(([cargo, color]) => (
        <span key={cargo} className="flex items-center gap-1">
          <span className="inline-block h-2 w-2 rotate-45" style={{ background: color }} />
          {cargo}
        </span>
      ))}
    </div>
  );
}

export default function ScenarioBar({ onLogin }: { onLogin: () => void }) {
  const scenarios = useStore((s) => s.scenarios);
  const scenario = useStore((s) => s.scenario);
  const user = useStore((s) => s.user);
  const speed = useStore((s) => s.speed);
  const [choice, setChoice] = useState<string>("");
  const name = choice || scenarios[0]?.name || "";
  const atEnd = scenario ? scenario.step >= scenario.steps.length - 1 : false;

  return (
    <footer className={`${panel} pointer-events-auto absolute inset-x-3 bottom-3 z-20 flex items-center gap-3 px-3 py-2`}>
      {scenario ? (
        <>
          <span className="rounded bg-violet-500/20 px-2 py-0.5 text-[10px] font-semibold tracking-wider text-violet-200">
            SCENARIO · SIMULATED DATA
          </span>
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm text-slate-100">
              <span className="text-slate-400">{scenario.title} · step {scenario.step + 1}/{scenario.steps.length}:</span>{" "}
              <b>{scenario.stepTitle}</b>
            </div>
            {scenario.narration && <div className="truncate text-[12px] text-slate-400">{scenario.narration}</div>}
          </div>
          <div className="flex items-center gap-1">
            {[30, 60, 120].map((s) => (
              <button
                key={s}
                onClick={() => setSpeed(s)}
                className={`rounded px-1.5 py-0.5 text-[11px] ${speed === s ? "bg-white/15 text-white" : "text-slate-400 hover:text-white"}`}
              >
                ×{s}
              </button>
            ))}
          </div>
          <button
            onClick={() => scenarioAction(scenario.name, "step")}
            disabled={atEnd}
            className="rounded-md bg-cyan-500 px-3 py-1.5 text-[13px] font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-40"
            title="Next step (N)"
          >
            Next ▸ <span className="opacity-60">N</span>
          </button>
          <button
            onClick={() => scenarioAction(scenario.name, "reset")}
            className="rounded-md border border-white/15 px-3 py-1.5 text-[13px] text-slate-200 hover:bg-white/10"
            title="Reset (R)"
          >
            Reset <span className="opacity-60">R</span>
          </button>
        </>
      ) : (
        <>
          <span className="text-[12px] text-slate-400">Demo scenario</span>
          <select
            className="rounded-md border border-white/10 bg-slate-900 px-2 py-1 text-[13px] text-slate-100"
            value={name}
            onChange={(e) => setChoice(e.target.value)}
          >
            {scenarios.map((s) => (
              <option key={s.name} value={s.name}>
                {s.title} ({s.steps.length} steps, {s.trucks} trucks)
              </option>
            ))}
          </select>
          {user ? (
            <button
              onClick={() => name && scenarioAction(name, "start")}
              className="rounded-md bg-cyan-500 px-3 py-1.5 text-[13px] font-semibold text-slate-950 hover:bg-cyan-400"
            >
              Start
            </button>
          ) : (
            <button onClick={onLogin} className="text-[13px] text-cyan-300 hover:underline">
              Sign in to run it
            </button>
          )}
          <div className="flex-1" />
          <Legend />
        </>
      )}
    </footer>
  );
}
