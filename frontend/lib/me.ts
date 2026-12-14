import { apiFetch } from "./api";

export type AccessStatus = "waitlist" | "active" | "suspended";

export type Me = {
  access_status: AccessStatus;
  plan_code: "free" | "pro" | "editors_pro";
  admin_role: "super_admin" | "admin" | null;
  quota: Record<string, { used: number; limit: number; remaining: number }>;
  period: { starts_at: string; resets_at: string };
  open_jobs: number;
  ready_videos: number;
  limits: { max_clips: number; max_clip_bytes: number; max_total_bytes: number; max_total_seconds: number };
};

export function fetchMe(): Promise<Me> {
  return apiFetch<Me>("/me");
}
