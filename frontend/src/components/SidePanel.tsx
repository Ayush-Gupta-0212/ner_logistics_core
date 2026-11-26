import { useEffect, useMemo, useState } from "react";

import { api, ApiError } from "../api";
import { ago, hm, panel } from "../format";
import { useStore } from "../store";
import type { Disruption, RoadStatus, RoutePlan } from "../types";
import { CARGO_COLOR, STATUS_COLOR } from "./MapView";

function Badge({ status }: { status: RoadStatus }) {
  return (
    <span className="rounded px-1.5 py-0.5 text-[11px] font-semibold text-slate-950" style={{ background: STATUS_COLOR[status] }}>
      {status}
    </span>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-3 py-1 text-[13px]">
      <span className="text-slate-400">{label}</span>
      <span className="text-right text-slate-100">{children}</span>
    </div>
  );
}

function SectionDetail({ id, onLogin }: { id: number; onLogin: () => void }) {
  const feature = useStore((s) => s.sections.find((f) => f.id === id));
  const user = useStore((s) => s.user);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!feature) return null;
  const p = feature.properties;

  const change = async (body: Record<string, unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/api/network/sections/${id}/status/`, { reason, ...body });
      setReason("");
    } catch (e) {
      setError(e instanceof ApiError && e.status === 403 ? "Control-room sign-in required" : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <div className="text-[11px] uppercase tracking-wider text-slate-500">
        {p.route_ref} · {p.role === "MAIN" ? "main route" : "alternate"} · section
      </div>
      <h3 className="mt-0.5 text-lg font-semibold text-slate-50">{p.name}</h3>
      <div className="mt-2 flex items-center gap-2">
        <Badge status={p.status} />
        {p.status === "RESTRICTED" && (
          <span className="text-xs text-amber-200">{p.one_lane ? "one lane, alternating" : p.max_weight_t ? `max ${p.max_weight_t} t` : ""}</span>
        )}
      </div>
      {p.reason && <p className="mt-1 text-[13px] text-slate-300">{p.reason}</p>}
      {p.captured_at && <p className="text-[11px] text-slate-500">reported {ago(p.captured_at)} · {p.source?.toLowerCase().replace("_", " ")}</p>}

      <div className="mt-3 border-t border-white/10 pt-2">
        <Row label="Chainage">{p.chainage_from_km.toFixed(1)} – {p.chainage_to_km.toFixed(1)} km</Row>
        <Row label="Length">{p.length_km.toFixed(1)} km</Row>
      </div>

      <div className="mt-3 rounded-lg border border-white/10 bg-white/5 p-2.5">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-300">Disruption risk</span>
          <span className={`text-sm font-semibold ${p.risk_level === "HIGH" ? "text-rose-300" : p.risk_level === "MEDIUM" ? "text-amber-300" : "text-emerald-300"}`}>
            {p.risk_level ?? "–"} {p.risk_score != null && `· ${p.risk_score.toFixed(2)}`}
          </span>
        </div>
        {p.risk_score != null && (
          <div className="mt-1.5 h-1.5 overflow-hidden rounded bg-slate-800">
            <div className="h-full rounded" style={{ width: `${p.risk_score * 100}%`, background: p.risk_score >= 0.7 ? "#e11d48" : p.risk_score >= 0.3 ? "#f59e0b" : "#10b981" }} />
          </div>
        )}
        <ul className="mt-1.5 list-disc pl-4 text-[12px] text-slate-300">
          {p.risk_factors.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
        <p className="mt-1 text-[10px] text-slate-500">
          {p.risk_model?.startsWith("v1")
            ? `Trained model (${p.risk_model}): score = riskier than this share of monsoon days on record. Advisory only: it never closes a road.`
            : "Advisory only (risk v0 heuristic): it never closes a road by itself."}
        </p>
      </div>

      <div className="mt-3">
        <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-slate-300">Control room</div>
        {user ? (
          <>
            <input
              className="mb-2 w-full rounded-md border border-white/10 bg-slate-900 px-2 py-1 text-[13px] text-slate-100 placeholder:text-slate-500"
              placeholder="Reason (e.g. landslide, debris cleared)"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
            <div className="grid grid-cols-2 gap-1.5">
              <button disabled={busy} onClick={() => change({ status: "BLOCKED" })} className="rounded-md bg-rose-600 px-2 py-1.5 text-[13px] font-semibold text-white hover:bg-rose-500 disabled:opacity-50">Block</button>
              <button disabled={busy} onClick={() => change({ status: "OPEN" })} className="rounded-md bg-teal-600 px-2 py-1.5 text-[13px] font-semibold text-white hover:bg-teal-500 disabled:opacity-50">Open</button>
              <button disabled={busy} onClick={() => change({ status: "RESTRICTED", one_lane: true })} className="rounded-md bg-amber-500 px-2 py-1.5 text-[13px] font-semibold text-slate-950 hover:bg-amber-400 disabled:opacity-50">One lane</button>
              <button disabled={busy} onClick={() => change({ status: "RESTRICTED", max_weight_t: 10 })} className="rounded-md bg-amber-500 px-2 py-1.5 text-[13px] font-semibold text-slate-950 hover:bg-amber-400 disabled:opacity-50">Limit 10 t</button>
            </div>
            {error && <p className="mt-1 text-xs text-rose-300">{error}</p>}
          </>
        ) : (
          <button onClick={onLogin} className="text-[13px] text-cyan-300 hover:underline">Sign in to change this section's status</button>
        )}
      </div>
    </div>
  );
}

const DISRUPTION_TONE: Record<string, string> = {
  REPORTED: "bg-amber-500 text-slate-950",
  VERIFIED: "bg-rose-600 text-white",
  CLEARED: "bg-teal-500 text-slate-950",
  DISMISSED: "bg-slate-600 text-white",
};

function DisruptionDetail({ id, onLogin }: { id: number; onLogin: () => void }) {
  const d = useStore((s) => s.disruptions.find((x) => x.id === id));
  const user = useStore((s) => s.user);
  const upsert = useStore((s) => s.upsertDisruption);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!d) return <p className="text-sm text-slate-400">This disruption has been closed.</p>;

  const act = async (action: string, body: Record<string, unknown> = {}) => {
    setBusy(true);
    setError(null);
    try {
      upsert(await api.post<Disruption>(`/api/disruptions/${id}/${action}/`, body));
    } catch (e) {
      setError(e instanceof ApiError && e.status === 403 ? "Control-room sign-in required" : String(e));
    } finally {
      setBusy(false);
    }
  };
  const pct = Math.round(d.confidence * 100);
  const btn = "rounded-md px-2 py-1.5 text-[13px] font-semibold disabled:opacity-50";

  return (
    <div>
      <div className="text-[11px] uppercase tracking-wider text-slate-500">{d.route_ref} · field reports · disruption #{d.id}</div>
      <h3 className="mt-0.5 text-lg font-semibold text-slate-50">{d.type_label} · {d.section_name}</h3>
      <div className="mt-2 flex items-center gap-2">
        <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${DISRUPTION_TONE[d.status]}`}>{d.status}</span>
        <span className="text-xs text-slate-300">
          {d.status === "VERIFIED"
            ? d.verified_via === "CORROBORATION" ? `corroborated by ${d.reporters} independent reports` : "verified by the control room"
            : "not verified: road status unchanged"}
        </span>
      </div>

      <div className="mt-3 rounded-lg border border-white/10 bg-white/5 p-2.5">
        <div className="flex justify-between text-xs">
          <span className="font-semibold uppercase tracking-wider text-slate-300">Confidence</span>
          <span className="font-semibold text-slate-100">{pct}% · {d.reporters} reporter{d.reporters === 1 ? "" : "s"}</span>
        </div>
        <div className="relative mt-1.5 h-1.5 rounded bg-slate-800">
          <div className="h-full rounded" style={{ width: `${pct}%`, background: d.confidence >= d.auto_verify_at ? "#ef4444" : "#f59e0b" }} />
          <div className="absolute -top-1 h-3.5 w-0.5 bg-white/70" style={{ left: `${d.auto_verify_at * 100}%` }} title="Auto-verify line" />
        </div>
        <p className="mt-1.5 text-[11px] text-slate-400">
          Two independent officers (or the control room) are needed to close a road. Officers count more than drivers; a photo
          that passes its checks adds a little.
        </p>
        {d.clear_reports > 0 && <p className="mt-1 text-[12px] text-teal-300">{d.clear_reports} field report(s) say the road is clear again.</p>}
      </div>

      <div className="mt-3">
        <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-slate-300">Reports ({d.reports.length})</div>
        <ul className="space-y-2">
          {d.reports.map((r) => (
            <li key={r.id} className="rounded-lg border border-white/10 p-2 text-[12px]">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-slate-100">{r.reporter}</span>
                <span className="text-slate-500">{ago(r.captured_at)}</span>
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-slate-300">
                <span className={`rounded px-1 text-[10px] font-semibold ${r.impact === "BLOCKED" ? "bg-rose-600 text-white" : r.impact === "ONE_LANE" ? "bg-amber-500 text-slate-950" : "bg-teal-500 text-slate-950"}`}>
                  {r.impact === "ONE_LANE" ? "ONE LANE" : r.impact === "OPEN" ? "CLEAR" : "BLOCKED"}
                </span>
                {r.simulated && <span className="rounded bg-violet-500/20 px-1 text-[10px] text-violet-200">SIMULATED</span>}
                {r.clock_suspect && <span className="rounded bg-amber-500/20 px-1 text-[10px] text-amber-200">device clock corrected</span>}
                {r.accuracy_m != null && <span className="text-slate-500">GPS ±{Math.round(r.accuracy_m)} m</span>}
              </div>
              {r.note && <p className="mt-1 text-slate-200">“{r.note}”</p>}
              {r.photo_url && (
                <a href={r.photo_url} target="_blank" rel="noreferrer" className="mt-1.5 block">
                  <img src={r.photo_url} alt={`Photo from ${r.reporter}`} className="h-28 w-full rounded object-cover" />
                </a>
              )}
              {r.photo_url && (
                <div className={`mt-1 text-[11px] ${r.photo_checks.ok ? "text-teal-300" : "text-amber-300"}`}>
                  {r.photo_checks.ok ? "Photo checks passed" : `Photo: ${(r.photo_checks.warnings ?? []).join("; ")}`}
                  {r.photo_checks.no_exif_time ? " (no camera time in the file)" : ""}
                </div>
              )}
            </li>
          ))}
        </ul>
      </div>

      <div className="mt-3">
        <div className="mb-1 text-xs font-semibold uppercase tracking-wider text-slate-300">Control room</div>
        {user ? (
          <div className="grid grid-cols-2 gap-1.5">
            {d.status === "REPORTED" && (
              <>
                <button disabled={busy} onClick={() => act("verify", { impact: "BLOCKED" })} className={`${btn} bg-rose-600 text-white hover:bg-rose-500`}>Verify: block</button>
                <button disabled={busy} onClick={() => act("verify", { impact: "ONE_LANE" })} className={`${btn} bg-amber-500 text-slate-950 hover:bg-amber-400`}>Verify: one lane</button>
              </>
            )}
            {d.status === "VERIFIED" && (
              <button disabled={busy} onClick={() => act("clear")} className={`${btn} bg-teal-600 text-white hover:bg-teal-500`}>Mark cleared</button>
            )}
            <button disabled={busy} onClick={() => act("dismiss")} className={`${btn} border border-white/15 text-slate-200 hover:bg-white/5`}>Dismiss</button>
          </div>
        ) : (
          <button onClick={onLogin} className="text-[13px] text-cyan-300 hover:underline">Sign in to verify or clear</button>
        )}
        {error && <p className="mt-1 text-xs text-rose-300">{error}</p>}
      </div>
    </div>
  );
}

