"use client";

import { createAuthClient } from "@neon/auth/next";

export const authClient = createAuthClient();

/**
 * Short-lived (15 min) JWT for calling the FastAPI backend, or null if signed out.
 *
 * `disableCookieCache` is required: when the auth proxy answers from its cached
 * session_data cookie it omits the `set-auth-jwt` header, so `session.token`
 * would be the opaque session token instead of a JWT and the backend would
 * reject it with a 401.
 */
export async function getBackendToken(): Promise<string | null> {
  // The auth client keeps its own in-memory session cache and answers getSession from it
  // whatever the query says. If an earlier call (for example the avatar lookup) cached a
  // response without the JWT header, the token here would be the opaque session token and
  // the backend would answer 401. "X-Force-Fetch" makes the client skip that cache.
  const { data, error } = await authClient.getSession({
    query: { disableCookieCache: true },
    fetchOptions: { headers: { "X-Force-Fetch": "1" } },
  });
  if (error) throw error;
  const token = data?.session.token ?? null;
  if (token && token.split(".").length !== 3) {
    throw new Error("Could not get a sign-in token. Please sign in again.");
  }
  return token;
}

export async function registerForWaitingList(token: string): Promise<string> {
  const apiUrl = process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "";
  const response = await fetch(`${apiUrl}/api/v1/waiting-list/google`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
  });
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(body?.detail || "Could not join the waiting list.");
  }
  return body?.message || "Successfully joined the waiting list.";
}

export type SessionUser = { name: string; email: string; image: string | null };

/** The signed-in user (cookie-cached session is fine: no JWT is needed for display). */
export async function getSessionUser(): Promise<SessionUser | null> {
  const { data } = await authClient.getSession();
  const user = data?.user;
  if (!user) return null;
  return { name: user.name || user.email, email: user.email, image: user.image ?? null };
}

export async function signOut(): Promise<void> {
  await authClient.signOut();
}
