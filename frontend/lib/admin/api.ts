import { getBackendToken } from "../auth/client";

const API_URL = (process.env.NEXT_PUBLIC_API_URL || "").replace(/\/$/, "");

export class AdminApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

// The backend JWT lives 15 minutes. Reuse it until shortly before it expires so the
// auto-refresh timer does not hit the auth service on every request.
let cached: { token: string; expiresAt: number } | null = null;

function tokenExpiry(token: string): number {
  try {
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return typeof payload.exp === "number" ? payload.exp * 1000 : 0;
  } catch {
    return 0;
  }
}

async function bearer(forceNew = false): Promise<string> {
  if (!forceNew && cached && cached.expiresAt - Date.now() > 60_000) return cached.token;
  const token = await getBackendToken();
  if (!token) throw new AdminApiError(401, "Signed out.");
  cached = { token, expiresAt: tokenExpiry(token) };
  return token;
}

type Init = { method?: "GET" | "POST"; body?: unknown; signal?: AbortSignal };

export async function adminFetch<T>(path: string, init: Init = {}): Promise<T> {
  for (const forceNew of [false, true]) {
    const token = await bearer(forceNew);
    const response = await fetch(`${API_URL}/api/v1/admin${path}`, {
      method: init.method ?? "GET",
      headers: {
        Authorization: `Bearer ${token}`,
        ...(init.body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
      cache: "no-store",
      signal: init.signal,
    });
    if (response.status === 401 && !forceNew) continue; // expired token: fetch a fresh one once
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = typeof data?.detail === "string" ? data.detail : "Request failed.";
      throw new AdminApiError(response.status, detail);
    }
    return data as T;
  }
  throw new AdminApiError(401, "Signed out.");
}
