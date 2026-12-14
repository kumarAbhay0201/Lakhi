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
  const { data, error } = await authClient.getSession({
    query: { disableCookieCache: true },
  });
  if (error) throw error;
  return data?.session.token ?? null;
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
