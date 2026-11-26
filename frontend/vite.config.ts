import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

// The repo-root .env is shared with Django, so Vite reads it from there.
const envDir = fileURLToPath(new URL("..", import.meta.url));

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, envDir, "VITE_");
  const apiTarget = env.VITE_API_PROXY || "http://localhost:8000";

  return {
    envDir,
    plugins: [react(), tailwindcss()],
    worker: { format: "es" },
    server: {
      port: 5173,
      proxy: {
        "/api": { target: apiTarget, changeOrigin: true },
        "/ws": { target: apiTarget, changeOrigin: true, ws: true },
        "/media": { target: apiTarget, changeOrigin: true }, // field report photos
        "/basemap": { target: apiTarget, changeOrigin: true }, // cached map tiles (offline demo)
      },
    },
  };
});
