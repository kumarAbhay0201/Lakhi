"use client";

import { fetchMe } from "../me";
import { getBackendToken, registerForWaitingList } from "./client";

export type SignInOutcome =
  | { kind: "active" }
  | { kind: "waitlist"; message: string }
  | { kind: "suspended" }
  | { kind: "unknown" };

const PENDING_KEY = "sublimer.signin.pending";

/** Remember that a Google sign-in was started, so any page we land on can finish the routing. */
export function markSignInPending() {
  try { sessionStorage.setItem(PENDING_KEY, "1"); } catch { /* private mode */ }
}
export function isSignInPending(): boolean {
  try { return sessionStorage.getItem(PENDING_KEY) === "1"; } catch { return false; }
}
export function clearSignInPending() {
  try { sessionStorage.removeItem(PENDING_KEY); } catch { /* ignore */ }
}

/**
 * Make sure the signed-in person is registered, then decide where they belong.
 * A failed access lookup is "unknown", never "waitlist".
 */
export async function resolveSignIn(): Promise<SignInOutcome> {
  const token = await getBackendToken();
  if (!token) return { kind: "unknown" };
  const message = await registerForWaitingList(token);
  const me = await fetchMe().catch(() => null);
  if (!me) return { kind: "unknown" };
  if (me.access_status === "active") return { kind: "active" };
  if (me.access_status === "suspended") return { kind: "suspended" };
  return { kind: "waitlist", message };
}
