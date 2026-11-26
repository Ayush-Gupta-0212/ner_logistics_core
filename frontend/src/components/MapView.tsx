import { LngLatBounds, Map, Marker, NavigationControl, setWorkerUrl } from "maplibre-gl";
// MapLibre v6 ships its worker as a separate ES module; let Vite bundle it and hand MapLibre the URL.
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { useEffect, useRef } from "react";

setWorkerUrl(workerUrl);

const BASEMAP_STYLE = import.meta.env.VITE_BASEMAP_STYLE ?? "https://tiles.openfreemap.org/styles/dark";

// Corridor end-points for the two pilot corridors.
const HUBS: { name: string; lngLat: [number, number] }[] = [
  { name: "Sevoke", lngLat: [88.4667, 26.896] },
  { name: "Gangtok", lngLat: [88.6138, 27.3389] },
  { name: "Guwahati", lngLat: [91.7362, 26.1445] },
  { name: "Silchar", lngLat: [92.7789, 24.8333] },
];

export default function MapView() {
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const bounds = new LngLatBounds();
    HUBS.forEach((hub) => bounds.extend(hub.lngLat));

    const map = new Map({
      container: container.current!,
      style: BASEMAP_STYLE,
      bounds,
      fitBoundsOptions: { padding: 80 },
      attributionControl: { compact: true },
    });
    map.addControl(new NavigationControl(), "bottom-right");

    for (const hub of HUBS) {
      const el = document.createElement("div");
      el.className = "rounded bg-cyan-400/90 px-1.5 py-0.5 text-[10px] font-semibold text-slate-950 shadow";
      el.textContent = hub.name;
      new Marker({ element: el }).setLngLat(hub.lngLat).addTo(map);
    }

    return () => map.remove();
  }, []);

  // maplibre-gl.css sets `position: relative` on the map container, so positioning lives on a wrapper.
  return (
    <div className="absolute inset-0">
      <div ref={container} className="h-full w-full" />
    </div>
  );
}
