// Map requests go through the backend's basemap cache (/basemap/..., apps/core/basemap.py), so a map viewed once
// (or prepared with `manage.py warm_basemap`) still draws with no internet. Set VITE_BASEMAP_DIRECT=1 to skip it.

import type { RequestParameters } from "maplibre-gl";

const ROUTES: [string, string][] = [
  ["https://tiles.openfreemap.org/", "/basemap/ofm/"],
  ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/", "/basemap/terrain/"],
];

export function viaCache(url: string): RequestParameters {
  if (import.meta.env.VITE_BASEMAP_DIRECT) return { url };
  for (const [upstream, local] of ROUTES) {
    if (url.startsWith(upstream)) return { url: `${location.origin}${local}${url.slice(upstream.length)}` };
  }
  return { url };
}
