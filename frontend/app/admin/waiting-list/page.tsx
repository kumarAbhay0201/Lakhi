"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AdminApiError, adminFetch } from "../../../lib/admin/api";
import { formatDate } from "../../../lib/admin/format";
import type { AccessResult, Page, WaitingRow } from "../../../lib/admin/types";
import { useAdminData } from "../../../lib/admin/useAdminData";
import { useAdmin } from "../AdminShell";
import { AccessActionButton, AccessBadge, Badge, ConfirmDialog, Notice, PageHeader, Pagination, useDebounced } from "../components";

const PAGE_SIZE = 25;
type Confirm = { kind: "bulk"; rows: WaitingRow[] } | { kind: "one"; row: WaitingRow } | { kind: "email"; email: string };

export default function WaitingListPage() {
  const { role } = useAdmin();
  const canWrite = role === "super_admin";
  const [filter, setFilter] = useState("pending");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Map<string, WaitingRow>>(new Map());
  const [email, setEmail] = useState("");
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const q = useDebounced(search.trim());
  useEffect(() => setPage(1), [filter, q]);

  const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
  if (filter) params.set("status", filter);
  if (q) params.set("q", q);
  const list = useAdminData<Page<WaitingRow>>(`/waiting-list?${params}`);
  const data = list.data;

  const approvable = (r: WaitingRow) => canWrite && r.user_id !== null && r.can_activate && r.access_status !== "active";

  function toggle(row: WaitingRow) {
    setSelected((current) => {
      const next = new Map(current);
      if (next.has(row.id)) next.delete(row.id);
      else next.set(row.id, row);
      return next;
    });
  }

  async function run() {
    if (!confirm) return;
    setBusy(true);
    try {
      if (confirm.kind === "email") {
        const r = await adminFetch<{ activated: boolean; reason: string | null }>("/waiting-list/pre-approve", { method: "POST", body: { email: confirm.email } });
        setMessage({
          ok: true,
          text: r.activated
            ? `${confirm.email} is approved and active.`
            : r.reason === "not_verified_google"
              ? `${confirm.email} is approved, but that account is not a verified Google account, so it stays on the waiting list.`
              : `${confirm.email} is approved. They become active when they sign in with Google.`,
        });
        setEmail("");
      } else {
        const ids = confirm.kind === "bulk" ? confirm.rows.map((r) => r.user_id!) : [confirm.row.user_id!];
        const r = await adminFetch<AccessResult>(
          ids.length === 1 ? `/users/${ids[0]}/access` : "/users/access/bulk",
          { method: "POST", body: ids.length === 1 ? { status: "active" } : { user_ids: ids, status: "active" } },
        );
        setMessage({ ok: true, text: `Approved ${r.changed} user${r.changed === 1 ? "" : "s"}.` });
        setSelected(new Map());
      }
      list.reload();
    } catch (error) {
      setMessage({ ok: false, text: error instanceof AdminApiError ? error.message : "Could not approve." });
    } finally {
      setBusy(false);
      setConfirm(null);
    }
  }

  const rows = data?.items ?? [];
  const chosen = [...selected.values()];

  return (
    <>
      <PageHeader title="Waiting list" />
      {canWrite ? (
        <form
          className="admin-filters"
          onSubmit={(e) => {
            e.preventDefault();
            if (email.trim()) setConfirm({ kind: "email", email: email.trim().toLowerCase() });
          }}
        >
          <input type="email" placeholder="Approve an email that has not signed in yet" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={254} />
          <button className="admin-button admin-button-primary" disabled={!email.trim()}>Approve email</button>
        </form>
      ) : <p className="admin-muted">You can view the waiting list. Only super admins can approve people.</p>}
      <div className="admin-filters">
        <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Status">
          <option value="pending">Waiting for approval</option><option value="approved">Approved</option><option value="active">Active</option>
          <option value="suspended">Suspended</option><option value="not_signed_in">Not signed in yet</option><option value="">Everyone</option>
        </select>
        <input type="search" placeholder="Search email" value={search} onChange={(e) => setSearch(e.target.value)} maxLength={100} />
        {canWrite && chosen.length > 0 ? (
          <button className="admin-button admin-button-primary" onClick={() => setConfirm({ kind: "bulk", rows: chosen })}>Approve selected ({chosen.length})</button>
        ) : null}
      </div>
      {message ? <p className={`admin-note ${message.ok ? "admin-note-ok" : "admin-note-error"}`} role="status">{message.text}</p> : null}
      <Notice error={list.error} loading={list.loading} empty={!data} />
      {data ? (
        <>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead><tr>{canWrite ? <th aria-label="Select" /> : null}<th>Email</th><th>Status</th><th>Sign-in</th><th>Joined</th><th>Approved</th>{canWrite ? <th /> : null}</tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    {canWrite ? (
                      <td>{approvable(r) ? <input type="checkbox" aria-label={`Select ${r.email}`} checked={selected.has(r.id)} onChange={() => toggle(r)} /> : null}</td>
                    ) : null}
                    <td>
                      {r.user_id ? <Link className="admin-link" href={`/admin/users/${r.user_id}`}>{r.email}</Link> : r.email}
                      {r.name ? <div className="admin-muted">{r.name}</div> : null}
                    </td>
                    <td><AccessBadge status={r.access_status} /></td>
                    <td>
                      {r.user_id === null ? <span className="admin-muted">not signed in</span>
                        : r.has_google ? <Badge tone={r.email_verified ? "ok" : "warn"}>Google{r.email_verified ? "" : " · unverified"}</Badge>
                        : <Badge tone="warn">password only</Badge>}
                    </td>
                    <td>{formatDate(r.joined_at)}</td>
                    <td>{r.approved_at ? `${formatDate(r.approved_at)}${r.approved_by_email ? ` · ${r.approved_by_email}` : ""}` : "—"}</td>
                    {canWrite ? (
                      <td>
                        {approvable(r) ? <button className="admin-button" onClick={() => setConfirm({ kind: "one", row: r })}>Approve</button>
                          : r.user_id && r.access_status === "active" ? (
                            <AccessActionButton
                              userId={r.user_id}
                              email={r.email}
                              to="waitlist"
                              onResult={(ok, text) => { setMessage({ ok, text }); list.reload(); }}
                            >
                              Move to waiting list
                            </AccessActionButton>
                          ) : r.user_id && r.access_status !== "active" && !r.can_activate ? <span className="admin-muted">needs verified Google</span> : null}
                      </td>
                    ) : null}
                  </tr>
                ))}
                {rows.length === 0 ? <tr><td colSpan={7} className="admin-empty">Nobody here.</td></tr> : null}
              </tbody>
            </table>
          </div>
          <Pagination page={page} pageSize={PAGE_SIZE} total={data.total} onPage={setPage} />
        </>
      ) : null}

      {confirm ? (
        <ConfirmDialog
          title={confirm.kind === "email" ? "Approve this email?" : "Approve users?"}
          confirmLabel="Approve"
          busy={busy}
          onConfirm={run}
          onCancel={() => setConfirm(null)}
        >
          {confirm.kind === "email" ? <p>{confirm.email}</p>
            : <ul className="admin-dialog-list">{(confirm.kind === "bulk" ? confirm.rows : [confirm.row]).map((r) => <li key={r.id}>{r.email}</li>)}</ul>}
          <p className="admin-muted">They get the free plan (5 auto-captions a month). Recorded in the audit log.</p>
        </ConfirmDialog>
      ) : null}
    </>
  );
}