const ACCESS_TONE: Record<string, string> = {
  OK: "bg-teal-500 text-slate-950",
  LONGER: "bg-amber-500 text-slate-950",
  CUT_OFF: "bg-rose-600 text-white",
  NO_ACCESS: "bg-slate-600 text-white",
};

function PlaceDetail({ id }: { id: number }) {
  const place = useStore((s) => s.access?.places.find((p) => p.id === id));
  const iso = useStore((s) => s.isochrone);
  if (!place) return <p className="text-sm text-slate-400">No longer in the accessibility data.</p>;
  const minutes = (m: number | null) => (m == null ? "no road" : hm(m));
  if (place.kind === "SETTLEMENT") {
    return (
      <div>
        <div className="text-[11px] uppercase tracking-wider text-slate-500">{place.place_type} · OpenStreetMap</div>
        <h3 className="mt-0.5 text-lg font-semibold text-slate-50">{place.name}</h3>
        <div className="mt-2 flex items-center gap-2">
          <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${ACCESS_TONE[place.status]}`}>{place.status.replace("_", " ")}</span>
          <span className="text-xs text-slate-300">{place.population.toLocaleString("en-IN")} people{place.estimated ? " (typical for its size)" : ""}</span>
        </div>
        <div className="mt-3 border-t border-white/10 pt-2">
          <Row label="To the nearest hospital, normally">{minutes(place.before_min)}</Row>
          <Row label="Now">
            <span className={place.status === "CUT_OFF" ? "text-rose-300" : place.status === "LONGER" ? "text-amber-300" : ""}>{minutes(place.now_min)}</span>
          </Row>
        </div>
        <p className="mt-2 text-[11px] text-slate-500">Drive time for an ambulance-sized vehicle under current road status.</p>
      </div>
    );
  }
  return (
    <div>
      <div className="text-[11px] uppercase tracking-wider text-slate-500">{place.place_type} · OpenStreetMap</div>
      <h3 className="mt-0.5 text-lg font-semibold text-slate-50">{place.name}</h3>
      <div className="mt-3 rounded-lg border border-white/10 bg-white/5 p-2.5 text-[13px]">
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-300">Reachable within {iso?.minutes ?? 90} min</div>
        {iso ? (
          <>
            <Row label="Normal network (dashed)">{iso.before.settlements} villages · {iso.before.population.toLocaleString("en-IN")} people</Row>
            <Row label="Now (cyan)">{iso.now.settlements} villages · {iso.now.population.toLocaleString("en-IN")} people</Row>
            {iso.now.population < iso.before.population && (
              <p className="mt-1 text-[12px] text-amber-300">
                {(iso.before.population - iso.now.population).toLocaleString("en-IN")} people fell outside this facility's reach.
              </p>
            )}
          </>
        ) : (
          <p className="mt-1 text-slate-400">Computing…</p>
        )}
      </div>
    </div>
  );
}

function TripDetail({ id }: { id: number }) {
  const t = useStore((s) => s.trips[id]);
  if (!t) return <p className="text-sm text-slate-400">This truck has arrived or left the corridor.</p>;
  return (
    <div>
      <div className="flex items-center gap-2 text-[11px] uppercase tracking-wider text-slate-500">
        Truck <span className="rounded bg-violet-500/20 px-1.5 text-violet-200">SIMULATED</span>
      </div>
      <h3 className="mt-0.5 text-lg font-semibold text-slate-50">{t.label}</h3>
      <div className="mt-1 flex items-center gap-2 text-[13px]">
        <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: CARGO_COLOR[t.cargo] ?? "#e2e8f0" }} />
        <span className="text-slate-200">{t.cargo} · {t.tonnes} t</span>
        <span className="text-slate-500">· {t.vehicle.replace("_", " ").toLowerCase()}</span>
      </div>
      <div className="mt-3 border-t border-white/10 pt-2">
        <Row label="Trip">{t.origin} → {t.destination}</Row>
        <Row label="State">
          <span className={t.state === "HOLDING" ? "text-orange-300" : t.state === "REROUTED" ? "text-amber-300" : "text-emerald-300"}>{t.state.replace("_", " ")}</span>
        </Row>
        <Row label="ETA">{t.state === "HOLDING" ? "waiting for a road to open" : hm(t.eta_min)}</Row>
        <Row label="Speed">{t.speed_kmh} km/h</Row>
        <Row label="Progress">{Math.round(t.progress * 100)}%</Row>
        <Row label="Reroutes">{t.reroutes}</Row>
        {t.delay_avoided_min > 0 && <Row label="Delay avoided">{hm(t.delay_avoided_min)}</Row>}
        <Row label="Signal">{t.online ? "online" : <span className="text-slate-400">no signal ({t.dead_zone}); last fix shown</span>}</Row>
      </div>
      {t.state === "HOLDING" && (
        <p className="mt-2 rounded-md bg-orange-500/10 p-2 text-[12px] text-orange-200">
          {t.hold_reason}
          {t.staging_point && <> Nearest staging point: {t.staging_point.near}, {t.staging_point.km_from_destination} km from the destination.</>}
        </p>
      )}
    </div>
  );
}

function RoutePlanner() {
  const corridors = useStore((s) => s.corridors);
  const corridor = useStore((s) => s.corridor);
  const vehicles = useStore((s) => s.vehicles);
  const plan = useStore((s) => s.plan);
  const set = useStore((s) => s.set);
  const landmarks = useMemo(() => corridors.find((c) => c.slug === corridor)?.landmarks ?? [], [corridors, corridor]);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [vehicle, setVehicle] = useState("TRUCK_16T");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (landmarks.length) {
      setFrom(landmarks[0].name);
      setTo(landmarks[landmarks.length > 7 ? 7 : landmarks.length - 1].name);
    }
  }, [landmarks]);

  const run = async () => {
    const a = landmarks.find((l) => l.name === from);
    const b = landmarks.find((l) => l.name === to);
    if (!a || !b) return;
    setBusy(true);
    setError(null);
    try {
      const result = await api.get<RoutePlan>(
        `/api/routes/?corridor=${corridor}&from=${a.lon},${a.lat}&to=${b.lon},${b.lat}&vehicle=${vehicle}&alternatives=3`,
      );
      set({ plan: result });
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };

  const select = "w-full rounded-md border border-white/10 bg-slate-900 px-2 py-1 text-[13px] text-slate-100";
  return (
    <div>
      <h3 className="text-lg font-semibold text-slate-50">Route planner</h3>
      <p className="text-[12px] text-slate-400">Uses live road status, bridge limits and the vehicle's weight.</p>
      <div className="mt-2 space-y-1.5">
        <select className={select} value={from} onChange={(e) => setFrom(e.target.value)}>
          {landmarks.map((l) => <option key={l.name}>{l.name}</option>)}
        </select>
        <select className={select} value={to} onChange={(e) => setTo(e.target.value)}>
          {landmarks.map((l) => <option key={l.name}>{l.name}</option>)}
        </select>
        <select className={select} value={vehicle} onChange={(e) => setVehicle(e.target.value)}>
          {vehicles.map((v) => <option key={v.key} value={v.key}>{v.label}</option>)}
        </select>
        <div className="flex gap-1.5">
          <button onClick={run} disabled={busy} className="flex-1 rounded-md bg-cyan-500 px-2 py-1.5 text-[13px] font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50">
            {busy ? "Planning…" : "Plan route"}
          </button>
          {plan && <button onClick={() => set({ plan: null })} className="rounded-md border border-white/10 px-2 text-[13px] text-slate-300">Clear</button>}
        </div>
        {error && <p className="text-xs text-rose-300">{error}</p>}
      </div>

      {plan && (
        <div className="mt-3 space-y-2">
          <div className="text-[11px] text-slate-500">computed in {Math.round(plan.compute_ms)} ms</div>
          {plan.status !== "OK" && (
            <div className="rounded-md bg-orange-500/10 p-2 text-[13px] text-orange-200">
              <b>{plan.status === "ISOLATED" ? "Cut off." : "Not found."}</b> {plan.message}
              {plan.staging_point && <> Wait near {plan.staging_point.near} ({plan.staging_point.km_from_destination} km short).</>}
              {plan.blocked_sections.length > 0 && <div className="mt-1 text-[11px] text-orange-300">Blocked: {plan.blocked_sections.join(", ")}</div>}
            </div>
          )}
          {plan.routes.map((r) => (
            <div key={r.rank} className={`rounded-lg border p-2 ${r.rank === 1 ? "border-cyan-400/50 bg-cyan-400/5" : "border-white/10"}`}>
              <div className="flex justify-between text-[13px]">
                <span className="font-semibold text-slate-100">{r.rank === 1 ? "Best route" : `Alternative ${r.rank - 1}`}</span>
                <span className="tabular-nums text-slate-200">{hm(r.eta_min)} · {r.distance_km.toFixed(0)} km</span>
              </div>
              <div className="mt-0.5 text-[11px] text-slate-400">via {Object.keys(r.refs).slice(0, 3).join(", ") || "local roads"}</div>
              <div className="mt-1 flex flex-wrap gap-1">
                {r.segments.map((s) => (
                  <span key={s.section_id} className="rounded px-1 text-[10px] text-slate-950" style={{ background: STATUS_COLOR[s.status] }} title={`${s.name}: ${s.status}`}>
                    {s.name.split(" – ")[0]}
                  </span>
                ))}
              </div>
              {r.warnings.map((w) => <div key={w} className="mt-1 text-[11px] text-amber-300">⚠ {w}</div>)}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function SidePanel({ onLogin }: { onLogin: () => void }) {
  const selection = useStore((s) => s.selection);
  const select = useStore((s) => s.select);
  const tab = selection?.kind ?? "planner";

  return (
    <aside className={`${panel} pointer-events-auto absolute right-3 top-[104px] bottom-24 z-10 flex w-72 flex-col xl:w-[22rem]`}>
      <div className="flex border-b border-white/10 text-[12px]">
        {(["planner", "section", "trip", "disruption", "place"] as const).map((k) => (
          <button
            key={k}
            onClick={() => k === "planner" && select({ kind: "planner" })}
            className={`flex-1 px-2 py-2 capitalize ${tab === k ? "border-b-2 border-cyan-400 text-cyan-200" : "text-slate-400"} ${k !== "planner" && tab !== k ? "cursor-default opacity-50" : ""}`}
          >
            {k === "planner" ? "plan" : k === "trip" ? "truck" : k === "disruption" ? "incident" : k}
          </button>
        ))}
      </div>
      <div className="flex-1 overflow-y-auto p-3">
        {selection?.kind === "section" && <SectionDetail id={selection.id} onLogin={onLogin} />}
        {selection?.kind === "trip" && <TripDetail id={selection.id} />}
        {selection?.kind === "disruption" && <DisruptionDetail id={selection.id} onLogin={onLogin} />}
        {selection?.kind === "place" && <PlaceDetail id={selection.id} />}
        {(!selection || selection.kind === "planner") && <RoutePlanner />}
      </div>
    </aside>
  );
}
