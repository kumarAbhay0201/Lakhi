"use client";

import { createAuthClient } from "@neon/auth/next";

export const authClient = createAuthClient();

/** Short-lived (15 min) JWT for calling the FastAPI backend, or null if signed out. */
export async function getBackendToken(): Promise<string | null> {
  const { data, error } = await authClient.getSession();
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
