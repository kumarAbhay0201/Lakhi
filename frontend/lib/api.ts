import { getBackendToken } from "./auth/client";

const API_URL = (process.env.NEXT_PUBLIC_API_URL || "").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

// The backend JWT lives 15 minutes. Reuse it until shortly before it expires so timers
// and polling do not hit the auth service on every request.
let cached: { token: string; expiresAt: number } | null = null;

function tokenExpiry(token: string): number {
  try {
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return typeof payload.exp === "number" ? payload.exp * 1000 : 0;
  } catch {
    return 0;
  }
}

let inflight: Promise<string> | null = null;

async function bearer(forceNew = false): Promise<string> {
  if (!forceNew && cached && cached.expiresAt - Date.now() > 60_000) return cached.token;
  // Calls made at the same moment (page and account menu) share one token request.
  inflight ??= (async () => {
    try {
      const token = await getBackendToken();
      if (!token) throw new ApiError(401, "Signed out.");
      cached = { token, expiresAt: tokenExpiry(token) };
      return token;
    } finally {
      inflight = null;
    }
  })();
  return inflight;
}

export function clearApiToken(): void {
  cached = null;
}

type Init = { method?: "GET" | "POST" | "PUT"; body?: unknown; signal?: AbortSignal };

/** Authenticated call to `/api/v1<path>`. Retries once with a fresh token on 401. */
export async function apiFetch<T>(path: string, init: Init = {}): Promise<T> {
  for (const forceNew of [false, true]) {
    const token = await bearer(forceNew);
    const response = await fetch(`${API_URL}/api/v1${path}`, {
      method: init.method ?? "GET",
      headers: {
        Authorization: `Bearer ${token}`,
        ...(init.body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
      cache: "no-store",
      signal: init.signal,
    });
    if (response.status === 401 && !forceNew) continue;
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = typeof data?.detail === "string" ? data.detail : "Request failed.";
      throw new ApiError(response.status, detail);
    }
    return data as T;
  }
  throw new ApiError(401, "Signed out.");
}
