// Field app (/field): an installable, offline-first PWA for field officers and drivers.
// Report: type -> photo -> location -> Save. Saved reports wait in IndexedDB and sync when there is signal.

import { liveQuery } from "dexie";
import { Map as MapLibre, Marker, setWorkerUrl } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { useEffect, useMemo, useRef, useState } from "react";

import { api, currentUser, login, logout } from "../api";
import { viaCache } from "../basemap";
import { db, newUuid, type QueuedReport } from "./db";
import { duration, setLang, t, useLang, type Key } from "./i18n";
import { compress, readExif, type Exif } from "./photo";
import { isOffline, requestBackgroundSync, setSimulateOffline, startSync, syncNow, useSync } from "./sync";

setWorkerUrl(workerUrl);

const BASEMAP = import.meta.env.VITE_BASEMAP_STYLE ?? "https://tiles.openfreemap.org/styles/dark";
const BLANK_STYLE = { version: 8 as const, sources: {}, layers: [{ id: "bg", type: "background" as const, paint: { "background-color": "#0b1220" } }] };
const TYPES = ["LANDSLIDE", "FLOOD", "WASHOUT", "BRIDGE_DAMAGE", "ACCIDENT", "CLEARED", "OTHER"] as const;
const IMPACTS = ["BLOCKED", "ONE_LANE", "OPEN"] as const;
const TYPE_ICON: Record<string, string> = { LANDSLIDE: "⛰", FLOOD: "🌊", WASHOUT: "〰", BRIDGE_DAMAGE: "🌉", ACCIDENT: "⚠", CLEARED: "✓", OTHER: "…" };
const IMPACT_TONE: Record<string, string> = { BLOCKED: "bg-rose-600 text-white", ONE_LANE: "bg-amber-500 text-slate-950", OPEN: "bg-teal-500 text-slate-950" };

type Tab = "report" | "mine" | "driver";

