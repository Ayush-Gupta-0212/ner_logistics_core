import "maplibre-gl/dist/maplibre-gl.css";
import "./index.css";

import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";

// One Vite app, two front ends: the Control Tower at / and the field PWA at /field.
const FIELD = location.pathname.startsWith("/field");
const App = lazy(() => import("./App"));
const FieldApp = lazy(() => import("./field/FieldApp"));

if (FIELD) {
  const manifest = document.createElement("link");
  manifest.rel = "manifest";
  manifest.href = "/field.webmanifest";
  document.head.appendChild(manifest);
  const theme = document.createElement("meta");
  theme.name = "theme-color";
  theme.content = "#020617";
  document.head.appendChild(theme);
  registerServiceWorker();
}

function registerServiceWorker() {
  // Service workers need a secure context: https, or localhost. (On a phone over http://<laptop-ip>, see
  // docs/presentation/PRESENTING.md for the Chrome flag; the app still works online without one.)
  if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
  navigator.serviceWorker
    .register("/field-sw.js", { scope: "/field" })
    .then(() => navigator.serviceWorker.ready)
    .then((reg) => {
      // Hand the worker every file this visit loaded, so the next start works with no network at all.
      const send = () => {
        const urls = [location.href, ...performance.getEntriesByType("resource").map((e) => e.name)];
        reg.active?.postMessage({ type: "cache-urls", urls });
      };
      if (document.readyState === "complete") window.setTimeout(send, 1500);
      else window.addEventListener("load", () => window.setTimeout(send, 1500));
      window.setTimeout(send, 8000); // again after the map and lazy chunks have loaded
    })
    .catch(() => undefined);
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Suspense fallback={null}>{FIELD ? <FieldApp /> : <App />}</Suspense>
  </StrictMode>,
);
