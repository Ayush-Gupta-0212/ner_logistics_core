import { useEffect, useState } from "react";

type Health = {
  status: "ok" | "degraded";
  database: { postgis?: string; pgrouting?: string | null; error?: string };
  redis: { ping?: boolean; version?: string; error?: string };
};

type WsState = "connecting" | "ok" | "failed";

function useHealth(intervalMs = 10_000) {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const res = await fetch("/api/health/");
        const body = (await res.json()) as Health;
        if (!cancelled) {
          setHealth(body);
          setError(null);
        }
      } catch (err) {
        if (!cancelled) setError(String(err));
      }
    };
    load();
    const id = setInterval(load, intervalMs);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [intervalMs]);

  return { health, error };
}

function useEchoSocket(): WsState {
  const [state, setState] = useState<WsState>("connecting");

  useEffect(() => {
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${scheme}://${location.host}/ws/echo/`);
    ws.onopen = () => ws.send(JSON.stringify({ probe: "control-tower" }));
    ws.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      setState(msg.type === "echo" ? "ok" : "failed");
    };
    ws.onerror = () => setState("failed");
    return () => ws.close();
  }, []);

  return state;
}

function Row({ label, ok, detail }: { label: string; ok: boolean | null; detail: string }) {
  const dot = ok === null ? "bg-amber-400" : ok ? "bg-emerald-400" : "bg-rose-500";
  return (
    <li className="flex items-center gap-2">
      <span className={`h-2 w-2 shrink-0 rounded-full ${dot}`} />
      <span className="w-24 text-slate-300">{label}</span>
      <span className="truncate text-slate-500">{detail}</span>
    </li>
  );
}

export default function HealthPanel() {
  const { health, error } = useHealth();
  const ws = useEchoSocket();
  const db = health?.database;
  const redis = health?.redis;

  return (
    <aside className="absolute right-4 top-4 w-72 rounded-xl border border-white/10 bg-slate-900/70 p-4 text-xs backdrop-blur">
      <h2 className="mb-2 font-semibold uppercase tracking-wide text-slate-400">System status</h2>
      <ul className="space-y-1.5">
        <Row label="API" ok={error ? false : health ? health.status === "ok" : null} detail={error ?? health?.status ?? "…"} />
        <Row label="PostGIS" ok={db ? Boolean(db.postgis) : null} detail={db?.postgis ?? db?.error ?? "…"} />
        <Row label="pgRouting" ok={db ? Boolean(db.pgrouting) : null} detail={db?.pgrouting ?? "missing"} />
        <Row label="Redis" ok={redis ? Boolean(redis.ping) : null} detail={redis?.version ?? redis?.error ?? "…"} />
        <Row label="WebSocket" ok={ws === "connecting" ? null : ws === "ok"} detail={ws} />
      </ul>
    </aside>
  );
}
