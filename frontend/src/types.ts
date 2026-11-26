export type RoadStatus = "OPEN" | "RESTRICTED" | "BLOCKED";
export type RiskLevel = "LOW" | "MEDIUM" | "HIGH";
export type LngLat = [number, number];

export interface Landmark {
  name: string;
  lon: number;
  lat: number;
  route: string;
}

export interface Corridor {
  slug: string;
  name: string;
  extent: [number, number, number, number] | null;
  sections: number;
  total_length_km: number | null;
  landmarks: Landmark[];
}

export interface SectionProps {
  id: number;
  slug: string;
  name: string;
  route: string;
  route_ref: string;
  role: "MAIN" | "ALTERNATE";
  seq: number;
  chainage_from_km: number;
  chainage_to_km: number;
  length_km: number;
  corridor: string;
  status: RoadStatus;
  max_weight_t: number | null;
  one_lane: boolean;
  reason: string;
  source: string | null;
  captured_at: string | null;
  risk_score: number | null;
  risk_level: RiskLevel | null;
  risk_factors: string[];
  risk_model?: string | null;
}

export interface SectionFeature {
  type: "Feature";
  id: number;
  geometry: GeoJSON.MultiLineString;
  properties: SectionProps;
}

export interface TripFix {
  trip_id: number;
  label: string;
  corridor: string;
  vehicle: string;
  cargo: string;
  tonnes: number;
  origin: string;
  destination: string;
  lon: number;
  lat: number;
  heading: number;
  state: "PLANNED" | "EN_ROUTE" | "REROUTED" | "HOLDING" | "ARRIVED";
  online: boolean;
  dead_zone: string | null;
  last_fix: { lon: number; lat: number; ts: string } | null;
  flushed: number;
  speed_kmh: number;
  progress: number;
  eta_min: number;
  section_id: number | null;
  reroutes: number;
  delay_avoided_min: number;
  hold_reason: string;
  staging_point: StagingPoint | null;
  simulated: boolean;
}

export interface StagingPoint {
  lon: number;
  lat: number;
  km_from_destination: number;
  near: string;
}

export interface RouteSegment {
  section_id: number;
  slug: string;
  name: string;
  route_ref: string;
  status: RoadStatus;
  distance_km: number;
}

export interface PlannedRoute {
  rank: number;
  distance_km: number;
  eta_min: number;
  geometry: GeoJSON.LineString | GeoJSON.MultiLineString;
  segments: RouteSegment[];
  refs: Record<string, number>;
  warnings: string[];
}

export interface RoutePlan {
  status: "OK" | "ISOLATED" | "NOT_FOUND";
  corridor: string;
  vehicle: string;
  routes: PlannedRoute[];
  compute_ms: number;
  staging_point: StagingPoint | null;
  blocked_sections: string[];
  message: string;
}

export interface Vehicle {
  key: string;
  label: string;
  weight_t: number;
}

export type Severity = "INFO" | "WARNING" | "CRITICAL";

export interface Alert {
  id: string;
  severity: Severity;
  text: string;
  ts: string;
  sectionId?: number;
  tripIds?: number[];
  disruptionId?: number;
}

export interface CameraView {
  center: LngLat;
  zoom: number;
  pitch?: number;
  bearing?: number;
}

export interface ScenarioInfo {
  name: string;
  title: string;
  corridor: string;
  description: string;
  steps: string[];
  trucks: number;
}

export interface ScenarioState {
  name: string;
  title: string;
  step: number;
  steps: string[];
  stepTitle: string;
  narration: string;
  cameras: Record<string, CameraView>;
}

export interface Envelope<T = Record<string, unknown>> {
  v: number;
  type: string;
  seq: number | null;
  ts: string | null;
  sim_ts: string | null;
  payload: T;
}

export interface FieldReport {
  id: number;
  client_uuid: string;
  type: string;
  impact: "BLOCKED" | "ONE_LANE" | "OPEN";
  note: string;
  lon: number;
  lat: number;
  accuracy_m: number | null;
  captured_at: string;
  clock_suspect: boolean;
  reporter: string;
  reporter_role: string;
  section_id: number | null;
  section_name: string | null;
  snap_distance_m: number | null;
  superseded: boolean;
  disruption_id: number | null;
  disruption_status: string | null;
  photo_url: string | null;
  photo_checks: { ok?: boolean; warnings?: string[]; time_diff_min?: number; gps_diff_m?: number; no_exif_time?: boolean };
  simulated: boolean;
}

export interface Disruption {
  id: number;
  section_id: number;
  section_name: string;
  route_ref: string;
  corridor: string;
  type: string;
  type_label: string;
  impact: "BLOCKED" | "ONE_LANE";
  status: "REPORTED" | "VERIFIED" | "CLEARED" | "DISMISSED";
  confidence: number;
  auto_verify_at: number;
  lon: number;
  lat: number;
  opened_at: string;
  last_report_at: string;
  verified_via: "CORROBORATION" | "CONTROL_ROOM" | null;
  closed_at: string | null;
  reporters: number;
  clear_reports: number;
  reports: FieldReport[];
  scenario: string | null;
}

export interface AccessPlace {
  id: number;
  kind: "SETTLEMENT" | "HOSPITAL" | "CLINIC";
  name: string;
  place_type: string;
  population: number;
  estimated: boolean;
  lon: number;
  lat: number;
  status: "OK" | "NO_ACCESS" | "CUT_OFF" | "LONGER";
  before_min: number | null;
  now_min: number | null;
}

export interface AccessSummary {
  corridor: string;
  vehicle: string;
  hospitals: number;
  settlements: number;
  cut_off: { count: number; population: number; names: string[] };
  longer: { count: number; population: number; avg_extra_min: number };
  places: AccessPlace[];
  compute_ms: number;
}

export interface Isochrone {
  place_id: number;
  name: string;
  minutes: number;
  before: { area: GeoJSON.Geometry | null; settlements: number; population: number };
  now: { area: GeoJSON.Geometry | null; settlements: number; population: number };
}
