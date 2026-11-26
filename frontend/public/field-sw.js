/* NER field app service worker (scope /field). Plain JS so it works the same with `vite` and `vite build`.
 *
 * - App files (same origin): network first, cached copy when offline. The page also sends the list of every
 *   file it loaded ("cache-urls"), so the second start works with no network at all.
 * - Read-only API data the app needs offline (corridors, sections, my reports, trips): network first, cache
 *   fallback. Writes are never cached: the app's own outbox (IndexedDB) handles them.
 * - Map style, fonts and tiles from other hosts: cache first.
 * - Background Sync ("ner-field-sync", Chromium): wakes the open app to send its outbox.
 */
const SHELL = "ner-field-shell-v2";
const DATA = "ner-field-data-v2";
const TILES = "ner-field-tiles-v1";
const KEEP = [SHELL, DATA, TILES];
const DATA_PATHS = ["/api/corridors/", "/api/network/sections/", "/api/incidents/mine/", "/api/fleet/trips/", "/api/me/"];
const TILE_HOSTS = /openfreemap\.org$|elevation-tiles-prod|amazonaws\.com$/;

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(SHELL)
      .then((cache) => cache.addAll(["/field", "/field.webmanifest", "/icons/field-192.png", "/icons/field-512.png"]))
      .catch(() => undefined)
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("ner-field-") && !KEEP.includes(k)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "cache-urls") event.waitUntil(cacheUrls(event.data.urls || []));
});

self.addEventListener("sync", (event) => {
  if (event.tag === "ner-field-sync") {
    event.waitUntil(self.clients.matchAll({ type: "window" }).then((clients) => clients.forEach((c) => c.postMessage({ type: "sync" }))));
  }
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  if ((req.headers.get("accept") || "").includes("text/x-vite-ping")) return; // let Vite see the server is really gone
  const url = new URL(req.url);
  if (url.origin === self.location.origin) {
    if (url.pathname.startsWith("/ws/")) return;
    if (req.mode === "navigate") return event.respondWith(networkFirst(req, SHELL, "/field"));
    if (url.pathname.startsWith("/api/")) {
      if (DATA_PATHS.some((p) => url.pathname.startsWith(p))) event.respondWith(networkFirst(req, DATA));
      return;
    }
    return event.respondWith(networkFirst(req, SHELL));
  }
  if (TILE_HOSTS.test(url.hostname)) event.respondWith(cacheFirst(req, TILES));
});

function withTimeout(promise, ms) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("timeout")), ms);
    promise.then((v) => { clearTimeout(timer); resolve(v); }, (e) => { clearTimeout(timer); reject(e); });
  });
}

async function networkFirst(req, cacheName, fallbackUrl) {
  const cache = await caches.open(cacheName);
  try {
    const res = await withTimeout(fetch(req), 5000);
    if (res.ok) {
      cache.put(req, res.clone());
      if (fallbackUrl) cache.put(fallbackUrl, res.clone());
    }
    return res;
  } catch (err) {
    // ignoreVary: the dev server answers with "Vary: Origin", and module scripts send an Origin header that the
    // cache-warming fetches don't, so an exact match would miss.
    const hit = (await cache.match(req, { ignoreVary: true })) || (fallbackUrl && (await cache.match(fallbackUrl, { ignoreVary: true })));
    if (hit) return hit;
    throw err;
  }
}

async function cacheFirst(req, cacheName) {
  const cache = await caches.open(cacheName);
  const hit = await cache.match(req, { ignoreVary: true });
  if (hit) return hit;
  const res = await fetch(req);
  if (res.ok || res.type === "opaque") cache.put(req, res.clone());
  return res;
}

async function cacheUrls(urls) {
  const shell = await caches.open(SHELL);
  const tiles = await caches.open(TILES);
  await Promise.all(
    urls.map(async (u) => {
      try {
        const url = new URL(u);
        const same = url.origin === self.location.origin;
        if (same && (url.pathname.startsWith("/api/") || url.pathname.startsWith("/ws/"))) return;
        if (!same && !TILE_HOSTS.test(url.hostname)) return;
        const cache = same ? shell : tiles;
        if (await cache.match(u, { ignoreVary: true })) return;
        const res = await fetch(u);
        if (res.ok) await cache.put(u, res);
      } catch (e) {
        // best effort
      }
    }),
  );
}
