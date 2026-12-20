import { ApiError, apiFetch } from "../api";
import type { Line, Look } from "../review/captions";

export type UploadTarget = {
  kind: string;
  clip_number: number | null;
  filename: string;
  url: string;
  method: string;
  headers: Record<string, string>;
};
export type CreateJobResponse = { job_id: string; status: string; expires_in_seconds: number; uploads: UploadTarget[] };
export type JobStatus = {
  job_id: string;
  feature_code: string;
  status: "awaiting_upload" | "queued" | "processing" | "succeeded" | "failed" | "cancelled";
  stage: string | null;
  progress: number | null;
  error_code: string | null;
  video_id: string | null;
  created_at: string;
  finished_at: string | null;
};
export type RecentJob = Omit<JobStatus, "feature_code"> & { feature_code: string };
export type VideoItem = {
  id: string;
  filename: string;
  title: string | null;
  size_bytes: number | null;
  duration_ms: number | null;
  width: number | null;
  height: number | null;
  created_at: string;
};

export const createJob = (language: string, clips: { filename: string; size_bytes: number }[], projectName?: string) =>
  apiFetch<CreateJobResponse>("/jobs", {
    method: "POST",
    body: { feature_code: "auto_caption", language, clips, ...(projectName ? { project_name: projectName } : {}) },
  });
export const startJob = (id: string) => apiFetch<JobStatus>(`/jobs/${id}/start`, { method: "POST" });
export const getJob = (id: string) => apiFetch<JobStatus>(`/jobs/${id}`);
export const cancelJob = (id: string) => apiFetch<JobStatus>(`/jobs/${id}/cancel`, { method: "POST" });
export const recentJobs = () => apiFetch<{ jobs: RecentJob[] }>("/jobs?limit=5");
export const listVideos = () => apiFetch<{ videos: VideoItem[] }>("/videos");
export const downloadLink = (id: string, inline = false) =>
  apiFetch<{ url: string }>(`/videos/${id}/download${inline ? "?inline=true" : ""}`);

export type CaptionsData = {
  name: string;
  duration: number;
  look: Look;
  lines: Line[];
  revision: number;
  exported_revision: number | null;
  video_url: string;
};
export const getCaptions = (id: string) => apiFetch<CaptionsData>(`/videos/${id}/captions`);
export const createExport = (id: string) => apiFetch<JobStatus>(`/videos/${id}/export`, { method: "POST" });
export const saveCaptions = (id: string, body: { lines: Line[]; look: Look; revision: number }) =>
  apiFetch<{ revision: number }>(`/videos/${id}/captions`, { method: "PUT", body });

/** "raj_shamani-final.mp4" becomes "raj shamani final": the project name shown on a tile. */
export function projectName(filename: string): string {
  const stem = filename.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").trim();
  return stem || "Untitled video";
}

/** Turn an API error into a sentence a person can act on. */
export function friendlyError(error: unknown): string {
  if (!(error instanceof ApiError)) return "Something went wrong. Please try again.";
  switch (error.status) {
    case 401: return "Your session expired. Please sign in again.";
    case 403: return error.message.startsWith("Monthly") ? "You've used all your videos for this month." : error.message;
    case 409: return error.message;
    case 410: return "That took too long. Please start again.";
    case 429: return error.message || "You already have a video in progress.";
    case 502:
    case 503: return "Uploads are temporarily unavailable. Please try again in a minute.";
    default: return error.message || "Something went wrong. Please try again.";
  }
}
