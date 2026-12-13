"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { formatAgo, formatDate } from "../../../lib/admin/format";
import type { UsersResponse } from "../../../lib/admin/types";
import { useAdminData } from "../../../lib/admin/useAdminData";
import { useAdmin } from "../AdminShell";
import { AccessActionButton, AccessBadge, Badge, Notice, PageHeader, Pagination, QuotaBar, useDebounced } from "../components";

const PAGE_SIZE = 25;

export default function UsersPage() {
  const { role } = useAdmin();
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [search, setSearch] = useState("");
  const [plan, setPlan] = useState("");
  const [access, setAccess] = useState("");
  const [sort, setSort] = useState("joined");
  const [order, setOrder] = useState("desc");
  const [page, setPage] = useState(1);
  const q = useDebounced(search.trim());

  useEffect(() => setPage(1), [q, plan, access, sort, order]);

  const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE), sort, order });
  if (q) params.set("q", q);
  if (plan) params.set("plan", plan);
  if (access) params.set("access", access);
  const users = useAdminData<UsersResponse>(`/users?${params}`);
  const data = users.data;

  return (
    <>
      <PageHeader title="Users" />
      <div className="admin-filters">
        <input type="search" placeholder="Search email or name" value={search} onChange={(e) => setSearch(e.target.value)} maxLength={100} />
        <select value={plan} onChange={(e) => setPlan(e.target.value)} aria-label="Plan">
          <option value="">All plans</option><option value="free">Free</option><option value="pro">Pro</option><option value="editors_pro">Editors Pro</option>
        </select>
        <select value={access} onChange={(e) => setAccess(e.target.value)} aria-label="Access">
          <option value="">All access</option><option value="active">Active</option><option value="waitlist">Waiting</option><option value="suspended">Suspended</option>
        </select>
        <select value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort by">
          <option value="joined">Joined</option><option value="email">Email</option><option value="used">Quota used</option>
          <option value="last_job">Last job</option><option value="last_sign_in">Last sign-in</option>
        </select>
        <button className="admin-button" onClick={() => setOrder(order === "desc" ? "asc" : "desc")}>{order === "desc" ? "↓ Newest first" : "↑ Oldest first"}</button>
      </div>
      {message ? <p className={`admin-note ${message.ok ? "admin-note-ok" : "admin-note-error"}`} role="status">{message.text}</p> : null}
      <Notice error={users.error} loading={users.loading} empty={!data} />
      {data ? (
        <>
          <p className="admin-muted">Quota resets {formatDate(data.period.resets_at)} (UTC month).</p>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead>
                <tr><th>User</th><th>Plan</th><th>Access</th><th>Auto-caption quota</th><th>Open</th><th>Videos</th><th>Sign-in</th><th>Last sign-in</th><th>Joined</th>{role === "super_admin" ? <th /> : null}</tr>
              </thead>
              <tbody>
                {data.items.map((u) => {
                  const quota = u.quota.auto_caption;
                  return (
                    <tr key={u.id}>
                      <td>
                        <Link className="admin-link" href={`/admin/users/${u.id}`}>{u.email}</Link>
                        {u.display_name ? <div className="admin-muted">{u.display_name}</div> : null}
                      </td>
                      <td>{u.plan_code.replace("_", " ")}</td>
                      <td><AccessBadge status={u.access_status} /></td>
                      <td>{quota ? <QuotaBar used={quota.used} limit={quota.limit} /> : "—"}</td>
                      <td>{u.open_jobs}</td>
                      <td>{u.ready_videos}</td>
                      <td>
                        {u.providers.includes("google") ? <Badge tone={u.email_verified ? "ok" : "warn"}>Google{u.email_verified ? "" : " · unverified"}</Badge> : <Badge tone="warn">password only</Badge>}
                        {u.banned ? <Badge tone="bad">banned</Badge> : null}
                      </td>
                      <td title={formatDate(u.last_sign_in)}>{u.last_sign_in ? formatAgo(u.last_sign_in) : "—"}</td>
                      <td>{formatDate(u.created_at)}</td>
                      {role === "super_admin" ? (
                        <td>
                          {u.access_status === "active" ? (
                            <AccessActionButton
                              userId={u.id}
                              email={u.email}
                              to="waitlist"
                              onResult={(ok, text) => { setMessage({ ok, text }); users.reload(); }}
                            >
                              Move to waiting list
                            </AccessActionButton>
                          ) : null}
                        </td>
                      ) : null}
                    </tr>
                  );
                })}
                {data.items.length === 0 ? <tr><td colSpan={10} className="admin-empty">No users match.</td></tr> : null}
              </tbody>
            </table>
          </div>
          <Pagination page={page} pageSize={PAGE_SIZE} total={data.total} onPage={setPage} />
        </>
      ) : null}
    </>
  );
}
