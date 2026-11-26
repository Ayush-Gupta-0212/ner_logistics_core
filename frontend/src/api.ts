// Small fetch wrapper: JSON in/out, JWT for control-room actions (refreshed once on 401).

const TOKEN_KEY = "ner.auth";

interface Tokens {
  access: string;
  refresh: string;
  username: string;
}

function loadTokens(): Tokens | null {
  try {
    const raw = sessionStorage.getItem(TOKEN_KEY);
    return raw ? (JSON.parse(raw) as Tokens) : null;
  } catch {
    return null;
  }
}

let tokens: Tokens | null = loadTokens();

function saveTokens(next: Tokens | null) {
  tokens = next;
  try {
    if (next) sessionStorage.setItem(TOKEN_KEY, JSON.stringify(next));
    else sessionStorage.removeItem(TOKEN_KEY);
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

async function request<T>(method: string, url: string, body?: unknown, retried = false): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (tokens) headers.Authorization = `Bearer ${tokens.access}`;
  const res = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  if (res.status === 401 && tokens && !retried) {
    if (await refresh()) return request<T>(method, url, body, true);
    saveTokens(null);
  }
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    const detail = data?.detail ?? (typeof data === "object" ? JSON.stringify(data) : text);
    throw new ApiError(res.status, detail || res.statusText);
  }
  return data as T;
}

async function refresh(): Promise<boolean> {
  if (!tokens) return false;
  const res = await fetch("/api/auth/token/refresh/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh: tokens.refresh }),
  });
  if (!res.ok) return false;
  const data = await res.json();
  saveTokens({ ...tokens, access: data.access });
  return true;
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
  get: <T>(url: string) => request<T>("GET", url),
  post: <T>(url: string, body?: unknown) => request<T>("POST", url, body ?? {}),
};