function useLive<T>(query: () => Promise<T>, initial: T, deps: unknown[] = []): T {
  const [value, setValue] = useState<T>(initial);
  useEffect(() => {
    const sub = liveQuery(query).subscribe({ next: setValue, error: () => undefined });
    return () => sub.unsubscribe();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return value;
}

// ---------------------------------------------------------------- shell

export default function FieldApp() {
  const lang = useLang();
  const [user, setUser] = useState(currentUser());
  const [tab, setTab] = useState<Tab>("report");
  useEffect(() => {
    document.title = t("appTitle");
    if (user) startSync();
  }, [user, lang]);

  if (!user) return <Login onDone={setUser} />;
  return (
    <div className="mx-auto flex min-h-full max-w-xl flex-col bg-slate-950 text-slate-100">
      <Header user={user} onSignOut={() => { logout(); setUser(null); }} />
      <nav className="sticky top-0 z-10 grid grid-cols-3 border-b border-white/10 bg-slate-950/95 text-[15px] backdrop-blur">
        {(["report", "mine", "driver"] as Tab[]).map((k) => (
          <button key={k} onClick={() => setTab(k)} className={`py-3 font-semibold ${tab === k ? "border-b-2 border-cyan-400 text-cyan-200" : "text-slate-400"}`}>
            {t(k === "report" ? "tabReport" : k === "mine" ? "tabMine" : "tabDriver")}
          </button>
        ))}
      </nav>
      <main className="flex-1 p-4">
        {tab === "report" && <ReportForm onSaved={() => setTab("mine")} />}
        {tab === "mine" && <MyReports />}
        {tab === "driver" && <DriverView />}
      </main>
    </div>
  );
}

function Header({ user, onSignOut }: { user: string; onSignOut: () => void }) {
  const lang = useLang();
  const { online, simulateOffline, syncing, pending, needsLogin } = useSync();
  const offline = simulateOffline || !online;
  return (
    <header className="border-b border-white/10 px-4 pb-3 pt-4">
      <div className="flex items-center justify-between">
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-cyan-300">NER Logistics</div>
          <h1 className="text-xl font-semibold">{t("appTitle")}</h1>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex overflow-hidden rounded-lg border border-white/15 text-sm">
            {(["en", "hi"] as const).map((l) => (
              <button key={l} onClick={() => setLang(l)} className={`px-3 py-1.5 ${lang === l ? "bg-cyan-500 font-semibold text-slate-950" : "text-slate-300"}`}>
                {l === "en" ? "EN" : "हिं"}
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
        <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 font-semibold ${offline ? "bg-slate-700 text-slate-200" : "bg-emerald-500/20 text-emerald-200"}`}>
          <span className={`h-2 w-2 rounded-full ${offline ? "bg-slate-400" : "bg-emerald-400"}`} />
          {offline ? t("offline") : t("online")}
        </span>
        <span className="text-slate-300">{pending ? t("queuedCount", { n: pending }) : t("allSent")}</span>
        <button onClick={() => void syncNow("button")} disabled={offline || syncing} className="ml-auto rounded-lg border border-white/15 px-3 py-1.5 text-slate-200 disabled:opacity-40">
          {syncing ? "…" : t("syncNow")}
        </button>
      </div>
      <div className="mt-2 flex items-center justify-between text-sm text-slate-400">
        <label className="inline-flex items-center gap-2">
          <input type="checkbox" className="h-5 w-5 accent-cyan-500" checked={simulateOffline} onChange={(e) => setSimulateOffline(e.target.checked)} />
          {t("simulateOffline")}
        </label>
        <button onClick={onSignOut} className="text-slate-400 underline-offset-2 hover:underline">{user} · {t("signOut")}</button>
      </div>
      {needsLogin && <p className="mt-2 rounded-lg bg-amber-500/15 p-2 text-sm text-amber-200">{t("needsLogin")}</p>}
    </header>
  );
}

function Login({ onDone }: { onDone: (u: string) => void }) {
  useLang();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onDone(await login(username, password));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };
  const input = "w-full rounded-lg border border-white/15 bg-slate-900 px-3 py-3 text-base text-slate-100";
  return (
    <div className="mx-auto flex min-h-full max-w-sm flex-col justify-center gap-4 bg-slate-950 p-6 text-slate-100">
      <div>
        <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-cyan-300">NER Logistics</div>
        <h1 className="text-2xl font-semibold">{t("appTitle")}</h1>
        <p className="mt-1 text-sm text-slate-400">{t("signInHint")}</p>
      </div>
      <form onSubmit={submit} className="space-y-3">
        <input className={input} placeholder={t("username")} autoCapitalize="none" value={username} onChange={(e) => setUsername(e.target.value)} />
        <input className={input} placeholder={t("password")} type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
        <button disabled={busy || !username || !password} className="w-full rounded-lg bg-cyan-500 py-3 text-base font-semibold text-slate-950 disabled:opacity-50">{t("signIn")}</button>
        {error && <p className="text-sm text-rose-300">{error}</p>}
      </form>
      <div className="flex gap-2 text-sm">
        <button onClick={() => setLang("en")} className="rounded border border-white/15 px-2 py-1">English</button>
        <button onClick={() => setLang("hi")} className="rounded border border-white/15 px-2 py-1">हिंदी</button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- report form

interface Picked {
  lon: number;
  lat: number;
  accuracy: number | null;
  source: "gps" | "map";
}

function ReportForm({ onSaved }: { onSaved: () => void }) {
  useLang();
  const [type, setType] = useState<string | null>(null);
  const [impact, setImpact] = useState<string>("BLOCKED");
  const [photo, setPhoto] = useState<{ blob: Blob; thumb: string; exif: Exif } | null>(null);
  const [point, setPoint] = useState<Picked | null>(null);
  const [gps, setGps] = useState<"idle" | "waiting" | "failed">("idle");
  const [note, setNote] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const onFile = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    try {
      const [exif, small] = await Promise.all([readExif(file), compress(file)]);
      setPhoto({ ...small, exif });
    } finally {
      setBusy(false);
    }
  };

  const useGps = () => {
    if (!navigator.geolocation) return setGps("failed");
    setGps("waiting");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setPoint({ lon: pos.coords.longitude, lat: pos.coords.latitude, accuracy: Math.round(pos.coords.accuracy), source: "gps" });
        setGps("idle");
      },
      () => setGps("failed"),
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 },
    );
  };

  const save = async () => {
    if (!type || !point) return;
    setBusy(true);
    const record: QueuedReport = {
      client_uuid: newUuid(), type, impact: type === "CLEARED" ? "OPEN" : impact, lon: point.lon, lat: point.lat,
      accuracy_m: point.accuracy, location_source: point.source, captured_at: new Date().toISOString(), note: note.trim(),
      lang: document.documentElement.lang || "en", created: Date.now(), state: "QUEUED", attempts: 0, last_error: "",
      photo_state: photo ? "QUEUED" : "NONE", thumb: photo?.thumb ?? null,
    };
    await db.transaction("rw", db.reports, db.photos, async () => {
      await db.reports.add(record);
      if (photo) {
        await db.photos.add({
          client_uuid: record.client_uuid, blob: photo.blob, exif_time: photo.exif.time, exif_lat: photo.exif.lat,
          exif_lon: photo.exif.lon, tz_offset_min: new Date().getTimezoneOffset(),
        });
      }
    });
    try {
      await navigator.storage?.persist?.(); // ask the browser not to evict the outbox
    } catch {
      // ignore
    }
    const offline = isOffline();
    setMessage(offline ? t("saved") : t("savedOnline"));
    setType(null);
    setPhoto(null);
    setNote("");
    setImpact("BLOCKED");
    setBusy(false);
    if (offline) void requestBackgroundSync();
    else void syncNow("saved");
    window.setTimeout(onSaved, 900);
  };

  return (
    <div className="space-y-5">
      {message && <p className="rounded-lg bg-cyan-500/15 p-3 text-sm text-cyan-100">{message}</p>}

      <section>
        <h2 className="mb-2 text-sm font-semibold uppercase tracking-wider text-slate-400">{t("whatHappened")}</h2>
        <div className="grid grid-cols-2 gap-2">
          {TYPES.map((k) => (
            <button
              key={k}
              onClick={() => { setType(k); setMessage(null); }}
              className={`flex min-h-14 items-center gap-2 rounded-xl border px-3 py-3 text-left text-[15px] font-semibold ${type === k ? "border-cyan-400 bg-cyan-500/20 text-cyan-50" : "border-white/10 bg-slate-900 text-slate-100"}`}
            >
              <span className="text-xl" aria-hidden>{TYPE_ICON[k]}</span>
              {t(`type.${k}` as Key)}
            </button>
          ))}
        </div>
      </section>

      {type && type !== "CLEARED" && (
        <section>
          <h2 className="mb-2 text-sm font-semibold uppercase tracking-wider text-slate-400">{t("impact")}</h2>
          <div className="grid grid-cols-3 gap-2">
            {IMPACTS.map((k) => (
              <button key={k} onClick={() => setImpact(k)} className={`rounded-xl py-3 text-[15px] font-semibold ${impact === k ? IMPACT_TONE[k] : "border border-white/10 bg-slate-900 text-slate-300"}`}>
                {t(`impact.${k}` as Key)}
              </button>
            ))}
          </div>
        </section>
      )}

      <section>
        <h2 className="mb-2 text-sm font-semibold uppercase tracking-wider text-slate-400">{t("photo")}</h2>
        <input ref={fileRef} type="file" accept="image/*" capture="environment" className="hidden" onChange={(e) => void onFile(e.target.files?.[0])} />
        {photo ? (
          <div className="flex items-center gap-3">
            <img src={photo.thumb} alt="" className="h-20 w-28 rounded-lg object-cover" />
            <button onClick={() => fileRef.current?.click()} className="rounded-lg border border-white/15 px-3 py-2 text-sm">{t("retakePhoto")}</button>
          </div>
        ) : (
          <button onClick={() => fileRef.current?.click()} className="w-full rounded-xl border border-dashed border-white/20 py-4 text-[15px] font-semibold text-slate-200">
            📷 {t("takePhoto")}
          </button>
        )}
      </section>

      <section>
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">{t("location")}</h2>
          <button onClick={useGps} className="rounded-lg border border-white/15 px-3 py-1.5 text-sm">{t("useGps")}</button>
        </div>
        <MapPicker point={point} onPick={(lon, lat) => setPoint({ lon, lat, accuracy: null, source: "map" })} />
        <p className="mt-1 text-sm text-slate-400">
          {gps === "waiting" ? t("gpsWaiting") : gps === "failed" ? t("gpsFailed") : point
            ? `${point.lat.toFixed(5)}, ${point.lon.toFixed(5)} · ${point.source === "gps" ? t("accuracy", { m: point.accuracy ?? "?" }) : t("pickedOnMap")}`
            : t("tapMap")}
        </p>
      </section>

      <section>
        <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={500} placeholder={t("note")} className="w-full rounded-xl border border-white/10 bg-slate-900 p-3 text-[15px] text-slate-100 placeholder:text-slate-500" />
      </section>

      <button onClick={() => void save()} disabled={!type || !point || busy} className="w-full rounded-xl bg-cyan-500 py-4 text-lg font-semibold text-slate-950 disabled:opacity-40">
        {t("save")}
      </button>
      {type && !point && <p className="-mt-3 text-center text-sm text-amber-200">{t("needLocation")}</p>}
    </div>
  );
}

function MapPicker({ point, onPick }: { point: Picked | null; onPick: (lon: number, lat: number) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibre | null>(null);
  const markerRef = useRef<Marker | null>(null);
  const pick = useRef(onPick);
  pick.current = onPick;

  useEffect(() => {
    let map: MapLibre | null = null;
    let cancelled = false;
    (async () => {
      // Offline, the basemap style may be missing from the cache: fall back to a plain background and still
      // draw the corridor roads (the sections are cached by the service worker).
      const style = await fetch(viaCache(BASEMAP).url).then((r) => (r.ok ? r.json() : BLANK_STYLE)).catch(() => BLANK_STYLE);
      if (cancelled || !ref.current) return;
      map = new MapLibre({ container: ref.current, style, center: [88.5, 27.05], zoom: 8.6, attributionControl: { compact: true }, transformRequest: viaCache });
      mapRef.current = map;
      map.on("click", (e) => pick.current(e.lngLat.lng, e.lngLat.lat));
      map.on("load", async () => {
        try {
          const fc = await api.get<GeoJSON.FeatureCollection<GeoJSON.MultiLineString>>("/api/network/sections/");
          map!.addSource("sections", { type: "geojson", data: fc });
          map!.addLayer({
            id: "sections", type: "line", source: "sections",
            paint: { "line-width": 3.5, "line-color": ["match", ["get", "status"], "BLOCKED", "#ef4444", "RESTRICTED", "#f59e0b", "#2dd4bf"] },
          });
        } catch {
          // no sections offline and never cached: the map still takes a tap
        }
      });
    })();
    return () => {
      cancelled = true;
      map?.remove();
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !point) return;
    if (!markerRef.current) markerRef.current = new Marker({ color: "#22d3ee" }).setLngLat([point.lon, point.lat]).addTo(map);
    else markerRef.current.setLngLat([point.lon, point.lat]);
    if (point.source === "gps") map.flyTo({ center: [point.lon, point.lat], zoom: 13 });
  }, [point]);

  return <div ref={ref} className="h-64 w-full overflow-hidden rounded-xl border border-white/10" />;
}

// ---------------------------------------------------------------- my reports

function statusLine(r: QueuedReport): { text: string; tone: string } {
  if (r.state !== "SYNCED") return { text: t(`state.${r.state}` as Key), tone: r.state === "FAILED" ? "text-amber-300" : "text-slate-300" };
  if (r.superseded) return { text: t("server.superseded"), tone: "text-slate-300" };
  if (r.disruption_status) {
    const tone = r.disruption_status === "VERIFIED" ? "text-rose-300" : r.disruption_status === "CLEARED" ? "text-teal-300" : "text-cyan-200";
    return { text: t(`server.${r.disruption_status}` as Key), tone };
  }
  if (r.section_name === null || r.section_name === undefined) return { text: t("server.offNetwork"), tone: "text-slate-300" };
  return { text: t("server.recorded"), tone: "text-slate-300" };
}

function MyReports() {
  useLang();
  const rows = useLive(() => db.reports.orderBy("created").reverse().toArray(), [] as QueuedReport[]);
  const [usage, setUsage] = useState<string | null>(null);
  useEffect(() => {
    navigator.storage?.estimate?.().then((e) => {
      const mb = (b?: number) => `${((b ?? 0) / 1048576).toFixed(1)} MB`;
      setUsage(t("storage", { used: mb(e.usage), quota: mb(e.quota) }));
    }).catch(() => undefined);
  }, [rows.length]);
  if (!rows.length) return <p className="text-slate-400">{t("noReports")}</p>;
  return (
    <div className="space-y-3">
      {rows.map((r) => {
        const s = statusLine(r);
        return (
          <div key={r.client_uuid} className="flex gap-3 rounded-xl border border-white/10 bg-slate-900 p-3">
            {r.thumb ? <img src={r.thumb} alt="" className="h-16 w-20 rounded-lg object-cover" /> : <div className="flex h-16 w-20 items-center justify-center rounded-lg bg-slate-800 text-2xl">{TYPE_ICON[r.type]}</div>}
            <div className="min-w-0 flex-1">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold">{t(`type.${r.type}` as Key)}</span>
                <span className="text-xs text-slate-400">{new Date(r.captured_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
              </div>
              <div className="truncate text-sm text-slate-400">{r.section_name ?? `${r.lat.toFixed(4)}, ${r.lon.toFixed(4)}`} · {t(`impact.${r.impact}` as Key)}</div>
              <div className={`mt-1 text-sm font-semibold ${s.tone}`}>
                {s.text}
                {r.photo_state === "QUEUED" && <span className="ml-2 font-normal text-slate-400">· {t("photoPending")}</span>}
              </div>
            </div>
          </div>
        );
      })}
      {usage && <p className="pt-2 text-xs text-slate-500">{usage}</p>}
    </div>
  );
}

// ---------------------------------------------------------------- driver view

interface Trip {
  trip_id: number;
  label: string;
  cargo: string;
  tonnes: number;
  origin: string;
  destination: string;
  state: string;
  eta_min: number;
}

interface DriverAlert {
  id: string;
  key: string;
  params: Record<string, number | string>;
  severity: string;
  ts: string;
}

function alertText(a: DriverAlert): string {
  const p = a.params;
  const eta = duration(Number(p.eta_min ?? 0));
  if (a.key === "detour") return t("alert.detour", { section: p.section, delta: Math.max(0, Number(p.delta_min)), eta });
  if (a.key === "faster") return t("alert.faster", { section: p.section, saved: Math.abs(Number(p.delta_min)), eta });
  if (a.key === "resumed") return t("alert.resumed", { eta });
  if (a.key === "hold") return t("alert.hold", { near: p.near || "—" });
  return a.key;
}

function DriverView() {
  useLang();
  const [trips, setTrips] = useState<Trip[]>([]);
  const [tripId, setTripId] = useState<number | null>(() => Number(localStorage.getItem("ner.field.trip")) || null);
  const [alerts, setAlerts] = useState<DriverAlert[]>([]);

  useEffect(() => {
    let stop = false;
    const load = () => api.get<{ trips: Trip[] }>("/api/fleet/trips/").then((r) => !stop && setTrips(r.trips)).catch(() => undefined);
    void load();
    const id = window.setInterval(load, 5000);
    return () => { stop = true; window.clearInterval(id); };
  }, []);

  useEffect(() => {
    if (!tripId) return;
    localStorage.setItem("ner.field.trip", String(tripId));
    setAlerts([]);
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    let socket: WebSocket | null = null;
    let closed = false;
    const connect = () => {
      socket = new WebSocket(`${scheme}://${location.host}/ws/driver/${tripId}/`);
      socket.onmessage = (e) => {
        const msg = JSON.parse(e.data);
        if (msg.type !== "driver.alert") return;
        const p = msg.payload;
        setAlerts((a) => [{ id: `${Date.now()}-${Math.random()}`, key: p.key, params: p.params, severity: p.severity, ts: msg.ts }, ...a].slice(0, 20));
      };
      socket.onclose = () => { if (!closed) window.setTimeout(connect, 2000); };
    };
    connect();
    return () => { closed = true; socket?.close(); };
  }, [tripId]);

  const trip = useMemo(() => trips.find((x) => x.trip_id === tripId) ?? null, [trips, tripId]);
  if (!trips.length) return <p className="text-slate-400">{t("noTrucks")}</p>;
  return (
    <div className="space-y-4">
      <select value={tripId ?? ""} onChange={(e) => setTripId(Number(e.target.value) || null)} className="w-full rounded-xl border border-white/15 bg-slate-900 px-3 py-3 text-base">
        <option value="">{t("chooseTruck")}</option>
        {trips.map((x) => <option key={x.trip_id} value={x.trip_id}>{x.label} · {x.cargo} · {x.origin} → {x.destination}</option>)}
      </select>
      {trip && (
        <div className="rounded-xl border border-white/10 bg-slate-900 p-4">
          <div className="text-lg font-semibold">{trip.label}</div>
          <div className="text-sm text-slate-400">{trip.cargo} · {trip.tonnes} t · {trip.origin} → {trip.destination}</div>
          <div className="mt-3 grid grid-cols-2 gap-3">
            <div><div className="text-xs uppercase text-slate-500">{t("status")}</div><div className="font-semibold">{t(`trip.${trip.state}` as Key)}</div></div>
            <div><div className="text-xs uppercase text-slate-500">{t("eta")}</div><div className="font-semibold">{trip.state === "HOLDING" ? "—" : duration(trip.eta_min)}</div></div>
          </div>
        </div>
      )}
      {trip && (alerts.length ? (
        <div className="space-y-2">
          {alerts.map((a) => (
            <div key={a.id} className={`rounded-xl p-3 text-[15px] ${a.severity === "WARNING" ? "bg-amber-500/15 text-amber-100" : "bg-cyan-500/15 text-cyan-50"}`}>
              {alertText(a)}
              <div className="mt-1 text-xs opacity-60">{new Date(a.ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</div>
            </div>
          ))}
        </div>
      ) : <p className="text-slate-400">{t("noAlerts")}</p>)}
    </div>
  );
}
