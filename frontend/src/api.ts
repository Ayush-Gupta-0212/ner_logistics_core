// Small fetch wrapper: JSON in/out, JWT (refreshed once on 401).
// The control tower keeps its sign-in per browser tab (sessionStorage). The field app (/field) keeps it on the
// device (localStorage) so a phone can flush its offline queue days later without signing in again.

const FIELD = typeof location !== "undefined" && location.pathname.startsWith("/field");
const TOKEN_KEY = FIELD ? "ner.field.auth" : "ner.auth";

interface Tokens {
  access: string;
  refresh: string;
  username: string;
}

function store(): Storage | null {
  try {
    return FIELD ? localStorage : sessionStorage;
  } catch {
    return null;
  }
}

function loadTokens(): Tokens | null {
  try {
    const raw = store()?.getItem(TOKEN_KEY);
    return raw ? (JSON.parse(raw) as Tokens) : null;
  } catch {
    return null;
  }
}

let tokens: Tokens | null = loadTokens();

function saveTokens(next: Tokens | null) {
  tokens = next;
  try {
    if (next) store()?.setItem(TOKEN_KEY, JSON.stringify(next));
    else store()?.removeItem(TOKEN_KEY);
  } catch {
    // storage unavailable (private mode): keep tokens in memory only
  }
}

export function currentUser(): string | null {
  return tokens?.username ?? null;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function send<T>(method: string, url: string, body: BodyInit | undefined, json: boolean, retried = false): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (json && body !== undefined) headers["Content-Type"] = "application/json";
  if (tokens) headers.Authorization = `Bearer ${tokens.access}`;
  const res = await fetch(url, { method, headers, body });
  if (res.status === 401 && tokens && !retried) {
    if (await refresh()) return send<T>(method, url, body, json, true);
    // Refresh failed (expired after weeks offline, or revoked). Forget the tokens but nothing else:
    // queued field reports stay on the device until someone signs in again.
    saveTokens(null);
  }
  const text = await res.text();
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    const detail = data?.detail ?? (typeof data === "object" ? JSON.stringify(data) : text);
    throw new ApiError(res.status, detail || res.statusText);
  }
  return data as T;
}

async function refresh(): Promise<boolean> {
  if (!tokens) return false;
  try {
    const res = await fetch("/api/auth/token/refresh/", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh: tokens.refresh }),
    });
    if (!res.ok) return false;
    const data = await res.json();
    saveTokens({ ...tokens, access: data.access, refresh: data.refresh ?? tokens.refresh });
    return true;
  } catch {
    return false; // offline: keep the tokens, try again later
  }
}

export async function login(username: string, password: string): Promise<string> {
  const res = await fetch("/api/auth/token/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) throw new ApiError(res.status, "Wrong username or password");
  const data = await res.json();
  saveTokens({ access: data.access, refresh: data.refresh, username });
  return username;
}

export function logout() {
  saveTokens(null);
}

export const api = {
  get: <T>(url: string) => send<T>("GET", url, undefined, true),
  post: <T>(url: string, body?: unknown) => send<T>("POST", url, JSON.stringify(body ?? {}), true),
  putForm: <T>(url: string, form: FormData) => send<T>("PUT", url, form, false),
};
