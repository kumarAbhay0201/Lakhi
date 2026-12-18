"use client";

import { useEffect, useState } from "react";
import { AdminApiError, adminFetch } from "../../lib/admin/api";
import { formatBytes, formatDate, label, percent } from "../../lib/admin/format";
import type { Access, AccessResult, StorageInfo } from "../../lib/admin/types";

export function PageHeader({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="admin-page-head">
      <h1>{title}</h1>
      {children}
    </div>
  );
}

export function Notice({ error, loading, empty }: { error?: string | null; loading?: boolean; empty?: boolean }) {
  if (error) return <p className="admin-note admin-note-error" role="alert">{error}</p>;
  if (loading && empty) return <p className="admin-note">Loading…</p>;
  return null;
}

export function Badge({ tone, children }: { tone: "ok" | "warn" | "bad" | "muted" | "info"; children: React.ReactNode }) {
  return <span className={`admin-badge admin-badge-${tone}`}>{children}</span>;
}

export function AccessBadge({ status }: { status: Access | "not_signed_in" }) {
  const tone = status === "active" ? "ok" : status === "suspended" ? "bad" : status === "waitlist" ? "warn" : "muted";
  return <Badge tone={tone}>{label(status)}</Badge>;
}

export function StatusBadge({ status }: { status: string }) {
  const tone =
    status === "succeeded" ? "ok" : status === "failed" ? "bad" : status === "cancelled" ? "muted" : "info";
  return <Badge tone={tone}>{label(status)}</Badge>;
}

export function Stat({ title, value, hint, tone }: { title: string; value: React.ReactNode; hint?: string; tone?: "ok" | "warn" | "bad" }) {
  return (
    <div className={`admin-card admin-stat${tone ? ` admin-stat-${tone}` : ""}`}>
      <span>{title}</span>
      <strong>{value}</strong>
      {hint ? <small>{hint}</small> : null}
    </div>
  );
}

/** `3 / 5` with a bar that turns amber at 80% and red at 100%. */
export function QuotaBar({ used, limit }: { used: number; limit: number }) {
  const ratio = limit > 0 ? used / limit : 0;
  const tone = ratio >= 1 ? "bad" : ratio >= 0.8 ? "warn" : "ok";
  return (
    <div className="admin-quota" title={`${used} of ${limit} used this month`}>
      <span className={`admin-bar admin-bar-${tone}`}><i style={{ width: `${Math.min(100, ratio * 100)}%` }} /></span>
      <b>{used} / {limit}</b>
    </div>
  );
}

export function Pagination({
  page, pageSize, total, onPage,
}: { page: number; pageSize: number; total: number; onPage: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="admin-pagination">
      <span>{total.toLocaleString()} total</span>
      <button className="admin-button" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
      <span>Page {page} of {pages}</span>
      <button className="admin-button" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
    </div>
  );
}

export function useDebounced<T>(value: T, ms = 300): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = window.setTimeout(() => setDebounced(value), ms);
    return () => window.clearTimeout(id);
  }, [value, ms]);
  return debounced;
}

export function ConfirmDialog({
  title, children, confirmLabel, busy, onConfirm, onCancel,
}: {
  title: string;
  children: React.ReactNode;
  confirmLabel: string;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !busy && onCancel();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onCancel]);
  return (
    <div className="waiting-overlay" role="dialog" aria-modal="true" aria-label={title} onClick={() => !busy && onCancel()}>
      <div className="waiting-card admin-dialog" onClick={(e) => e.stopPropagation()}>
        <h2>{title}</h2>
        <div className="admin-dialog-body">{children}</div>
        <div className="admin-dialog-actions">
          <button className="admin-button" disabled={busy} onClick={onCancel}>Cancel</button>
          <button className="admin-button admin-button-primary" disabled={busy} onClick={onConfirm}>
            {busy ? "Working…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

/**
 * One-click access change for a row (e.g. send an active user back to the waiting list).
 * Asks for confirmation, calls the backend (which audits it), then reports the outcome.
 */
export function AccessActionButton({
  userId, email, to, children, onResult,
}: {
  userId: string;
  email: string;
  to: Access;
  children: React.ReactNode;
  onResult: (ok: boolean, text: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  async function run() {
    setBusy(true);
    try {
      const result = await adminFetch<AccessResult>(`/users/${userId}/access`, { method: "POST", body: { status: to } });
      onResult(true, result.changed ? `${email} is now ${label(to)}.` : `${email} was already ${label(to)}.`);
    } catch (error) {
      onResult(false, error instanceof AdminApiError ? error.message : "Could not change access.");
    } finally {
      setBusy(false);
      setOpen(false);
    }
  }

  return (
    <>
      <button className="admin-button" onClick={() => setOpen(true)}>{children}</button>
      {open ? (
        <ConfirmDialog title={`${children}?`} confirmLabel="Confirm" busy={busy} onConfirm={run} onCancel={() => setOpen(false)}>
          <p>{email}</p>
          <p className="admin-muted">
            {to === "waitlist"
              ? "They go back to the waiting list and cannot start new jobs. Files and past jobs are kept."
              : `Access changes to ${label(to)}.`}{" "}Recorded in the audit log.
          </p>
        </ConfirmDialog>
      ) : null}
    </>
  );
}

/** Capacity gauge. `compact` is the small version used on the overview. */
export function StorageCard({ info, compact }: { info: StorageInfo; compact?: boolean }) {
  const ratio = info.used_ratio ?? 0;
  const tone = info.level === "critical" ? "bad" : info.level === "warn" ? "warn" : "ok";
  return (
    <div className={`admin-card admin-storage admin-storage-${info.level}`}>
      <div className="admin-storage-head">
        <span>Object storage</span>
        <Badge tone={info.level === "unknown" ? "muted" : tone}>{info.level === "ok" ? "healthy" : info.level}</Badge>
      </div>
      <strong>{formatBytes(info.remaining_bytes)} <small>left of {formatBytes(info.capacity_bytes)}</small></strong>
      <span className={`admin-bar admin-bar-${tone} admin-bar-lg`}>
        <i style={{ width: `${Math.min(100, ratio * 100)}%` }} />
      </span>
      <div className="admin-storage-meta">
        <span>{formatBytes(info.used_bytes)} used ({percent(info.used_ratio)})</span>
        <span>{info.used_source === "measured" ? "measured in bucket" : "tracked by database"}</span>
      </div>
      {compact ? null : (
        <>
          <dl className="admin-storage-detail">
            {info.measured ? (
              <>
                <div><dt>Clean videos</dt><dd>{formatBytes(info.measured.base_bytes)}</dd></div>
                <div><dt>Finished exports</dt><dd>{formatBytes(info.measured.exports_bytes)}</dd></div>
                <div><dt>Staged uploads</dt><dd>{formatBytes(info.measured.staging_bytes)}</dd></div>
                <div><dt>Objects</dt><dd>{info.measured.objects.toLocaleString()}</dd></div>
                <div><dt>Measured</dt><dd>{formatDate(info.measured.measured_at)}</dd></div>
              </>
            ) : null}
            <div><dt>Database: videos</dt><dd>{formatBytes(info.tracked.videos_bytes)} ({info.tracked.videos_count})</dd></div>
            <div><dt>Database: in processing</dt><dd>{formatBytes(info.tracked.staged_bytes)}</dd></div>
            <div><dt>Upload pending (declared)</dt><dd>{formatBytes(info.tracked.pending_declared_bytes)}</dd></div>
          </dl>
          <ul className="admin-notes">
            {info.notes.map((n) => <li key={n}>{n}</li>)}
          </ul>
        </>
      )}
    </div>
  );
}
