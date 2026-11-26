// Sync engine: sends queued reports, then their photos, then refreshes each report's server status.
//
// Triggers: saving a report, the browser's "online" event, the app coming back to the foreground, a timer
// (30 s, backing off to 5 min after failures), Background Sync from the service worker where the browser has
// it (Chromium), and the "Sync now" button. Exactly-once comes from the server: every report carries its
// client_uuid, so a batch that was sent but whose answer was lost is simply sent again.
// A 401 that can't be refreshed keeps everything queued and asks the user to sign in.

import { create } from "zustand";

import { api, ApiError } from "../api";
import { db, type QueuedReport } from "./db";

const BASE_DELAY_S = 30;
const MAX_DELAY_S = 300;
const SIM_KEY = "ner.field.simulateOffline";

interface SyncUi {
  online: boolean;
  simulateOffline: boolean;
  syncing: boolean;
  needsLogin: boolean;
  pending: number;
  lastSync: string | null;
  lastError: string | null;
}

export const useSync = create<SyncUi>(() => ({
  online: navigator.onLine,
  simulateOffline: (() => {
    try {
      return localStorage.getItem(SIM_KEY) === "1";
    } catch {
      return false;
    }
  })(),
  syncing: false,
  needsLogin: false,
  pending: 0,
  lastSync: null,
  lastError: null,
}));

export function isOffline(): boolean {
  const s = useSync.getState();
  return s.simulateOffline || !s.online;
}

export function setSimulateOffline(on: boolean) {
  try {
    localStorage.setItem(SIM_KEY, on ? "1" : "0");
  } catch {
    // ignore
  }
  useSync.setState({ simulateOffline: on });
  if (!on) void syncNow("back online (demo switch)");
}

async function countPending() {
  const pending = await db.reports.where("state").anyOf("QUEUED", "SYNCING", "FAILED").count();
  const photos = await db.reports.where("photo_state").equals("QUEUED").count();
  useSync.setState({ pending: pending + photos });
}

function toPayload(r: QueuedReport) {
  return {
    client_uuid: r.client_uuid, type: r.type, impact: r.impact, lon: r.lon, lat: r.lat, accuracy_m: r.accuracy_m,
    location_source: r.location_source, captured_at: r.captured_at, note: r.note, lang: r.lang,
  };
}

interface ServerReport {
  id: number;
  client_uuid: string;
  section_name: string | null;
  disruption_status: string | null;
  superseded: boolean;
  photo_url: string | null;
}

function fromServer(s: ServerReport): Partial<QueuedReport> {
  return { server_id: s.id, section_name: s.section_name, disruption_status: s.disruption_status, superseded: s.superseded };
}

let running: Promise<void> | null = null;
let failures = 0;
let timer: number | undefined;

/** Run one sync pass (no-op when offline or already running). */
export function syncNow(reason = "manual"): Promise<void> {
  if (running) return running;
  running = (async () => {
    await countPending();
    if (isOffline()) return;
    useSync.setState({ syncing: true, lastError: null });
    try {
      // Web Locks keep two open tabs from sending the same batch at the same moment (the server would cope).
      const locks = (navigator as Navigator & { locks?: LockManager }).locks;
      if (locks) await locks.request("ner-field-sync", () => pass());
      else await pass();
      failures = 0;
      useSync.setState({ lastSync: new Date().toISOString(), needsLogin: false });
    } catch (e) {
      failures += 1;
      const needsLogin = e instanceof ApiError && (e.status === 401 || e.status === 403);
      useSync.setState({ lastError: e instanceof Error ? e.message : String(e), needsLogin });
    } finally {
      useSync.setState({ syncing: false });
      await countPending();
      schedule();
      console.debug(`[field sync] ${reason}`);
    }
  })().finally(() => {
    running = null;
  });
  return running;
}

async function pass() {
  // 1. Reports, oldest first, in one batch.
  const queued = await db.reports.where("state").anyOf("QUEUED", "FAILED", "SYNCING").sortBy("created");
  if (queued.length) {
    const ids = queued.map((r) => r.client_uuid);
    await db.reports.where("client_uuid").anyOf(ids).modify({ state: "SYNCING" });
    try {
      const res = await api.post<{ results: ServerReport[] }>("/api/incidents/", {
        device_now: new Date().toISOString(),
        reports: queued.map(toPayload),
      });
      await db.transaction("rw", db.reports, async () => {
        for (const s of res.results) await db.reports.update(s.client_uuid, { state: "SYNCED", last_error: "", ...fromServer(s) });
      });
    } catch (e) {
      await db.reports.where("client_uuid").anyOf(ids).modify((r) => {
        r.state = "FAILED";
        r.attempts += 1;
        r.last_error = e instanceof Error ? e.message : String(e);
      });
      throw e;
    }
  }

  // 2. Photos of reports the server already has (a photo upload is idempotent too).
  const withPhotos = await db.reports.where("photo_state").equals("QUEUED").filter((r) => r.state === "SYNCED").toArray();
  for (const r of withPhotos) {
    const photo = await db.photos.get(r.client_uuid);
    if (!photo) {
      await db.reports.update(r.client_uuid, { photo_state: "NONE" });
      continue;
    }
    const form = new FormData();
    form.append("photo", photo.blob, `${r.client_uuid}.jpg`);
    if (photo.exif_time) form.append("exif_time", photo.exif_time);
    if (photo.exif_lat != null) form.append("exif_lat", String(photo.exif_lat));
    if (photo.exif_lon != null) form.append("exif_lon", String(photo.exif_lon));
    form.append("tz_offset_min", String(photo.tz_offset_min));
    const saved = await api.putForm<ServerReport>(`/api/incidents/${r.client_uuid}/photo/`, form);
    await db.transaction("rw", db.reports, db.photos, async () => {
      await db.reports.update(r.client_uuid, { photo_state: "SYNCED", ...fromServer(saved) });
      await db.photos.delete(r.client_uuid); // the server has it now; free the space
    });
  }

  // 3. What happened to my reports (REPORTED -> VERIFIED -> CLEARED).
  const mine = await api.get<ServerReport[]>("/api/incidents/mine/");
  await db.transaction("rw", db.reports, async () => {
    for (const s of mine) if (await db.reports.get(s.client_uuid)) await db.reports.update(s.client_uuid, fromServer(s));
  });
}

function schedule() {
  window.clearTimeout(timer);
  const delay = Math.min(MAX_DELAY_S, BASE_DELAY_S * 2 ** Math.min(failures, 4));
  timer = window.setTimeout(() => void syncNow("timer"), delay * 1000);
}

/** Ask the service worker for a Background Sync (Chromium only); the timer and events cover everyone else. */
export async function requestBackgroundSync() {
  try {
    const reg = await navigator.serviceWorker?.ready;
    await (reg as ServiceWorkerRegistration & { sync?: { register(tag: string): Promise<void> } })?.sync?.register("ner-field-sync");
  } catch {
    // not supported or not allowed: fine
  }
}

export function startSync() {
  const online = () => {
    useSync.setState({ online: true });
    void syncNow("online event");
  };
  const offline = () => useSync.setState({ online: false });
  window.addEventListener("online", online);
  window.addEventListener("offline", offline);
  window.addEventListener("focus", () => void syncNow("focus"));
  document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && void syncNow("visible"));
  navigator.serviceWorker?.addEventListener("message", (e) => e.data?.type === "sync" && void syncNow("background sync"));
  void syncNow("start");
}
