"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { adminFetch } from "../../../lib/admin/api";
import { formatAgo, formatDate, formatDuration, label } from "../../../lib/admin/format";
import type { ActivityItem, ActivityResponse, JobRow, Page } from "../../../lib/admin/types";
import { useAdminData } from "../../../lib/admin/useAdminData";
import { Notice, PageHeader, Pagination, StatusBadge } from "../components";

const PAGE_SIZE = 25;
const STATUSES = ["awaiting_upload", "queued", "processing", "succeeded", "failed", "cancelled"];

function JobsTab() {
  const [status, setStatus] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  useEffect(() => setPage(1), [status, from, to]);

  const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
  if (status) params.set("status", status);
  if (from) params.set("from", from);
  if (to) params.set("to", to);
  const jobs = useAdminData<Page<JobRow>>(`/jobs?${params}`);
  const data = jobs.data;

  return (
    <>
      <div className="admin-filters">
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
          <option value="">All statuses</option>
          {STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}
        </select>
        <label className="admin-inline">From <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
        <label className="admin-inline">To <input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></label>
      </div>
      <Notice error={jobs.error} loading={jobs.loading} empty={!data} />
      {data ? (
        <>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead><tr><th>Created</th><th>User</th><th>Feature</th><th>Status</th><th>Stage</th><th>Error</th><th>Tries</th><th>Took</th></tr></thead>
              <tbody>
                {data.items.map((j) => (
                  <tr key={j.id}>
                    <td>{formatDate(j.created_at)}</td>
                    <td><Link className="admin-link" href={`/admin/users/${j.user_id}`}>{j.user_email}</Link></td>
                    <td>{label(j.feature_code)}</td><td><StatusBadge status={j.status} /></td>
                    <td>{j.stage ?? "—"}</td><td>{j.error_code ?? "—"}</td><td>{j.attempt_count}</td><td>{formatDuration(j.duration_seconds)}</td>
                  </tr>
                ))}
                {data.items.length === 0 ? <tr><td colSpan={8} className="admin-empty">No jobs match.</td></tr> : null}
              </tbody>
            </table>
          </div>
          <Pagination page={page} pageSize={PAGE_SIZE} total={data.total} onPage={setPage} />
        </>
      ) : null}
    </>
  );
}

function ActivityTab() {
  const first = useAdminData<ActivityResponse>("/activity?limit=50");
  const [older, setOlder] = useState<ActivityItem[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);

  // A refresh reloads the newest events; start over so older pages never duplicate.
  useEffect(() => {
    setOlder([]);
    setCursor(first.data?.next_before ?? null);
  }, [first.data]);

  async function loadOlder() {
    if (!cursor) return;
    setLoadingMore(true);
    try {
      const next = await adminFetch<ActivityResponse>(`/activity?limit=50&before=${encodeURIComponent(cursor)}`);
      setOlder((o) => [...o, ...next.items]);
      setCursor(next.next_before);
    } finally {
      setLoadingMore(false);
    }
  }

  const items = [...(first.data?.items ?? []), ...older];
  return (
    <>
      <Notice error={first.error} loading={first.loading} empty={!first.data} />
      {first.data ? (
        <>
          <ul className="admin-feed">
            {items.map((e, i) => (
              <li key={`${e.at}-${e.type}-${i}`}>
                <time title={formatDate(e.at)}>{formatAgo(e.at)}</time>
                <b>{label(e.type)}</b>
                {e.user_id ? <Link className="admin-link" href={`/admin/users/${e.user_id}`}>{e.user_email}</Link> : <span>{e.user_email}</span>}
                {e.detail ? <span className="admin-muted">{label(e.detail)}</span> : null}
              </li>
            ))}
            {items.length === 0 ? <li className="admin-empty">No activity yet.</li> : null}
          </ul>
          {cursor ? <button className="admin-button" disabled={loadingMore} onClick={loadOlder}>{loadingMore ? "Loading…" : "Load older"}</button> : null}
        </>
      ) : null}
    </>
  );
}

export default function JobsPage() {
  const [tab, setTab] = useState<"jobs" | "activity">("jobs");
  return (
    <>
      <PageHeader title="Jobs & activity" />
      <div className="admin-tabs" role="tablist">
        <button role="tab" aria-selected={tab === "jobs"} className={tab === "jobs" ? "active" : ""} onClick={() => setTab("jobs")}>Jobs</button>
        <button role="tab" aria-selected={tab === "activity"} className={tab === "activity" ? "active" : ""} onClick={() => setTab("activity")}>Activity feed</button>
      </div>
      {tab === "jobs" ? <JobsTab /> : <ActivityTab />}
    </>
  );
}
