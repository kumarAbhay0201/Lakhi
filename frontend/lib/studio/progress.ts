import type { JobStatus } from "./api";

/** The first part of the bar is the upload; the rest follows the worker's own 0 to 100. */
export const UPLOAD_SHARE = 20;

type Job = Pick<JobStatus, "status" | "progress"> | null;

/** Percent for the "Make captions" frame: upload, then waiting, then the worker's real progress. Never reaches 100 until done. */
export function captionPercent(phase: "working" | "processing" | "done" | "failed", upload: number, job: Job): number {
  if (phase === "done") return 100;
  if (phase === "working") return Math.round(clamp(upload) * UPLOAD_SHARE);
  if (!job || job.status === "queued" || job.status === "awaiting_upload") return UPLOAD_SHARE;
  const worker = clamp((job.progress ?? 0) / 100);
  return Math.min(99, UPLOAD_SHARE + Math.round((100 - UPLOAD_SHARE) * worker));
}

/** Percent for the export dialog: small while it waits for a renderer, then the worker's progress. */
export function exportPercent(job: Job): number {
  if (!job) return 0;
  if (job.status === "succeeded") return 100;
  if (job.status === "queued") return 2;
  return Math.min(99, Math.max(3, job.progress ?? 0));
}

const clamp = (n: number) => Math.max(0, Math.min(1, n));
