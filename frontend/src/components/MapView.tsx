import { type GeoJSONSource, LngLatBounds, Map, NavigationControl, Popup, setWorkerUrl } from "maplibre-gl";
// MapLibre v6 ships its worker as a separate ES module; let Vite bundle it and hand MapLibre the URL.
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { useEffect, useRef } from "react";

import { viaCache } from "../basemap";
import { useStore } from "../store";
import type { SectionFeature, TripFix } from "../types";

setWorkerUrl(workerUrl);

const BASEMAP_STYLE = import.meta.env.VITE_BASEMAP_STYLE ?? "https://tiles.openfreemap.org/styles/dark";
const TERRAIN_TILES = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";

export const STATUS_COLOR = { OPEN: "#2dd4bf", RESTRICTED: "#f59e0b", BLOCKED: "#ef4444" } as const;
export const CARGO_COLOR: Record<string, string> = {
  Rice: "#facc15",
  Fuel: "#fb923c",
  Medicine: "#f472b6",
  Cement: "#cbd5e1",
  LPG: "#60a5fa",
  Vegetables: "#4ade80",
};
const cargoColor: any = ["match", ["get", "cargo"], ...Object.entries(CARGO_COLOR).flat(), "#e2e8f0"];
const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

function midpoint(f: SectionFeature): [number, number] {
  const line = [...f.geometry.coordinates].sort((a, b) => b.length - a.length)[0];
  return line[Math.floor(line.length / 2)] as [number, number];
}

function arrowImage(): ImageData {
  const size = 32;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext("2d")!;
  ctx.fillStyle = "#ffffff";
  ctx.beginPath();
  ctx.moveTo(16, 2);
  ctx.lineTo(28, 29);
  ctx.lineTo(16, 22);
  ctx.lineTo(4, 29);
  ctx.closePath();
  ctx.fill();
  return ctx.getImageData(0, 0, size, size);
}

function source(map: Map, id: string): GeoJSONSource | undefined {
  return map.getSource(id) as GeoJSONSource | undefined;
}

