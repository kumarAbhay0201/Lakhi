"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { AdminApiError, adminFetch } from "../../../../lib/admin/api";
import { formatBytes, formatDate, formatDuration } from "../../../../lib/admin/format";
import type { Access, AccessResult, UserDetail } from "../../../../lib/admin/types";
import { useAdminData } from "../../../../lib/admin/useAdminData";
import { useAdmin } from "../../AdminShell";
import { AccessBadge, Badge, ConfirmDialog, Notice, PageHeader, QuotaBar, StatusBadge } from "../../components";

const ACTIONS: { to: Access; label: string; from: Access[] }[] = [
  { to: "active", label: "Approve", from: ["waitlist", "suspended"] },
  { to: "waitlist", label: "Move to waiting list", from: ["active", "suspended"] },
  { to: "suspended", label: "Suspend", from: ["active", "waitlist"] },
];

export default function UserDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { role } = useAdmin();
  const detail = useAdminData<UserDetail>(`/users/${id}`);
  const [pending, setPending] = useState<Access | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const d = detail.data;
  const user = d?.user;

  async function apply(to: Access) {
    setBusy(true);
    try {
      const result = await adminFetch<AccessResult>(`/users/${id}/access`, { method: "POST", body: { status: to } });
      setMessage({ ok: true, text: result.changed ? `Access set to ${to}.` : "Nothing to change." });
      setPending(null);
      detail.reload();
    } catch (error) {
      setMessage({ ok: false, text: error instanceof AdminApiError ? error.message : "Could not change access." });
      setPending(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title={user?.email ?? "User"}>
        <Link className="admin-link" href="/admin/users">← All users</Link>
      </PageHeader>
      <Notice error={detail.error} loading={detail.loading} empty={!d} />
      {message ? <p className={`admin-note ${message.ok ? "admin-note-ok" : "admin-note-error"}`} role="status">{message.text}</p> : null}
      {d && user ? (
        <>
          <section className="admin-card admin-profile">
            <div>
              <AccessBadge status={user.access_status} /> <Badge tone="info">{user.plan_code.replace("_", " ")}</Badge>{" "}
              {user.providers.includes("google") ? <Badge tone={user.email_verified ? "ok" : "warn"}>Google{user.email_verified ? " verified" : " unverified"}</Badge> : <Badge tone="warn">password only</Badge>}
              {user.banned ? <Badge tone="bad">banned</Badge> : null}
              <p className="admin-muted">
                Joined {formatDate(user.created_at)} · last sign-in {formatDate(user.last_sign_in)} · last job {formatDate(user.last_job_at)}
              </p>
              {d.waiting_list ? <p className="admin-muted">On waiting list since {formatDate(d.waiting_list.created_at)}{d.waiting_list.approved_at ? ` · approved ${formatDate(d.waiting_list.approved_at)}` : ""}</p> : null}
            </div>
            {role === "super_admin" ? (
              <div className="admin-actions">
                {ACTIONS.filter((a) => a.from.includes(user.access_status)).map((a) => (
                  <button
                    key={a.to}
                    className={`admin-button${a.to === "active" ? " admin-button-primary" : ""}`}
                    disabled={a.to === "active" && !user.can_activate}
                    title={a.to === "active" && !user.can_activate ? "Needs a verified, not-banned Google account" : undefined}
                    onClick={() => setPending(a.to)}
                  >
                    {a.label}
                  </button>
                ))}
              </div>
            ) : null}
          </section>

          <section className="admin-grid">
            <div className="admin-card admin-stat">
              <span>Auto-caption quota</span>
              {user.quota.auto_caption ? <QuotaBar used={user.quota.auto_caption.used} limit={user.quota.auto_caption.limit} /> : "—"}
              <small>Resets {formatDate(d.period.resets_at)}</small>
            </div>
            <div className="admin-card admin-stat"><span>Open jobs</span><strong>{user.open_jobs}</strong></div>
            <div className="admin-card admin-stat"><span>Saved videos</span><strong>{user.ready_videos}</strong></div>
          </section>

          <h2 className="admin-h2">Recent jobs</h2>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead><tr><th>Created</th><th>Feature</th><th>Status</th><th>Stage</th><th>Error</th><th>Attempts</th><th>Finished</th></tr></thead>
              <tbody>
                {d.jobs.map((j) => (
                  <tr key={j.id}>
                    <td>{formatDate(j.created_at)}</td><td>{j.feature_code.replace("_", " ")}</td><td><StatusBadge status={j.status} /></td>
                    <td>{j.stage ?? "—"}</td><td>{j.error_code ?? "—"}</td><td>{j.attempt_count}</td><td>{formatDate(j.finished_at)}</td>
                  </tr>
                ))}
                {d.jobs.length === 0 ? <tr><td colSpan={7} className="admin-empty">No jobs yet.</td></tr> : null}
              </tbody>
            </table>
          </div>

          <h2 className="admin-h2">Saved videos <span className="admin-muted">(details only, files are not shown)</span></h2>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead><tr><th>Saved</th><th>Status</th><th>Size</th><th>Length</th><th>Resolution</th></tr></thead>
              <tbody>
                {d.videos.map((v) => (
                  <tr key={v.id}>
                    <td>{formatDate(v.created_at)}</td><td>{v.status}</td><td>{formatBytes(v.size_bytes)}</td>
                    <td>{v.duration_ms ? formatDuration(v.duration_ms / 1000) : "—"}</td><td>{v.width && v.height ? `${v.width}×${v.height}` : "—"}</td>
                  </tr>
                ))}
                {d.videos.length === 0 ? <tr><td colSpan={5} className="admin-empty">No videos.</td></tr> : null}
              </tbody>
            </table>
          </div>
        </>
      ) : null}

      {pending && user ? (
        <ConfirmDialog
          title={`${ACTIONS.find((a) => a.to === pending)?.label}?`}
          confirmLabel="Confirm"
          busy={busy}
          onConfirm={() => apply(pending)}
          onCancel={() => setPending(null)}
        >
          <p>{user.email}</p>
          <p className="admin-muted">Access changes from <b>{user.access_status}</b> to <b>{pending}</b>. This is recorded in the audit log. Existing files and jobs are not deleted.</p>
        </ConfirmDialog>
      ) : null}
    </>
  );
}
