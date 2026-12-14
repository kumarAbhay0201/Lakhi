"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import {
  cancelJob, createJob, downloadLink, friendlyError, getJob, recentJobs, startJob,
  type CreateJobResponse, type JobStatus,
} from "../../lib/studio/api";
import {
  checkClips, ERROR_TEXT, formatClock, formatSize, guessLanguage, LANGUAGES, STAGE_TEXT, uploadName,
} from "../../lib/studio/rules";
import { readDuration, uploadFile } from "../../lib/studio/upload";
import type { Me } from "../../lib/me";
import FilePicker, { type Picked } from "./FilePicker";
import MyVideos from "./MyVideos";

type Phase = "picking" | "working" | "processing" | "done" | "failed";
const UPLOAD_PARALLEL = 2;

export default function Studio({ me, onMeChange, chip }: { me: Me; onMeChange: () => void; chip: ReactNode }) {
  const quota = me.quota.auto_caption;
  const [files, setFiles] = useState<Picked[]>([]);
  const [language, setLanguage] = useState("en");
  const [phase, setPhase] = useState<Phase>("picking");
  const [step, setStep] = useState("");
  const [progress, setProgress] = useState<Record<number, number>>({});
  const [failedClips, setFailedClips] = useState<number[]>([]);
  const [jobId, setJobId] = useState<string | null>(null);
  const [status, setStatus] = useState<JobStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [staleUpload, setStaleUpload] = useState<string | null>(null);
  const [videoRefresh, setVideoRefresh] = useState(0);
  const [tab, setTab] = useState<"studio" | "library">("studio");
  const created = useRef<CreateJobResponse | null>(null);
  const aborter = useRef<AbortController | null>(null);
  const filesRef = useRef<Picked[]>([]);
  filesRef.current = files;

  useEffect(() => setLanguage(guessLanguage(navigator.language)), []);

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
        if (s.status === "succeeded") { setPhase("done"); setVideoRefresh((k) => k + 1); onMeChange(); return; }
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
  const busy = phase !== "picking";
  const resets = new Date(me.period.resets_at).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  const langLabel = LANGUAGES.find((l) => l.code === language)?.label ?? language;

  return (
    <div className="studio-app">
      <header className="studio-top">
        <Link className="brand" href="/">
          <span className="brand-logo" aria-hidden="true"><img src="/sublime_logo_icon.png" alt="" /></span>
          <span>Sublimer</span>
        </Link>
        <div className="studio-tabs" role="tablist" aria-label="Studio sections">
          {(["studio", "library"] as const).map((t) => (
            <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "on" : ""} onClick={() => setTab(t)}>
              {t === "studio" ? "Studio" : "Library"}
            </button>
          ))}
        </div>
        <div className="studio-top-right">
          {quota ? (
            <span className={`studio-quota${quota.remaining === 0 ? " studio-quota-out" : ""}`} title={`Resets ${resets}`}>
              {quota.used}/{quota.limit} videos · resets {resets}
            </span>
          ) : null}
          {chip}
        </div>
      </header>

      {tab === "library" ? (
        <main className="studio-library"><MyVideos refreshKey={videoRefresh} /></main>
      ) : (
        <main className="studio-main">
          <aside className="studio-side" aria-label="Your clips">
            <p className="studio-label">Clips <em>{files.length}/{me.limits.max_clips}</em></p>
            {staleUpload && phase === "picking" ? (
              <p className="studio-note">
                Unfinished upload. <button className="studio-link" onClick={discardStale}>Cancel it</button>
              </p>
            ) : null}
            <FilePicker
              files={files}
              result={result}
              maxClips={me.limits.max_clips}
              disabled={busy}
              onAdd={addFiles}
              onMove={moveFile}
              onRemove={removeFile}
            />
          </aside>

          <section className="studio-canvas" aria-label="How your video is made">
            <div className="studio-node studio-node-a">
              <div className="studio-node-head"><span className="studio-ico">▤</span><b>Clips</b></div>
              <p className="studio-big">{files.length ? `${files.length} clip${files.length === 1 ? "" : "s"}` : "No clips yet"}</p>
              <p className="studio-sub">
                {files.length
                  ? `${formatClock(result.totalSeconds)} of ${formatClock(me.limits.max_total_seconds)} · ${formatSize(result.totalBytes)}`
                  : "Add them in the order you want."}
                {result.unknownDurations ? ` · ${result.unknownDurations} to check` : ""}
              </p>
              <div className="studio-tags"><span>Joined in order</span><span>9:16</span></div>
            </div>

            <svg className="studio-wires" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
              <path d="M0 25 C 55 25, 45 50, 100 50" />
              <path d="M0 75 C 55 75, 45 50, 100 50" />
            </svg>

            <div className="studio-node studio-node-b">
              <div className="studio-node-head"><span className="studio-ico">Aa</span><b>Captions</b></div>
              <label className="studio-field">
                Spoken language
                <select value={language} onChange={(e) => setLanguage(e.target.value)} disabled={busy}>
                  {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
                </select>
              </label>
              <div className="studio-tags"><span>Auto-timed</span><span>Burned in</span><span>{langLabel}</span></div>
            </div>

            <div className={`studio-node studio-out studio-out-${phase}`}>
              <div className="studio-node-head"><span className="studio-ico">▶</span><b>Your video</b></div>
              <div className="studio-screen" aria-live="polite">
                {phase === "picking" ? (
                  <><strong>Preview</strong><span>Your captioned video appears here</span></>
                ) : null}
                {phase === "working" ? (
                  <>
                    <strong>{step.startsWith("Uploading") ? `${pct}%` : "…"}</strong>
                    <div className="studio-bar" role="progressbar" aria-label="Upload progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
                      <i style={{ width: `${pct}%` }} />
                    </div>
                    <span>{step || "Working"}</span>
                  </>
                ) : null}
                {phase === "processing" ? (
                  <>
                    <strong>{status?.status === "queued" ? "In the queue" : STAGE_TEXT[status?.stage ?? ""] ?? "Working on it"}</strong>
                    <div className="studio-bar studio-bar-busy"><i /></div>
                    <span>
                      {status?.status === "queued"
                        ? "We have your clips. You can leave this page."
                        : "This usually takes a few minutes."}
                    </span>
                  </>
                ) : null}
                {phase === "done" ? (
                  <>
                    <strong>Ready</strong>
                    <button className="studio-button studio-button-primary" onClick={download}>Download</button>
                    <button className="studio-link" onClick={reset}>Make another</button>
                  </>
                ) : null}
                {phase === "failed" ? (
                  <>
                    <strong>{status?.status === "cancelled" ? "Cancelled" : "That didn't work"}</strong>
                    <span>
                      {(status?.error_code && ERROR_TEXT[status.error_code]) || "Something went wrong while making your video."} It didn&apos;t use your quota.
                    </span>
                    <button className="studio-button" onClick={reset}>Try again</button>
                  </>
                ) : null}
              </div>
              <p className="studio-sub">Captioned video · 1080×1920 · 30 fps</p>
            </div>
          </section>
        </main>
      )}

      {tab === "studio" ? (
        <footer className="studio-dock">
          <div className="studio-bar-text" aria-live="polite">
            {result.general.map((g) => <span key={g} className="studio-error" role="alert">{g}</span>)}
            {error ? <span className="studio-error" role="alert">{error}</span> : null}
            {outOfQuota && phase === "picking" ? (
              <span className="studio-error" role="alert">
                You&apos;ve used all {quota?.limit ?? 0} videos this month. Your quota resets on {resets}.
              </span>
            ) : null}
            {!result.general.length && !error && !(outOfQuota && phase === "picking") ? (
              <span>
                {phase === "picking"
                  ? files.length
                    ? "Ready when you are. We join your clips, add captions and give you one video."
                    : "Add your clips to begin. We join them, add captions and give you one 9:16 video."
                  : phase === "working" ? step || "Working…"
                  : phase === "processing" ? "Your video is being made. Closing this page is fine."
                  : phase === "done" ? "Your video is also saved in Library." : ""}
              </span>
            ) : null}
          </div>
          <div className="studio-bar-actions">
            {phase === "working" && failedClips.length ? (
              <button className="studio-button" onClick={retryFailed}>Retry clip{failedClips.length > 1 ? "s" : ""} {failedClips.join(", ")}</button>
            ) : null}
            {phase === "working" || phase === "processing" ? (
              <button className="studio-link" onClick={cancel}>Cancel</button>
            ) : null}
            {phase === "picking" ? (
              <button className="studio-button studio-button-primary" disabled={!result.ok || outOfQuota} onClick={submit}>
                Make captions
              </button>
            ) : null}
          </div>
        </footer>
      ) : null}
    </div>
  );
}
