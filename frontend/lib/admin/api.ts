import { ApiError, apiFetch } from "../api";

/** Kept as a named export so admin pages read naturally. */
export const AdminApiError = ApiError;
export type AdminApiError = ApiError;

export function adminFetch<T>(
  path: string,
  init: { method?: "GET" | "POST"; body?: unknown; signal?: AbortSignal } = {},
): Promise<T> {
  return apiFetch<T>(`/admin${path}`, init);
}
