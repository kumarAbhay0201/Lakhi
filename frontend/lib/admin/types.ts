export type Access = "waitlist" | "active" | "suspended";
export type Plan = "free" | "pro" | "editors_pro";
export type Role = "super_admin" | "admin";

export type Page<T> = { items: T[]; total: number; page: number; page_size: number };
export type Period = { starts_at: string; resets_at: string };

export type Quota = { used: number; limit: number; remaining: number };

export type AdminUser = {
  id: string;
  email: string;
  display_name: string | null;
  plan_code: Plan;
  access_status: Access;
  created_at: string;
  access_changed_at: string | null;
  email_verified: boolean | null;
  banned: boolean;
  providers: string[];
  last_sign_in: string | null;
  open_jobs: number;
  last_job_at: string | null;
  ready_videos: number;
  quota: Record<string, Quota>;
  can_activate: boolean;
};

export type UsersResponse = Page<AdminUser> & { period: Period };

export type JobRow = {
  id: string;
  user_id: string;
  user_email: string;
  feature_code: string;
  status: string;
  stage: string | null;
  error_code: string | null;
  attempt_count: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration_seconds: number | null;
};

export type UserJob = Omit<JobRow, "user_id" | "user_email" | "duration_seconds">;
export type UserVideo = {
  id: string;
  status: string;
  size_bytes: number;
  duration_ms: number | null;
  width: number | null;
  height: number | null;
  created_at: string;
};

export type UserDetail = {
  user: AdminUser;
  period: Period;
  waiting_list: { created_at: string; approved_at: string | null } | null;
  jobs: UserJob[];
  videos: UserVideo[];
};

export type ActivityItem = {
  at: string;
  type: string;
  user_id: string | null;
  user_email: string;
  detail: string | null;
};
export type ActivityResponse = { items: ActivityItem[]; next_before: string | null };

export type Overview = {
  users: { total: number; active: number; waitlist: number; suspended: number; free: number; pro: number; editors_pro: number };
  waiting_list: { total: number; approved: number };
  jobs: { this_month: number; today: number; succeeded: number; failed: number; cancelled: number; open: number; success_rate: number | null };
  videos: { ready: number; stored_bytes: number };
  jobs_per_day: { day: string; created: number; succeeded: number; failed: number }[];
  period: Period;
  quota_limits: Record<string, number>;
};

export type Health = {
  queued: number;
  oldest_queued_seconds: number | null;
  processing: number;
  stale_processing: number;
  abandoned_uploads: number;
  failed_last_24h: number;
  videos_pending_delete: number;
  checked_at: string;
};

export type StorageInfo = {
  capacity_bytes: number;
  used_bytes: number;
  used_source: "measured" | "tracked";
  used_ratio: number | null;
  remaining_bytes: number;
  level: "ok" | "warn" | "critical" | "unknown";
  warn_ratio: number;
  critical_ratio: number;
  measured: { total_bytes: number; objects: number; staging_bytes: number; users_bytes: number; base_bytes: number; exports_bytes: number; truncated: boolean; measured_at: string } | null;
  tracked: { videos_count: number; videos_bytes: number; staged_bytes: number; pending_declared_bytes: number; total_bytes: number };
  problem: string | null;
  notes: string[];
};

export type WaitingRow = {
  id: string;
  email: string;
  name: string | null;
  joined_at: string;
  approved_at: string | null;
  approved_by_email: string | null;
  user_id: string | null;
  access_status: Access | "not_signed_in";
  plan_code: Plan | null;
  email_verified: boolean | null;
  has_google: boolean;
  has_jobs: boolean;
  can_activate: boolean;
};

export type AuditRow = {
  id: number;
  action: string;
  details: Record<string, unknown>;
  created_at: string;
  admin_email: string;
  target_user_id: string | null;
  target_email: string | null;
};

export type AccessResult = {
  results: { user_id: string; from: Access; to: Access; changed: boolean }[];
  changed: number;
};
