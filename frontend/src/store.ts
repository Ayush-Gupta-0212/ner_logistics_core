import { create } from "zustand";

import { api, currentUser } from "./api";
import type {
  AccessSummary,
  Alert,
  CameraView,
  Corridor,
  Disruption,
  Isochrone,
  RoutePlan,
  ScenarioInfo,
  ScenarioState,
  SectionFeature,
  SectionProps,
  Severity,
  TripFix,
  Vehicle,
} from "./types";

const MAX_ALERTS = 60;
const TRAIL_POINTS = 40;

export type Selection =
  | { kind: "section"; id: number }
  | { kind: "trip"; id: number }
  | { kind: "disruption"; id: number }
  | { kind: "place"; id: number }
  | { kind: "planner" }
  | null;

interface State {
  corridors: Corridor[];
  corridor: string;
  vehicles: Vehicle[];
  sections: SectionFeature[];
  disruptions: Disruption[];
  seq: number;
  connected: boolean;
  trips: Record<number, TripFix>;
  trails: Record<number, [number, number][]>;
  tripRoute: GeoJSON.Geometry | null;
  alerts: Alert[];
  selection: Selection;
  plan: RoutePlan | null;
  scenarios: ScenarioInfo[];
  scenario: ScenarioState | null;
  simTs: string | null;
  speed: number | null;
  user: string | null;
  projector: boolean;
  hudHidden: boolean;
  riskLayer: boolean;
  terrain3d: boolean;
  camera: { view: CameraView; nonce: number } | null;
  lastReroute: { text: string; ts: string } | null;
  helpOpen: boolean;
  access: AccessSummary | null;
  accessLayer: boolean;
  isochrone: Isochrone | null;

  set: (partial: Partial<State>) => void;
  loadInitial: () => Promise<void>;
  refreshSections: () => Promise<void>;
  resync: () => Promise<void>;
  addAlert: (severity: Severity, text: string, extra?: Partial<Alert>) => void;
  updateSection: (id: number, patch: Partial<SectionProps>) => void;
  upsertDisruption: (d: Disruption) => void;
  refreshAccess: () => Promise<void>;
  applyFixes: (fixes: TripFix[]) => void;
  select: (selection: Selection) => void;
  flyTo: (view: CameraView) => void;
}

export const useStore = create<State>((set, get) => ({
  corridors: [],
  corridor: "nh10",
  vehicles: [],
  sections: [],
  disruptions: [],
  seq: 0,
  connected: false,
  trips: {},
  trails: {},
  tripRoute: null,
  alerts: [],
  selection: null,
  plan: null,
  scenarios: [],
  scenario: null,
  simTs: null,
  speed: null,
  user: currentUser(),
  projector: false,
  hudHidden: false,
  riskLayer: true,
  terrain3d: false,
  camera: null,
  lastReroute: null,
  helpOpen: false,
  access: null,
  accessLayer: false,
  isochrone: null,

  set: (partial) => set(partial),

  loadInitial: async () => {
    const [corridors, vehicles, scenarioList] = await Promise.all([
      api.get<Corridor[]>("/api/corridors/"),
      api.get<Vehicle[]>("/api/vehicles/"),
      api.get<{ scenarios: ScenarioInfo[]; active: Record<string, unknown> | null }>("/api/scenarios/"),
    ]);
    set({ corridors, vehicles, scenarios: scenarioList.scenarios });
    const active = scenarioList.active as
      | { name: string; title: string; step: number; steps: string[]; corridor: string; cameras: Record<string, CameraView> }
      | null;
    if (active) {
      set({
        corridor: active.corridor ?? get().corridor,
        scenario: {
          name: active.name,
          title: active.title,
          step: active.step,
          steps: active.steps,
          stepTitle: active.steps[active.step] ?? "",
          narration: "",
          cameras: active.cameras ?? {},
        },
      });
    }
    await get().resync();
  },

  refreshSections: async () => {
    const fc = await api.get<{ seq: number; features: SectionFeature[] }>("/api/network/sections/");
    set({ sections: fc.features });
  },

  resync: async () => {
    const snapshot = await api.get<{ seq: number; trips: TripFix[] }>("/api/snapshot/");
    await get().refreshSections();
    set({ disruptions: await api.get<Disruption[]>("/api/disruptions/").catch(() => get().disruptions) });
    void get().refreshAccess();
    set({ seq: snapshot.seq });
    get().applyFixes(snapshot.trips);
  },

  addAlert: (severity, text, extra = {}) =>
    set((s) => ({
      alerts: [
        { id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`, severity, text, ts: new Date().toISOString(), ...extra },
        ...s.alerts,
      ].slice(0, MAX_ALERTS),
    })),

  updateSection: (id, patch) =>
    set((s) => ({
      sections: s.sections.map((f) => (f.id === id ? { ...f, properties: { ...f.properties, ...patch } } : f)),
    })),

  refreshAccess: async () => {
    const corridor = get().corridor;
    try {
      const access = await api.get<AccessSummary>(`/api/accessibility/?corridor=${corridor}`);
      if (get().corridor === corridor) set({ access });
    } catch {
      // no places loaded for this corridor yet (manage.py load_places): the layer just stays empty
    }
  },

  upsertDisruption: (d) =>
    set((s) => {
      const open = d.status === "REPORTED" || d.status === "VERIFIED";
      const rest = s.disruptions.filter((x) => x.id !== d.id);
      return { disruptions: open ? [d, ...rest] : rest };
    }),

  applyFixes: (fixes) =>
    set((s) => {
      const trips: Record<number, TripFix> = {};
      const trails: Record<number, [number, number][]> = {};
      for (const fix of fixes) {
        trips[fix.trip_id] = fix;
        const trail = s.trails[fix.trip_id] ?? [];
        const last = trail[trail.length - 1];
        const point: [number, number] = [fix.lon, fix.lat];
        trails[fix.trip_id] =
          last && last[0] === point[0] && last[1] === point[1] ? trail : [...trail, point].slice(-TRAIL_POINTS);
      }
      return { trips, trails };
    }),

  select: (selection) => {
    set({ selection, tripRoute: null, isochrone: null });
    if (selection?.kind === "place") {
      const place = get().access?.places.find((p) => p.id === selection.id);
      if (place && place.kind !== "SETTLEMENT") {
        api
          .get<Isochrone>(`/api/accessibility/isochrone/${selection.id}/?minutes=90`)
          .then((iso) => {
            const current = get().selection;
            if (current?.kind === "place" && current.id === selection.id) set({ isochrone: iso });
          })
          .catch(() => undefined);
      }
    }
    if (selection?.kind === "trip") {
      api
        .get<GeoJSON.Geometry>(`/api/fleet/trips/${selection.id}/route/`)
        .then((route) => {
          const current = get().selection;
          if (current?.kind === "trip" && current.id === selection.id) set({ tripRoute: route });
        })
        .catch(() => undefined);
    }
  },

  flyTo: (view) => set((s) => ({ camera: { view, nonce: (s.camera?.nonce ?? 0) + 1 } })),
}));
