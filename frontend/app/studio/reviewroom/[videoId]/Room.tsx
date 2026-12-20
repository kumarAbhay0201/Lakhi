"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { useSessionUser } from "../../../components/AccountChip";
import { ApiError } from "../../../../lib/api";
import {
  createExport, downloadLink, friendlyError, getCaptions, getJob, saveCaptions, type CaptionsData,
} from "../../../../lib/studio/api";
import { ERROR_TEXT, STAGE_TEXT } from "../../../../lib/studio/rules";
import ReviewRoom, { type ExportResult, type Snapshot } from "../ReviewRoom";
import type { ExportProgress } from "../ExportDialog";
import { exportPercent } from "../../../../lib/studio/progress";

const SAVE_DELAY_MS = 700;
const RETRY_MS = 5000;

/** One video's review room: loads its captions, and saves edits a moment after the last change. */
export default function Room({ videoId }: { videoId: string }) {
  const user = useSessionUser();
  const [data, setData] = useState<CaptionsData | null>(null);
  const [error, setError] = useState<{ status: number; text: string } | null>(null);
  const [saveState, setSaveState] = useState("Saved");

  const revision = useRef(0);
  const sent = useRef<Snapshot | null>(null); // the last snapshot the server has
  const wanted = useRef<Snapshot | null>(null); // the newest snapshot the person made
  const busy = useRef(false);
  const timer = useRef<number | undefined>(undefined);
  const conflict = useRef(false);

  useEffect(() => {
    if (!user) return;
    let alive = true;
    getCaptions(videoId)
      .then((d) => {
        if (!alive) return;
        revision.current = d.revision;
        sent.current = { lines: d.lines, look: d.look };
        setData(d);
      })
      .catch((e) => alive && setError({ status: e instanceof ApiError ? e.status : 0, text: friendlyError(e) }));
    return () => { alive = false; };
  }, [user, videoId]);

  const flush = useCallback(async () => {
    if (busy.current || conflict.current || !wanted.current) return;
    const snap = wanted.current;
    if (snap.lines === sent.current?.lines && snap.look === sent.current?.look) { setSaveState("Saved"); return; }
    busy.current = true;
    setSaveState("Saving…");
    try {
      const { revision: next } = await saveCaptions(videoId, { lines: snap.lines, look: snap.look, revision: revision.current });
      revision.current = next;
      sent.current = snap;
      busy.current = false;
      if (wanted.current === snap) setSaveState("Saved"); else void flush();
    } catch (e) {
      busy.current = false;
      if (e instanceof ApiError && e.status === 409) {
        conflict.current = true;
        setSaveState("Changed in another tab. Reload to continue");
        return;
      }
      setSaveState("Not saved. Retrying…");
      timer.current = window.setTimeout(() => void flush(), RETRY_MS);
    }
  }, [videoId]);

  const onSave = useCallback((snap: Snapshot) => {
    wanted.current = snap;
    if (snap.lines === sent.current?.lines && snap.look === sent.current?.look) return;
    setSaveState("Saving…");
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void flush(), SAVE_DELAY_MS);
  }, [flush]);

  // Everything the person typed must be on the server before the export reads it.
  const saveNow = useCallback(async () => {
    window.clearTimeout(timer.current);
    for (let i = 0; i < 3; i++) {
      while (busy.current) await new Promise((r) => setTimeout(r, 150));
      if (conflict.current) throw new Error("conflict");
      const snap = wanted.current;
      if (!snap || (snap.lines === sent.current?.lines && snap.look === sent.current?.look)) return;
      await flush();
    }
    const snap = wanted.current;
    if (snap && (snap.lines !== sent.current?.lines || snap.look !== sent.current?.look)) throw new Error("unsaved");
  }, [flush]);

  const exportVideo = useCallback(async (report: (p: ExportProgress) => void): Promise<ExportResult> => {
    report({ percent: 0, label: "Saving your edits" });
    try {
      await saveNow();
    } catch {
      return { ok: false, message: "We could not save your edits, so nothing was exported." };
    }
    let job;
    try {
      job = await createExport(videoId);
    } catch (e) {
      return { ok: false, message: friendlyError(e) };
    }
    for (let waited = 0; waited < 15 * 60_000; waited += 1500) {
      report({
        percent: exportPercent(job),
        label: job.status === "queued" ? "Waiting for a free renderer" : STAGE_TEXT[job.stage ?? ""] ?? "Rendering your captions",
      });
      if (job.status === "succeeded") {
        try {
          const { url } = await downloadLink(videoId);
          window.location.assign(url);
          return { ok: true, url };
        } catch (e) {
          return { ok: false, message: friendlyError(e) };
        }
      }
      if (job.status === "failed" || job.status === "cancelled") {
        return { ok: false, message: ERROR_TEXT[job.error_code ?? ""] ?? "Something went wrong while rendering. Please try again." };
      }
      await new Promise((r) => setTimeout(r, 1500));
      try { job = await getJob(job.job_id); } catch { /* a network blip should not end the wait */ }
    }
    return { ok: false, message: "This is taking longer than expected. Check the studio in a few minutes." };
  }, [saveNow, videoId]);

  // Do not lose the last edit when the tab is hidden or the page is left.
  useEffect(() => {
    const out = () => { if (document.hidden) { window.clearTimeout(timer.current); void flush(); } };
    document.addEventListener("visibilitychange", out);
    return () => { document.removeEventListener("visibilitychange", out); window.clearTimeout(timer.current); };
  }, [flush]);

  if (user === null) return <main className="admin-denied"><h1>404</h1><p>This page could not be found.</p></main>;
  if (error) {
    return (
      <main className="admin-denied">
        <h1>{error.status === 404 ? "Video not found" : "Could not open this video"}</h1>
        <p>{error.status === 404 ? "It may have been replaced by newer videos." : error.text}</p>
        <Link className="studio-button" href="/studio">Back to the studio</Link>
      </main>
    );
  }
  if (!data) return <main className="admin-denied"><p>Loading…</p></main>;

  return (
    <ReviewRoom
      project={{ name: data.name, duration: data.duration, look: data.look, lines: data.lines }}
      videoUrl={data.video_url}
      onSave={onSave}
      saveState={saveState}
      onExport={exportVideo}
    />
  );
}
