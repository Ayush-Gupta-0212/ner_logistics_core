// WebSocket client for /ws/control-tower/ (docs/contracts/ws-events.md): snapshot first, then deltas by seq.

import { hm } from "./format";
import { useStore } from "./store";
import type { CameraView, Disruption, Envelope, RiskLevel, SectionProps, Severity, TripFix } from "./types";

let socket: WebSocket | null = null;
let retry = 0;
let resyncing = false;

const statusSeverity: Record<string, Severity> = { BLOCKED: "CRITICAL", RESTRICTED: "WARNING", OPEN: "INFO" };

// Who is cut off from a hospital depends on road status: recompute shortly after status changes settle.
let accessTimer: number | undefined;
function refreshAccessSoon() {
  window.clearTimeout(accessTimer);
  accessTimer = window.setTimeout(() => void useStore.getState().refreshAccess(), 600);
}

async function resync() {
  if (resyncing) return;
  resyncing = true;
  try {
    await useStore.getState().resync();
  } finally {
    resyncing = false;
  }
}

function handle(msg: Envelope<any>) {
  const store = useStore.getState();
  if (msg.seq != null) {
    // A gap means we missed something: reload the snapshot and carry on from there.
    if (store.seq && msg.seq > store.seq + 1 && !resyncing) void resync();
    if (msg.seq > store.seq) store.set({ seq: msg.seq });
  }
  if (msg.sim_ts) store.set({ simTs: msg.sim_ts });
  const p = msg.payload;

  switch (msg.type) {
    case "section.status_changed": {
      const patch: Partial<SectionProps> = {
        status: p.status,
        max_weight_t: p.max_weight_t,
        one_lane: p.one_lane,
        reason: p.reason,
        source: p.source,
        captured_at: p.captured_at,
      };
      store.updateSection(p.section_id, patch);
      refreshAccessSoon();
      const what =
        p.status === "RESTRICTED"
          ? p.one_lane
            ? "one lane only"
            : p.max_weight_t
              ? `max ${p.max_weight_t} t`
              : "restricted"
          : p.status.toLowerCase();
      store.addAlert(statusSeverity[p.status] ?? "INFO", `${p.name}: ${what}${p.reason ? ` (${p.reason})` : ""}`, {
        sectionId: p.section_id,
      });
      break;
    }
    case "risk.updated": {
      const before = new Map(store.sections.map((f) => [f.id, f.properties.risk_level]));
      let newlyHigh = 0;
      for (const r of p.sections as { section_id: number; score: number; level: RiskLevel; factors: string[] }[]) {
        if (r.level === "HIGH" && before.get(r.section_id) !== "HIGH") newlyHigh += 1;
        store.updateSection(r.section_id, { risk_score: r.score, risk_level: r.level, risk_factors: r.factors, risk_model: p.model_version });
      }
      if (newlyHigh) store.addAlert("WARNING", `Risk model: ${newlyHigh} section(s) now HIGH disruption risk`);
      break;
    }
    case "trip.positions":
      store.applyFixes(p.fixes as TripFix[]);
      store.set({ speed: p.speed });
      break;
    case "trip.rerouted": {
      const delta = p.delta_min >= 0 ? `+${Math.round(p.delta_min)}` : `−${Math.abs(Math.round(p.delta_min))}`;
      const text =
        p.kind === "resumed"
          ? `${p.label} resumed: a road is open again (ETA ${hm(p.eta_min)})`
          : p.kind === "faster"
            ? `${p.label} back on a faster road${p.reason ? ` via ${p.reason}` : ""} (${delta} min)`
            : `${p.label} rerouted (${delta} min) around ${p.reason || "a closed road"}`;
      store.addAlert("INFO", text, { tripIds: [p.trip_id] });
      const sel = store.selection;
      if (sel?.kind === "trip" && sel.id === p.trip_id) store.set({ tripRoute: p.route });
      break;
    }
    case "disruption.opened":
    case "disruption.updated":
    case "disruption.verified":
    case "disruption.cleared":
    case "disruption.dismissed": {
      const d = p as Disruption;
      store.upsertDisruption(d);
      const where = `${d.route_ref} ${d.section_name}`;
      const n = d.reports.filter((r) => r.impact !== "OPEN" && !r.superseded).length;
      const conf = `confidence ${Math.round(d.confidence * 100)}%`;
      const text =
        msg.type === "disruption.opened"
          ? `Field report: ${d.type_label.toLowerCase()} on ${where} (unverified, ${conf})`
          : msg.type === "disruption.updated"
            ? `${where}: ${n} report${n === 1 ? "" : "s"} now, ${conf}${d.clear_reports ? `; ${d.clear_reports} say the road is clear` : ""}`
            : msg.type === "disruption.verified"
              ? `${where} ${d.impact === "BLOCKED" ? "BLOCKED" : "one lane"}: ${d.type_label.toLowerCase()} verified ${d.verified_via === "CORROBORATION" ? `by ${d.reporters} independent reports` : "by the control room"}`
              : msg.type === "disruption.cleared"
                ? `${where}: disruption cleared`
                : `${where}: report dismissed by the control room`;
      const severity: Severity = msg.type === "disruption.verified" ? "CRITICAL" : msg.type === "disruption.opened" ? "WARNING" : "INFO";
      store.addAlert(severity, text, { disruptionId: d.id });
      break;
    }
    case "incident.reported":
      store.addAlert(
        "INFO",
        p.superseded
          ? `Late field report on ${p.section_name}: newer information already exists, kept for the record`
          : p.section_id
            ? `Field report on ${p.section_name}: ${String(p.type).toLowerCase().replace("_", " ")}`
            : `Field report ${p.snap_distance_m ? `${(p.snap_distance_m / 1000).toFixed(1)} km` : "far"} from any corridor road: recorded only`,
      );
      break;
    case "trip.stranded":
      store.addAlert("WARNING", `${p.label} holding: no open road${p.staging_point ? ` (wait near ${p.staging_point.near})` : ""}`, {
        tripIds: [p.trip_id],
      });
      break;
    case "alert.raised":
      store.addAlert(p.severity as Severity, p.text, { tripIds: p.trip_ids, sectionId: p.section_id });
      if (typeof p.text === "string" && p.text.startsWith("Rerouted")) {
        store.set({ lastReroute: { text: p.kpi ?? p.text.replace("Rerouted ", ""), ts: new Date().toISOString() } });
      }
      break;
    case "scenario.tick":
      if (p.active) {
        const current = store.scenario;
        store.set({
          scenario: {
            name: p.scenario,
            title: p.title ?? current?.title ?? p.scenario,
            step: p.step,
            steps: p.steps ?? store.scenarios.find((s) => s.name === p.scenario)?.steps ?? [],
            stepTitle: p.step_title,
            narration: p.narration ?? "",
            cameras: p.cameras ?? current?.cameras ?? {},
          },
        });
      } else {
        store.set({ scenario: null, lastReroute: null, plan: null });
      }
      break;
    case "scenario.camera":
      if (p.view) store.flyTo(p.view as CameraView);
      break;
    case "network.refresh":
      void store.resync();
      break;
  }
}

export function connectRealtime() {
  if (socket && socket.readyState <= 1) return;
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  socket = new WebSocket(`${scheme}://${location.host}/ws/control-tower/`);
  socket.onopen = () => {
    retry = 0;
    useStore.getState().set({ connected: true });
    void resync(); // anything that happened while we were away
  };
  socket.onmessage = (event) => handle(JSON.parse(event.data));
  socket.onclose = () => {
    useStore.getState().set({ connected: false });
    const delay = Math.min(10_000, 500 * 2 ** retry++);
    setTimeout(connectRealtime, delay);
  };
  socket.onerror = () => socket?.close();
}
