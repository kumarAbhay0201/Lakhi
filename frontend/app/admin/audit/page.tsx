"use client";

import { useState } from "react";
import { formatDate, label } from "../../../lib/admin/format";
import type { AuditRow, Page } from "../../../lib/admin/types";
import { useAdminData } from "../../../lib/admin/useAdminData";
import { useAdmin } from "../AdminShell";
import { Notice, PageHeader, Pagination } from "../components";

const PAGE_SIZE = 25;

export default function AuditPage() {
  const { role } = useAdmin();
  const [page, setPage] = useState(1);
  const audit = useAdminData<Page<AuditRow>>(role === "super_admin" ? `/audit?page=${page}&page_size=${PAGE_SIZE}` : null);
  if (role !== "super_admin") return <p className="admin-note">The audit log is for super admins.</p>;
  const data = audit.data;
  return (
    <>
      <PageHeader title="Audit log" />
      <Notice error={audit.error} loading={audit.loading} empty={!data} />
      {data ? (
        <>
          <div className="admin-table-wrap">
            <table className="admin-table">
              <thead><tr><th>When</th><th>Admin</th><th>Action</th><th>Target</th><th>Details</th></tr></thead>
              <tbody>
                {data.items.map((r) => (
                  <tr key={r.id}>
                    <td>{formatDate(r.created_at)}</td><td>{r.admin_email}</td><td>{label(r.action)}</td><td>{r.target_email ?? "—"}</td>
                    <td className="admin-muted">{Object.entries(r.details).map(([k, v]) => `${k}: ${String(v)}`).join(" · ") || "—"}</td>
                  </tr>
                ))}
                {data.items.length === 0 ? <tr><td colSpan={5} className="admin-empty">Nothing recorded yet.</td></tr> : null}
              </tbody>
            </table>
          </div>
          <Pagination page={page} pageSize={PAGE_SIZE} total={data.total} onPage={setPage} />
        </>
      ) : null}
    </>
  );
}
