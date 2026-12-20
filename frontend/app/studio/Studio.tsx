"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ApiError } from "../../lib/api";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import {
  cancelJob, createJob, downloadLink, friendlyError, getJob, listVideos, projectName, recentJobs, startJob,
  type CreateJobResponse, type JobStatus, type VideoItem,
} from "../../lib/studio/api";
import {
  checkClips, ERROR_TEXT, formatClock, formatSize, guessLanguage, LANGUAGES, STAGE_TEXT, uploadName,
} from "../../lib/studio/rules";
import { readDuration, uploadFile } from "../../lib/studio/upload";
import type { Me } from "../../lib/me";
import FilePicker, { type Picked } from "./FilePicker";
import FramedProgress, { FrameBorder } from "./FrameProgress";
import { captionPercent } from "../../lib/studio/progress";

type Phase = "picking" | "working" | "processing" | "done" | "failed";
const UPLOAD_PARALLEL = 2;

export default function Studio({ me, onMeChange, chip }: { me: Me; onMeChange: () => void; chip: ReactNode }) {
  const quota = me.quota.auto_caption;
  const [files, setFiles] = useState<Picked[]>([]);
  const [language, setLanguage] = useState("en");
  const [name, setName] = useState("");
  const router = useRouter();
  const [phase, setPhase] = useState<Phase>("picking");
  const [step, setStep] = useState("");
  const [progress, setProgress] = useState<Record<number, number>>({});
  const [failedClips, setFailedClips] = useState<number[]>([]);
  const [jobId, setJobId] = useState<string | null>(null);
  const [status, setStatus] = useState<JobStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [staleUpload, setStaleUpload] = useState<string | null>(null);
  const [videoRefresh, setVideoRefresh] = useState(0);
  const [sheet, setSheet] = useState(false);
  const [videos, setVideos] = useState<VideoItem[] | null>(null);
  const [videosError, setVideosError] = useState<string | null>(null);
  const [previews, setPreviews] = useState<Record<string, { url?: string; err?: string }>>({});
  const created = useRef<CreateJobResponse | null>(null);
  const aborter = useRef<AbortController | null>(null);
  const peak = useRef(0); // the shown percentage only ever goes up
  const filesRef = useRef<Picked[]>([]);
  filesRef.current = files;

  useEffect(() => setLanguage(guessLanguage(navigator.language)), []);

  useEffect(() => {
    let cancelled = false;
    listVideos()
      .then((r) => { if (!cancelled) { setVideos(r.videos.slice(0, 5)); setVideosError(null); } })
      .catch((e) => { if (!cancelled) setVideosError(friendlyError(e)); });
    return () => { cancelled = true; };
  }, [videoRefresh]);

  // Preview frames: a short-lived inline link per video, shown as the first frame of a muted <video>.
  useEffect(() => {
    if (!videos) return;
    let cancelled = false;
    videos.forEach((v) => {
      if (previews[v.id]) return;
      downloadLink(v.id, true)
        .then(({ url }) => { if (!cancelled) setPreviews((p) => ({ ...p, [v.id]: { url } })); })
        .catch((e) => {
          if (cancelled) return;
          console.error("studio: preview link failed", e);
          setPreviews((p) => ({ ...p, [v.id]: { err: e instanceof ApiError ? `link ${e.status}` : "link failed" } }));
        });
    });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [videos]);

  // Escape closes the panel, except while clips are uploading.
  useEffect(() => {
    if (!sheet) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && phase !== "working") closeSheet(); };
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => { document.removeEventListener("keydown", onKey); document.body.style.overflow = ""; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sheet, phase]);

  // Pick up a video already in progress (page reload, second tab).
  useEffect(() => {
    let cancelled = false;
    recentJobs()
      .then(({ jobs }) => {
        if (cancelled) return;
        const open = jobs.find((j) => j.status === "queued" || j.status === "processing");
        if (open) {
          setJobId(open.job_id);
          setStatus(open as JobStatus);
          setPhase("processing");
        } else {
          const incomplete = jobs.find((j) => j.status === "awaiting_upload");
          if (incomplete) setStaleUpload(incomplete.job_id);
        }
      })
      .catch(() => undefined);
    return () => { cancelled = true; };
  }, []);

  // Warn before closing the tab while files are still uploading.
  useEffect(() => {
    if (phase !== "working") return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [phase]);

  const result = checkClips(
    files.map((f) => ({ name: f.file.name, size: f.file.size, durationSeconds: f.durationSeconds ?? null })),
    me.limits,
  );
  const outOfQuota = !quota || quota.remaining <= 0;

  const addFiles = useCallback((list: File[]) => {
    const picked: Picked[] = list.map((file) => ({ id: crypto.randomUUID(), file, durationSeconds: undefined }));
    setFiles((current) => [...current, ...picked]);
    picked.forEach((p) =>
      readDuration(p.file).then((d) =>
        setFiles((current) => current.map((f) => (f.id === p.id ? { ...f, durationSeconds: d } : f))),
      ),
    );
  }, []);
  const moveFile = (i: number, delta: -1 | 1) =>
    setFiles((cur) => {
      const next = [...cur];
      [next[i], next[i + delta]] = [next[i + delta], next[i]];
      return next;
    });
  const removeFile = (i: number) => setFiles((cur) => cur.filter((_, k) => k !== i));

  function closeSheet() {
    if (phase === "done" || phase === "failed") reset();
    setSheet(false);
  }

  async function downloadVideo(id: string) {
    try {
      // The link lives 5 minutes, so it is fetched on click and never stored.
      const { url } = await downloadLink(id);
      window.location.assign(url);
    } catch (e) {
      setVideosError(friendlyError(e));
    }
  }

  function reset() {
    aborter.current?.abort();
    aborter.current = null;
    created.current = null;
    setFiles([]);
    setProgress({});
    setFailedClips([]);
    setJobId(null);
    setStatus(null);
    setError(null);
    setStep("");
    setName("");
    peak.current = 0;
    setPhase("picking");
  }

  async function uploadClips(job: CreateJobResponse, clipNumbers: number[]) {
    const controller = new AbortController();
    aborter.current = controller;
    const queue = [...clipNumbers];
    const failed: number[] = [];
    async function worker() {
      for (let n = queue.shift(); n !== undefined; n = queue.shift()) {
        const target = job.uploads.find((u) => u.clip_number === n);
        const picked = filesRef.current[n - 1];
        if (!target || !picked) continue;
        try {
          await uploadFile(target.url, picked.file, target.headers, (loaded, total) =>
            setProgress((p) => ({ ...p, [n]: total ? loaded / total : 0 })), controller.signal);
        } catch {
          if (controller.signal.aborted) return;
          failed.push(n);
        }
      }
    }
    await Promise.all(Array.from({ length: UPLOAD_PARALLEL }, worker));
    return { failed, aborted: controller.signal.aborted };
  }

  async function startProcessing(id: string) {
    setStep("Starting…");
    try {
      const started = await startJob(id);
      setStatus(started);
      setPhase("processing");
      onMeChange();
    } catch (e) {
      setError(friendlyError(e));
      setStep("");
    }
  }

  async function submit() {
    setError(null);
    setProgress({});
    setFailedClips([]);
    setPhase("working");
    setStep("Creating your job…");
    try {
      const job = await createJob(
        language,
        files.map((f, i) => ({ filename: uploadName(i, f.file.name), size_bytes: f.file.size })),
        name.trim(),
      );
      created.current = job;
      setJobId(job.job_id);
      setStep("Uploading your clips…");
      const { failed, aborted } = await uploadClips(job, job.uploads.map((u) => u.clip_number!).filter(Boolean));
      if (aborted) return; // the person cancelled: do not start the job
      if (failed.length) {
        setFailedClips(failed.sort((a, b) => a - b));
        setStep("");
        setError("Some clips didn't upload. Check your connection and retry.");
        return;
      }
      await startProcessing(job.job_id);
    } catch (e) {
      setError(friendlyError(e));
      setPhase("picking");
      onMeChange();
    }
  }

  async function retryFailed() {
    if (!created.current) return;
    setError(null);
    setStep("Uploading your clips…");
    const { failed, aborted } = await uploadClips(created.current, failedClips);
    if (aborted) return;
    if (failed.length) {
      setFailedClips(failed);
      setStep("");
      setError("Some clips still didn't upload.");
      return;
    }
    setFailedClips([]);
    await startProcessing(created.current.job_id);
  }

  async function cancel() {
    const id = jobId;
    reset();
    if (id) await cancelJob(id).catch(() => undefined);
    onMeChange();
  }

  async function discardStale() {
    if (staleUpload) await cancelJob(staleUpload).catch(() => undefined);
    setStaleUpload(null);
    onMeChange();
  }

  // Poll while a video is being made. Slows down after two minutes and pauses on hidden tabs.
  useEffect(() => {
    if (phase !== "processing" || !jobId) return;
    let stop = false;
    let timer: number | undefined;
    const begun = Date.now();
    async function tick() {
      if (stop) return;
      if (document.hidden) { timer = window.setTimeout(tick, 2000); return; }
      try {
        const s = await getJob(jobId!);
        if (stop) return;
        setStatus(s);
        if (s.status === "succeeded") {
          setPhase("done"); setVideoRefresh((k) => k + 1); onMeChange();
          if (s.video_id) router.push(`/studio/reviewroom/${s.video_id}`);
          return;
        }
        if (s.status === "failed" || s.status === "cancelled") { setPhase("failed"); onMeChange(); return; }
      } catch { /* keep trying; a blip should not end the wait */ }
      timer = window.setTimeout(tick, Date.now() - begun < 120_000 ? 3000 : 6000);
    }
    void tick();
    return () => { stop = true; window.clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase, jobId]);

  async function download() {
    if (!status?.video_id) return;
    try {
      const { url } = await downloadLink(status.video_id);
      window.location.assign(url);
    } catch (e) {
      setError(friendlyError(e));
    }
  }

  const overall = (() => {
    const total = files.reduce((s, f) => s + f.file.size, 0) || 1;
    return files.reduce((s, f, i) => s + f.file.size * (progress[i + 1] ?? 0), 0) / total;
  })();
  const pct = Math.round(overall * 100);
  const shown = phase === "picking" || phase === "failed"
    ? 0
    : (peak.current = Math.max(peak.current, captionPercent(phase === "done" ? "done" : phase, overall, status)));
  const busy = phase !== "picking";
  const resets = new Date(me.period.resets_at).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  const stageLabel = status?.status === "queued" ? "In the queue" : STAGE_TEXT[status?.stage ?? ""] ?? "Working";

  return (
    <div className="st-app">
      <header className="st-top">
        <Link className="st-brand" href="/" aria-label="Sublimer home">
          <span className="brand-logo" aria-hidden="true"><img src="/sublime_logo_icon.png" alt="" /></span>
          <span className="st-brand-name">Sublimer</span>
          <span className="st-brand-sep" aria-hidden="true">/</span>
          <span className="st-brand-page">Studio</span>
        </Link>
        <div className="st-top-right">
          {quota ? (
            <span className={`st-quota${quota.remaining === 0 ? " st-quota-out" : ""}`} title={`Resets ${resets}`}>
              {quota.used}/{quota.limit} this month
            </span>
          ) : null}
          {chip}
        </div>
      </header>

      <main className="st-stage">
        <ul className="st-grid" aria-label="Your latest videos">
          <li>
            <button
              type="button"
              className={`st-tile st-new st-new-${phase}`}
              onClick={() => setSheet(true)}
              disabled={phase === "picking" && outOfQuota}
              aria-label={phase === "picking" ? "Create a new video" : "Open the video in progress"}
            >
              {phase === "picking" ? (
                <>
                  <span className="st-plus" aria-hidden="true" />
                  <strong>{outOfQuota ? "Quota used" : "New video"}</strong>
                  <small>{outOfQuota ? `Resets ${resets}` : "Auto captions · 9:16"}</small>
                </>
              ) : null}
              {phase === "working" || phase === "processing" ? (
                <>
                  <FrameBorder percent={shown} />
                  <strong className="st-mono">{shown}%</strong>
                  <small>{phase === "working" ? "Uploading" : stageLabel}</small>
                </>
              ) : null}
              {phase === "done" ? <><strong>Ready</strong><small>Tap to download</small></> : null}
              {phase === "failed" ? <><strong>Failed</strong><small>Tap for details</small></> : null}
            </button>
          </li>

          {(videos ?? []).map((v, i) => (
            <li key={v.id}>
              <article
                className="st-tile st-video"
                tabIndex={0}
                onMouseEnter={(e) => e.currentTarget.querySelector("video")?.play().catch(() => undefined)}
                onMouseLeave={(e) => { const el = e.currentTarget.querySelector("video"); if (el) { el.pause(); el.currentTime = 0.1; } }}
              >
                {previews[v.id]?.url ? (
                  <video
                    className="st-preview"
                    src={previews[v.id].url}
                    muted
                    loop
                    playsInline
                    preload="auto"
                    aria-hidden="true"
                    // Seeking a hair past zero makes the browser paint the first frame.
                    onLoadedMetadata={(e) => { e.currentTarget.currentTime = 0.1; }}
                    onError={() => setPreviews((p) => ({ ...p, [v.id]: { err: "cannot play" } }))}
                  />
                ) : null}
                {previews[v.id]?.err ? <span className="st-preview-err st-mono">preview: {previews[v.id].err}</span> : null}
                <span className="st-shade" aria-hidden="true" />
                <span className="st-index st-mono">{String(i + 1).padStart(2, "0")}</span>
                <span className="st-spec st-mono">
                  {new Date(v.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })}
                </span>
                <div className="st-info">
                  <b title={v.filename}>{v.title || projectName(v.filename)}</b>
                  <span className="st-mono">{v.duration_ms ? formatClock(v.duration_ms / 1000) : "--:--"}{v.size_bytes ? ` · ${formatSize(v.size_bytes)}` : ""}</span>
                </div>
                <div className="st-actions">
                  <Link className="st-edit" href={`/studio/reviewroom/${v.id}`}>Edit</Link>
                  <button type="button" className="st-primary" disabled={v.size_bytes === null} title={v.size_bytes === null ? "Export it in the editor first" : undefined} onClick={() => downloadVideo(v.id)}>Download</button>
                </div>
              </article>
            </li>
          ))}
        </ul>

        {videos === null && !videosError ? <p className="st-note">Loading your videos…</p> : null}
        {videos && videos.length === 0 && phase === "picking" ? (
          <p className="st-note">No videos yet. Start with <b>New video</b>; finished ones appear here.</p>
        ) : null}
        {videosError ? <p className="st-note st-note-bad" role="alert">{videosError}</p> : null}
        {staleUpload && phase === "picking" ? (
          <p className="st-note">You have an unfinished upload. <button className="studio-link" onClick={discardStale}>Cancel it</button></p>
        ) : null}
      </main>

      <p className="st-kept st-mono" aria-live="polite">{videos ? `${videos.length} of 5 kept` : ""}</p>

      {sheet && (phase === "working" || phase === "processing") ? (
        <div className="ex-backdrop" role="presentation">
          <section className="ex-card ex-card-frame" role="dialog" aria-modal="true" aria-labelledby="mk-title" aria-live="polite">
            <h2 id="mk-title">Making your captions</h2>
            <FramedProgress
              percent={shown}
              label={phase === "working" ? (step.startsWith("Uploading") ? "Uploading your clips" : step || "Getting ready") : stageLabel}
              hint={error
                ? error
                : status?.status === "queued"
                  ? "You're next in line. You can close this and come back; the video appears in your list."
                  : phase === "working" ? "Keep this page open until the upload finishes." : "This usually takes a few minutes."}
            />
            <div className="ex-row">
              {phase === "working" && failedClips.length ? (
                <button className="rr-btn rr-primary" onClick={retryFailed}>Retry clip{failedClips.length > 1 ? "s" : ""} {failedClips.join(", ")}</button>
              ) : null}
              {phase === "processing" ? <button className="rr-btn" onClick={closeSheet}>Hide</button> : null}
              <button className="rr-btn" onClick={cancel}>Cancel video</button>
            </div>
          </section>
        </div>
      ) : null}

      {sheet && phase !== "working" && phase !== "processing" ? (
        <div className="st-overlay" role="presentation" onMouseDown={closeSheet}>
          <section className="st-sheet" role="dialog" aria-modal="true" aria-labelledby="st-sheet-title" onMouseDown={(e) => e.stopPropagation()}>
            <header className="st-sheet-head">
              <div>
                <h2 id="st-sheet-title">New video</h2>
                <p>Clips are joined in order, captioned, and exported as 1080×1920 at 30 fps.</p>
              </div>
              <button type="button" className="st-close" aria-label="Close" onClick={closeSheet}>×</button>
            </header>

            {phase === "picking" ? (
              <div className="st-sheet-body">
                <div>
                  <p className="studio-label">Clips <em>{files.length}/{me.limits.max_clips}</em></p>
                  <FilePicker
                    files={files}
                    result={result}
                    maxClips={me.limits.max_clips}
                    disabled={busy}
                    onAdd={addFiles}
                    onMove={moveFile}
                    onRemove={removeFile}
                  />
                </div>
                <div className="st-options">
                  <label className="studio-field">
                    Project name
                    <input
                      type="text" className="st-name" value={name} maxLength={60} disabled={busy}
                      placeholder={files[0] ? projectName(files[0].file.name) : "Name your video"}
                      onChange={(e) => setName(e.target.value)}
                    />
                  </label>
                  <label className="studio-field">
                    Spoken language
                    <select value={language} onChange={(e) => setLanguage(e.target.value)} disabled={busy}>
                      {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
                    </select>
                  </label>
                  <dl className="st-spec-list st-mono">
                    <div><dt>Clips</dt><dd>{files.length}</dd></div>
                    <div><dt>Length</dt><dd>{formatClock(result.totalSeconds)} / {formatClock(me.limits.max_total_seconds)}</dd></div>
                    <div><dt>Size</dt><dd>{formatSize(result.totalBytes)}</dd></div>
                    <div><dt>Output</dt><dd>1080×1920 · 30 fps</dd></div>
                  </dl>
                  {result.unknownDurations ? <p className="st-note">{result.unknownDurations} clip length{result.unknownDurations === 1 ? "" : "s"} unknown. We&apos;ll check them on upload.</p> : null}
                  {result.general.map((g) => <p key={g} className="studio-error" role="alert">{g}</p>)}
                </div>
              </div>
            ) : null}

            {phase === "done" ? (
              <div className="st-status st-status-big">
                <strong>Your video is ready</strong>
                <span>It is saved in your list.</span>
              </div>
            ) : null}

            {phase === "failed" ? (
              <div className="st-status st-status-big">
                <strong>{status?.status === "cancelled" ? "Cancelled" : "That didn't work"}</strong>
                <span>{(status?.error_code && ERROR_TEXT[status.error_code]) || "Something went wrong while making your video."} It didn&apos;t use your quota.</span>
              </div>
            ) : null}

            {error ? <p className="studio-error st-sheet-error" role="alert">{error}</p> : null}

            <footer className="st-sheet-foot">
              {phase === "done" ? (
                <>
                  <button className="studio-link" onClick={() => { reset(); }}>Make another</button>
                  <button className="studio-button studio-button-primary" onClick={download}>Download</button>
                </>
              ) : null}
              {phase === "failed" ? <button className="studio-button" onClick={reset}>Try again</button> : null}
              {phase === "picking" ? (
                <>
                  {outOfQuota ? <span className="studio-error">Quota used. Resets {resets}.</span> : null}
                  <button className="studio-button studio-button-primary" disabled={!result.ok || outOfQuota} onClick={submit}>Make captions</button>
                </>
              ) : null}
            </footer>
          </section>
        </div>
      ) : null}
    </div>
  );
}