function addLayers(map: Map) {
  // Idempotent: dev-mode double mounting and style reloads must not add anything twice.
  if (!map.getSource("dem")) {
    map.addSource("dem", { type: "raster-dem", tiles: [TERRAIN_TILES], tileSize: 256, encoding: "terrarium", maxzoom: 14 });
  }
  const firstSymbol = map.getStyle().layers.find((l) => l.type === "symbol")?.id;
  if (!map.getLayer("hillshade")) {
    map.addLayer(
      {
        id: "hillshade",
        type: "hillshade",
        source: "dem",
        paint: {
          "hillshade-exaggeration": 0.55,
          "hillshade-shadow-color": "#000000",
          "hillshade-highlight-color": "#475569",
          "hillshade-accent-color": "#0f172a",
        },
      },
      firstSymbol,
    );
  }

  for (const id of ["sections", "blocked", "plan", "trip-route", "trails", "trips", "lastfix", "staging", "disruptions", "places", "iso-before", "iso-now"]) {
    if (!map.getSource(id)) {
      map.addSource(id, { type: "geojson", data: EMPTY, ...(id === "sections" ? { promoteId: "id" } : {}) });
    }
  }
  if (!map.hasImage("arrow")) map.addImage("arrow", arrowImage(), { sdf: true });

  const L = (spec: any) => {
    if (!map.getLayer(spec.id)) map.addLayer(spec);
  };
  L({ id: "sections-casing", type: "line", source: "sections", layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": "#020617", "line-opacity": 0.85, "line-width": ["case", ["==", ["get", "role"], "MAIN"], 9, 7] } });
  L({ id: "sections-risk", type: "line", source: "sections", filter: ["in", ["get", "risk_level"], ["literal", ["MEDIUM", "HIGH"]]],
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": ["match", ["get", "risk_level"], "HIGH", "#e11d48", "#f59e0b"], "line-width": 18, "line-blur": 9,
               "line-opacity": ["match", ["get", "risk_level"], "HIGH", 0.7, 0.4] } });
  L({ id: "sections-selected", type: "line", source: "sections", filter: ["==", ["get", "id"], -1],
      layout: { "line-cap": "round" }, paint: { "line-color": "#ffffff", "line-width": 13, "line-opacity": 0.35 } });
  L({ id: "sections-solid", type: "line", source: "sections", filter: ["!=", ["get", "status"], "RESTRICTED"],
      layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": ["match", ["get", "status"], "BLOCKED", STATUS_COLOR.BLOCKED, STATUS_COLOR.OPEN],
               "line-width": ["case", ["==", ["get", "status"], "BLOCKED"], 7, ["==", ["get", "role"], "MAIN"], 4.5, 3],
               "line-opacity": ["case", ["==", ["get", "role"], "MAIN"], 1, 0.8] } });
  L({ id: "sections-dashed", type: "line", source: "sections", filter: ["==", ["get", "status"], "RESTRICTED"],
      layout: { "line-join": "round" },
      paint: { "line-color": STATUS_COLOR.RESTRICTED, "line-width": 5, "line-dasharray": [1.4, 1.1] } });
  L({ id: "blocked-marks", type: "circle", source: "blocked",
      paint: { "circle-radius": 8, "circle-color": STATUS_COLOR.BLOCKED, "circle-stroke-color": "#ffffff", "circle-stroke-width": 2.5 } });

  L({ id: "plan-casing", type: "line", source: "plan", layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": "#020617", "line-width": 10, "line-opacity": 0.8 } });
  L({ id: "plan-alt", type: "line", source: "plan", filter: [">", ["get", "rank"], 1], layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": "#94a3b8", "line-width": 5, "line-opacity": 0.75 } });
  L({ id: "plan-main", type: "line", source: "plan", filter: ["==", ["get", "rank"], 1], layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": "#22d3ee", "line-width": 6 } });
  L({ id: "trip-route", type: "line", source: "trip-route", layout: { "line-join": "round" },
      paint: { "line-color": "#67e8f9", "line-width": 3.5, "line-dasharray": [2, 1.5], "line-opacity": 0.9 } });

  L({ id: "trails", type: "line", source: "trails", layout: { "line-cap": "round", "line-join": "round" },
      paint: { "line-color": cargoColor, "line-width": 2.5, "line-opacity": 0.45 } });
  L({ id: "lastfix", type: "circle", source: "lastfix",
      paint: { "circle-radius": 5, "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": "#94a3b8", "circle-stroke-width": 1.5 } });
  L({ id: "trips-alert", type: "circle", source: "trips", filter: ["in", ["get", "state"], ["literal", ["HOLDING", "REROUTED"]]],
      paint: { "circle-radius": 13, "circle-color": ["match", ["get", "state"], "HOLDING", "#ef4444", "#f59e0b"], "circle-opacity": 0.3 } });
  L({ id: "trips-selected", type: "circle", source: "trips", filter: ["==", ["get", "selected"], true],
      paint: { "circle-radius": 16, "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": "#ffffff", "circle-stroke-width": 2 } });
  L({ id: "trips-dot", type: "circle", source: "trips",
      paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 7, 4, 11, 7, 14, 9], "circle-color": cargoColor,
               "circle-stroke-color": "#020617", "circle-stroke-width": 2,
               "circle-opacity": ["case", ["get", "online"], 1, 0.35], "circle-stroke-opacity": ["case", ["get", "online"], 1, 0.35] } });
  L({ id: "trips", type: "symbol", source: "trips",
      layout: { "icon-image": "arrow", "icon-size": ["interpolate", ["linear"], ["zoom"], 7, 0.35, 11, 0.55, 14, 0.7],
                "icon-rotate": ["get", "heading"], "icon-rotation-alignment": "map", "icon-offset": [0, -14],
                "icon-allow-overlap": true, "icon-ignore-placement": true },
      paint: { "icon-color": "#f8fafc", "icon-opacity": ["case", ["get", "online"], 0.95, 0.3] } });
  L({ id: "iso-before", type: "line", source: "iso-before",
      paint: { "line-color": "#94a3b8", "line-width": 2, "line-dasharray": [2, 2] } });
  L({ id: "iso-now-fill", type: "fill", source: "iso-now", paint: { "fill-color": "#22d3ee", "fill-opacity": 0.12 } });
  L({ id: "iso-now", type: "line", source: "iso-now", paint: { "line-color": "#22d3ee", "line-width": 2 } });
  L({ id: "places-settlements", type: "circle", source: "places", filter: ["==", ["get", "kind"], "SETTLEMENT"],
      paint: { "circle-radius": ["interpolate", ["linear"], ["get", "size"], 0, 3, 1, 9],
               "circle-color": ["match", ["get", "status"], "CUT_OFF", "#e11d48", "LONGER", "#f59e0b", "#cbd5e1"],
               "circle-opacity": ["case", ["get", "alert"], 0.95, 0.6], "circle-stroke-color": "#020617", "circle-stroke-width": 1 } });
  L({ id: "places-health", type: "circle", source: "places", filter: ["!=", ["get", "kind"], "SETTLEMENT"],
      paint: { "circle-radius": ["case", ["==", ["get", "kind"], "HOSPITAL"], 6, 3.5], "circle-color": "#ffffff",
               "circle-stroke-color": "#e11d48", "circle-stroke-width": ["case", ["==", ["get", "kind"], "HOSPITAL"], 2.5, 1.5] } });
  L({ id: "disruptions-halo", type: "circle", source: "disruptions",
      paint: { "circle-radius": 22, "circle-color": ["match", ["get", "status"], "VERIFIED", "#ef4444", "#f59e0b"], "circle-opacity": 0.22,
               "circle-stroke-color": ["match", ["get", "status"], "VERIFIED", "#ef4444", "#f59e0b"], "circle-stroke-width": 1.5, "circle-stroke-opacity": 0.6 } });
  L({ id: "disruptions", type: "circle", source: "disruptions",
      paint: { "circle-radius": 9, "circle-color": ["match", ["get", "status"], "VERIFIED", "#ef4444", "#f59e0b"],
               "circle-stroke-color": "#ffffff", "circle-stroke-width": ["case", ["get", "selected"], 4, 2.5] } });
  L({ id: "disruptions-count", type: "symbol", source: "disruptions",
      layout: { "text-field": ["to-string", ["get", "reports"]], "text-size": 11, "text-font": ["Noto Sans Bold"], "text-allow-overlap": true },
      paint: { "text-color": "#020617" } });
  L({ id: "staging", type: "circle", source: "staging",
      paint: { "circle-radius": 9, "circle-color": "#f97316", "circle-stroke-color": "#ffffff", "circle-stroke-width": 2 } });
}

function syncData(map: Map) {
  const s = useStore.getState();
  const sections = s.sections; // both corridors stay on the map; the corridor switch moves the camera
  source(map, "sections")?.setData({ type: "FeatureCollection", features: sections as any });
  source(map, "blocked")?.setData({
    type: "FeatureCollection",
    features: sections
      .filter((f) => f.properties.status === "BLOCKED")
      .map((f) => ({ type: "Feature", geometry: { type: "Point", coordinates: midpoint(f) }, properties: { id: f.id } })),
  });
  const selectedTrip = s.selection?.kind === "trip" ? s.selection.id : null;
  const fixes = Object.values(s.trips);
  source(map, "trips")?.setData({
    type: "FeatureCollection",
    features: fixes.map((t: TripFix) => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: [t.lon, t.lat] },
      properties: { trip_id: t.trip_id, cargo: t.cargo, heading: t.heading, state: t.state, online: t.online,
                    selected: t.trip_id === selectedTrip, label: t.label },
    })),
  });
  source(map, "lastfix")?.setData({
    type: "FeatureCollection",
    features: fixes.filter((t) => !t.online && t.last_fix).map((t) => ({
      type: "Feature", geometry: { type: "Point", coordinates: [t.last_fix!.lon, t.last_fix!.lat] }, properties: {},
    })),
  });
  source(map, "trails")?.setData({
    type: "FeatureCollection",
    features: Object.entries(s.trails)
      .filter(([id, pts]) => pts.length > 1 && s.trips[Number(id)])
      .map(([id, pts]) => ({ type: "Feature", geometry: { type: "LineString", coordinates: pts },
                             properties: { cargo: s.trips[Number(id)].cargo } })),
  });
  source(map, "plan")?.setData({
    type: "FeatureCollection",
    features: [...(s.plan?.routes ?? [])].reverse().map((r) => ({ type: "Feature", geometry: r.geometry, properties: { rank: r.rank } })),
  });
  source(map, "trip-route")?.setData(
    s.tripRoute ? { type: "Feature", geometry: s.tripRoute as any, properties: {} } : EMPTY,
  );
  const staging = s.plan?.staging_point ?? (selectedTrip ? s.trips[selectedTrip]?.staging_point : null);
  source(map, "staging")?.setData({
    type: "FeatureCollection",
    features: staging ? [{ type: "Feature", geometry: { type: "Point", coordinates: [staging.lon, staging.lat] }, properties: {} }] : [],
  });
  const selectedDisruption = s.selection?.kind === "disruption" ? s.selection.id : -1;
  source(map, "disruptions")?.setData({
    type: "FeatureCollection",
    features: s.disruptions.map((d) => ({
      type: "Feature", geometry: { type: "Point", coordinates: [d.lon, d.lat] },
      properties: { id: d.id, status: d.status, reports: d.reports.filter((r) => r.impact !== "OPEN").length, selected: d.id === selectedDisruption,
                    label: `${d.type_label} · ${d.section_name}` },
    })),
  });
  const places = (s.access?.places ?? []).filter((p) => s.accessLayer || p.status === "CUT_OFF" || p.status === "LONGER");
  source(map, "places")?.setData({
    type: "FeatureCollection",
    features: places.map((p) => ({
      type: "Feature", geometry: { type: "Point", coordinates: [p.lon, p.lat] },
      properties: { id: p.id, kind: p.kind, status: p.status, name: p.name, alert: p.status !== "OK",
                    size: Math.min(1, Math.log10(Math.max(p.population, 10)) / 4.7), population: p.population },
    })),
  });
  source(map, "iso-before")?.setData(s.isochrone?.before.area ? { type: "Feature", geometry: s.isochrone.before.area as any, properties: {} } : EMPTY);
  source(map, "iso-now")?.setData(s.isochrone?.now.area ? { type: "Feature", geometry: s.isochrone.now.area as any, properties: {} } : EMPTY);
  const selectedSection = s.selection?.kind === "section" ? s.selection.id : -1;
  map.setFilter("sections-selected", ["==", ["get", "id"], selectedSection]);
  map.setLayoutProperty("sections-risk", "visibility", s.riskLayer ? "visible" : "none");
}

export default function MapView() {
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const map = new Map({
      container: container.current!,
      style: BASEMAP_STYLE,
      center: [88.55, 27.1],
      zoom: 9,
      pitch: 35,
      maxPitch: 75,
      attributionControl: { compact: true },
      transformRequest: viaCache,
    });
    map.addControl(new NavigationControl({ visualizePitch: true }), "bottom-right");
    if (import.meta.env.DEV) {
      // handy for debugging in the browser console, and for scripts/e2e_field.py
      (window as any).__nerMap = map;
      (window as any).__nerStore = useStore;
    }
    let ready = false;
    const popup = new Popup({ closeButton: false, closeOnClick: false, className: "ner-popup", offset: 12 });

    map.on("load", () => {
      addLayers(map);
      ready = true;
      syncData(map);
      fitCorridor();
    });

    const fitCorridor = () => {
      const s = useStore.getState();
      const c = s.corridors.find((x) => x.slug === s.corridor);
      if (c?.extent) {
        const [x1, y1, x2, y2] = c.extent;
        const wide = window.innerWidth >= 1280;
        const left = window.innerWidth >= 1024 ? (wide ? 340 : 280) : 20;
        map.fitBounds(new LngLatBounds([x1, y1], [x2, y2]), {
          padding: { top: 110, bottom: 110, left, right: wide ? 380 : 300 }, pitch: 35, duration: 1600,
        });
      }
    };

    for (const layer of ["sections-solid", "sections-dashed"]) {
      map.on("click", layer, (e) => {
        const id = e.features?.[0]?.properties?.id;
        if (id != null) useStore.getState().select({ kind: "section", id: Number(id) });
      });
      map.on("mousemove", layer, (e) => {
        map.getCanvas().style.cursor = "pointer";
        const p = e.features?.[0]?.properties;
        if (p) popup.setLngLat(e.lngLat).setHTML(`<b>${p.route_ref} ${p.name}</b><br/>${p.status}${p.risk_level ? ` · risk ${p.risk_level}` : ""}`).addTo(map);
      });
      map.on("mouseleave", layer, () => {
        map.getCanvas().style.cursor = "";
        popup.remove();
      });
    }
    for (const layer of ["places-settlements", "places-health"]) {
      map.on("click", layer, (e) => {
        const id = e.features?.[0]?.properties?.id;
        if (id != null) useStore.getState().select({ kind: "place", id: Number(id) });
      });
      map.on("mouseenter", layer, (e) => {
        map.getCanvas().style.cursor = "pointer";
        const p = e.features?.[0]?.properties;
        if (p) popup.setLngLat(e.lngLat).setHTML(`<b>${p.name}</b><br/>${p.kind === "SETTLEMENT" ? `${Number(p.population).toLocaleString("en-IN")} people · ${p.status.replace("_", " ").toLowerCase()}` : p.kind.toLowerCase()}`).addTo(map);
      });
      map.on("mouseleave", layer, () => {
        map.getCanvas().style.cursor = "";
        popup.remove();
      });
    }
    map.on("click", "disruptions", (e) => {
      const id = e.features?.[0]?.properties?.id;
      if (id != null) useStore.getState().select({ kind: "disruption", id: Number(id) });
    });
    map.on("mouseenter", "disruptions", (e) => {
      map.getCanvas().style.cursor = "pointer";
      const p = e.features?.[0]?.properties;
      if (p) popup.setLngLat(e.lngLat).setHTML(`<b>${p.label}</b><br/>${p.status === "VERIFIED" ? "verified" : "unverified"} · ${p.reports} report(s)`).addTo(map);
    });
    map.on("mouseleave", "disruptions", () => {
      map.getCanvas().style.cursor = "";
      popup.remove();
    });
    map.on("click", "trips-dot", (e) => {
      const id = e.features?.[0]?.properties?.trip_id;
      if (id != null) useStore.getState().select({ kind: "trip", id: Number(id) });
    });
    map.on("mouseenter", "trips-dot", (e) => {
      map.getCanvas().style.cursor = "pointer";
      const p = e.features?.[0]?.properties;
      if (p) popup.setLngLat(e.lngLat).setHTML(`<b>${p.label}</b><br/>${p.cargo} · ${p.state.replace("_", " ")}`).addTo(map);
    });
    map.on("mouseleave", "trips-dot", () => {
      map.getCanvas().style.cursor = "";
      popup.remove();
    });

    let last = useStore.getState();
    const unsubscribe = useStore.subscribe((s) => {
      if (!ready) return;
      if (s.sections !== last.sections || s.trips !== last.trips || s.plan !== last.plan || s.selection !== last.selection || s.disruptions !== last.disruptions || s.access !== last.access || s.accessLayer !== last.accessLayer || s.isochrone !== last.isochrone ||
          s.tripRoute !== last.tripRoute || s.riskLayer !== last.riskLayer || s.trails !== last.trails) {
        syncData(map);
      }
      if (s.corridor !== last.corridor || (s.corridors !== last.corridors && !last.corridors.length)) fitCorridor();
      if (s.camera && s.camera !== last.camera) {
        const v = s.camera.view;
        map.flyTo({ center: v.center, zoom: v.zoom, pitch: v.pitch ?? 45, bearing: v.bearing ?? 0, duration: 2200, essential: true });
      }
      if (s.terrain3d !== last.terrain3d) {
        map.setTerrain(s.terrain3d ? { source: "dem", exaggeration: 1.4 } : null);
        if (s.terrain3d) map.easeTo({ pitch: 60, duration: 1200 });
      }
      last = s;
    });

    return () => {
      unsubscribe();
      map.remove();
    };
  }, []);

  // maplibre-gl.css sets `position: relative` on the map container, so positioning lives on a wrapper.
  return (
    <div className="absolute inset-0">
      <div ref={container} className="h-full w-full" />
    </div>
  );
}
