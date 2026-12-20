"use client";

import Link from "next/link";
import { useEffect } from "react";

export type ExportProgress = { percent: number; label: string };
export type ExportState =
  | ({ kind: "running" } & ExportProgress)
  | { kind: "done"; url: string }
  | { kind: "error"; message: string };

const RADIUS = 52;
const LENGTH = 2 * Math.PI * RADIUS;

/** The popup in the middle of the screen: a ring that fills, then the congratulations with two next steps. */
export default function ExportDialog({ state, onStay }: { state: ExportState; onStay: () => void }) {
  const running = state.kind === "running";
  useEffect(() => {
    if (running) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onStay(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [running, onStay]);

  const percent = state.kind === "running" ? Math.round(Math.max(0, Math.min(100, state.percent))) : state.kind === "done" ? 100 : 0;

  return (
    <div className="ex-backdrop" role="presentation">
      <section className="ex-card" role="dialog" aria-modal="true" aria-labelledby="ex-title" aria-live="polite">
        {state.kind === "error" ? (
          <>
            <h2 id="ex-title">We couldn&apos;t export this video</h2>
            <p className="ex-text">{state.message}</p>
            <div className="ex-actions">
              <button className="rr-btn ex-btn" autoFocus onClick={onStay}>Back to the editor</button>
            </div>
          </>
        ) : (
          <>
            <div className={`ex-ring${state.kind === "done" ? " ex-ring-done" : ""}`} role="progressbar" aria-label="Export progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
              <svg viewBox="0 0 120 120" aria-hidden="true">
                <circle className="ex-track" cx="60" cy="60" r={RADIUS} />
                <circle className="ex-fill" cx="60" cy="60" r={RADIUS} strokeDasharray={LENGTH} strokeDashoffset={LENGTH * (1 - percent / 100)} />
              </svg>
              {state.kind === "done" ? (
                <svg className="ex-check" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5" /></svg>
              ) : (
                <strong className="ex-percent st-mono">{percent}<small>%</small></strong>
              )}
            </div>
            {state.kind === "running" ? (
              <>
                <h2 id="ex-title">Exporting your video</h2>
                <p className="ex-text">{state.label}</p>
                <p className="ex-hint">Keep this page open. Your download starts by itself.</p>
              </>
            ) : (
              <>
                <h2 id="ex-title">Congratulations!</h2>
                <p className="ex-text">You successfully exported a valuable piece of content.</p>
                <div className="ex-actions">
                  <Link className="rr-btn rr-primary ex-btn" href="/studio" autoFocus>Back to studio</Link>
                  <button className="rr-btn ex-btn" onClick={onStay}>Stay in review room</button>
                </div>
                <a className="ex-again" href={state.url}>Download didn&apos;t start? Download again</a>
              </>
            )}
          </>
        )}
      </section>
    </div>
  );
}
