import { useState } from "react";

import { login, logout } from "../api";
import { panel } from "../format";
import { useStore } from "../store";

export default function LoginDialog({ onClose }: { onClose: () => void }) {
  const user = useStore((s) => s.user);
  const set = useStore((s) => s.set);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      set({ user: await login(username, password) });
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="pointer-events-auto absolute inset-0 z-40 flex items-center justify-center bg-black/50" onClick={onClose}>
      <div className={`${panel} w-80 p-4`} onClick={(e) => e.stopPropagation()}>
        {user ? (
          <>
            <h2 className="text-base font-semibold text-slate-100">Signed in as {user}</h2>
            <p className="mt-1 text-[13px] text-slate-400">Control-room actions are enabled on this screen.</p>
            <div className="mt-3 flex justify-end gap-2">
              <button className="rounded-md px-3 py-1.5 text-[13px] text-slate-300" onClick={onClose}>Close</button>
              <button
                className="rounded-md bg-rose-600 px-3 py-1.5 text-[13px] font-semibold text-white"
                onClick={() => {
                  logout();
                  set({ user: null });
                  onClose();
                }}
              >
                Sign out
              </button>
            </div>
          </>
        ) : (
          <form onSubmit={submit}>
            <h2 className="text-base font-semibold text-slate-100">Control-room sign in</h2>
            <p className="mt-1 text-[12px] text-slate-400">Needed to change road status and run demo scenarios.</p>
            <input
              autoFocus
              className="mt-3 w-full rounded-md border border-white/10 bg-slate-900 px-2 py-1.5 text-sm text-slate-100"
              placeholder="Username"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
            />
            <input
              type="password"
              className="mt-2 w-full rounded-md border border-white/10 bg-slate-900 px-2 py-1.5 text-sm text-slate-100"
              placeholder="Password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            {error && <p className="mt-2 text-xs text-rose-300">{error}</p>}
            <div className="mt-3 flex justify-end gap-2">
              <button type="button" className="rounded-md px-3 py-1.5 text-[13px] text-slate-300" onClick={onClose}>Cancel</button>
              <button type="submit" disabled={busy} className="rounded-md bg-cyan-500 px-3 py-1.5 text-[13px] font-semibold text-slate-950 disabled:opacity-50">
                Sign in
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
