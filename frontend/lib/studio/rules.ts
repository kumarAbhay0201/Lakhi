/**
 * The upload rules, in one place. They mirror backend/app/job_rules.py so people get
 * instant, specific errors; the API re-checks everything, so these are convenience only.
 */

export const ALLOWED_EXTENSIONS = [".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi"] as const;
export const LANGUAGES = [
  { code: "en", label: "English" },
  { code: "de", label: "German" },
  { code: "fr", label: "French" },
  { code: "es", label: "Spanish" },
  { code: "it", label: "Italian" },
  { code: "nl", label: "Dutch" },
] as const;

export type Limits = {
  max_clips: number;
  max_clip_bytes: number;
  max_total_bytes: number;
  max_total_seconds: number;
};

export const DEFAULT_LIMITS: Limits = {
  max_clips: 10,
  max_clip_bytes: 500 * 1024 * 1024,
  max_total_bytes: 1536 * 1024 * 1024,
  max_total_seconds: 180,
};

export type ClipInfo = { name: string; size: number; durationSeconds: number | null };

export function extensionOf(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot < 0 ? "" : name.slice(dot).toLowerCase();
}

/** Clips are sent as 1.mp4, 2.mov ... in the order shown, so the naming rule cannot be broken. */
export function uploadName(index: number, originalName: string): string {
  return `${index + 1}${extensionOf(originalName)}`;
}

export type RuleResult = {
  ok: boolean;
  general: string[]; // problems with the batch as a whole
  perClip: (string | null)[]; // problem with each clip, by index
  totalBytes: number;
  totalSeconds: number; // known durations only
  unknownDurations: number;
};

const mb = (bytes: number) => Math.round(bytes / (1024 * 1024));

export function checkClips(clips: ClipInfo[], limits: Limits = DEFAULT_LIMITS): RuleResult {
  const general: string[] = [];
  const perClip: (string | null)[] = clips.map((clip) => {
    if (!(ALLOWED_EXTENSIONS as readonly string[]).includes(extensionOf(clip.name))) {
      return `Unsupported type. Use ${ALLOWED_EXTENSIONS.join(", ")}.`;
    }
    if (clip.size <= 0) return "This file is empty.";
    if (clip.size > limits.max_clip_bytes) return `Larger than the ${mb(limits.max_clip_bytes)} MB limit per clip.`;
    return null;
  });

  if (clips.length === 0) general.push("Add at least one clip.");
  if (clips.length > limits.max_clips) general.push(`At most ${limits.max_clips} clips are allowed.`);

  const totalBytes = clips.reduce((sum, c) => sum + c.size, 0);
  if (totalBytes > limits.max_total_bytes) {
    general.push(`Together the files are larger than ${mb(limits.max_total_bytes)} MB.`);
  }

  const known = clips.filter((c) => c.durationSeconds !== null);
  const totalSeconds = known.reduce((sum, c) => sum + (c.durationSeconds ?? 0), 0);
  if (totalSeconds > limits.max_total_seconds) {
    general.push(`The clips total ${formatClock(totalSeconds)}; the limit is ${formatClock(limits.max_total_seconds)}.`);
  }

  return {
    ok: clips.length > 0 && general.length === 0 && perClip.every((p) => p === null),
    general,
    perClip,
    totalBytes,
    totalSeconds,
    unknownDurations: clips.length - known.length,
  };
}

export function formatClock(seconds: number): string {
  const total = Math.round(seconds);
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

export function formatSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(bytes < 100 * 1024 ** 2 ? 1 : 0)} MB`;
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}

/** Pre-fill the caption language from the browser when it is one of ours. */
export function guessLanguage(browserLanguage: string | undefined): string {
  const code = (browserLanguage || "en").slice(0, 2).toLowerCase();
  return LANGUAGES.some((l) => l.code === code) ? code : "en";
}

/** Plain-language text for a job's stage and for the error codes the worker will use. */
export const STAGE_TEXT: Record<string, string> = {
  validating: "Checking your clips",
  normalising: "Preparing your video",
  transcribing: "Listening to the speech",
  captioning: "Writing captions",
  encoding: "Rendering",
  finalising: "Almost done",
};

export const ERROR_TEXT: Record<string, string> = {
  no_audio: "We couldn't find any speech to caption.",
  too_long: "The clips were longer than 3 minutes in total.",
  unreadable_media: "One of the files could not be read. Try exporting it again.",
  worker_timeout: "That took longer than expected. Please try again.",
  processing_failed: "Something went wrong while making your video. Please try again.",
  upload_failed: "We made your video but couldn't save it. Your connection to storage was interrupted, so please try again.",
  render_failed: "We couldn't render this video. Please try again.",
  video_missing: "This video is no longer available.",
  cancelled_by_user: "You cancelled this video.",
  upload_expired: "The upload took too long. Please start again.",
};
