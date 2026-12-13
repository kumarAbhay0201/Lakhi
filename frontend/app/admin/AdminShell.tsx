"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { AdminApiError, adminFetch } from "../../lib/admin/api";
import { formatDate } from "../../lib/admin/format";
import type { Role } from "../../lib/admin/types";

export const REFRESH_CHOICES = [
  { label: "Off", seconds: 0 },
  { label: "30 s", seconds: 30 },
  { label: "1 min", seconds: 60 },
  { label: "5 min", seconds: 300 },
] as const;
const DEFAULT_REFRESH_SECONDS = 60;
const STORAGE_KEY = "admin.refreshSeconds";

type Tick = { n: number; manual: boolean };
type AdminContextValue = {
  role: Role;
  tick: Tick;
  markUpdated: () => void;
};
const AdminContext = createContext<AdminContextValue | null>(null);

export function useAdmin(): AdminContextValue {
  const value = useContext(AdminContext);
  if (!value) throw new Error("useAdmin must be used inside the admin shell");
  return value;
}

const NAV = [
  { href: "/admin", label: "Overview" },
  { href: "/admin/users", label: "Users" },
  { href: "/admin/waiting-list", label: "Waiting list" },
  { href: "/admin/jobs", label: "Jobs & activity" },
  { href: "/admin/health", label: "Health & storage" },
  { href: "/admin/audit", label: "Audit log", superOnly: true },
];

function NotFound() {
  // Same wording as Next's default page: a non-admin must not learn that /admin exists.
  return (
    <main className="admin-denied">
      <h1>404</h1>
      <p>This page could not be found.</p>
    </main>
  );
}

export default function AdminShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [role, setRole] = useState<Role | null>(null);
  const [state, setState] = useState<"checking" | "ok" | "denied" | "error">("checking");
  const [tick, setTick] = useState<Tick>({ n: 0, manual: false });
  const [seconds, setSeconds] = useState<number>(DEFAULT_REFRESH_SECONDS);
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const lastTick = useRef(Date.now());

  useEffect(() => {
    const saved = Number(window.localStorage.getItem(STORAGE_KEY));
    if (REFRESH_CHOICES.some((c) => c.seconds === saved)) setSeconds(saved);
  }, []);

  useEffect(() => {
    let cancelled = false;
    adminFetch<{ role: Role }>("/me")
      .then((me) => {
        if (cancelled) return;
        setRole(me.role);
        setState("ok");
      })
      .catch((error) => {
        if (cancelled) return;
        // 404 = not an admin, 401 = signed out: both look like a missing page.
        const status = error instanceof AdminApiError ? error.status : 0;
        setState(status === 404 || status === 401 ? "denied" : "error");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const fire = useCallback((manual: boolean) => {
    lastTick.current = Date.now();
    setTick((t) => ({ n: t.n + 1, manual }));
  }, []);

  // Auto refresh. Pauses while the tab is hidden so an idle panel does not keep the
  // database awake, and catches up as soon as the tab is visible again.
  useEffect(() => {
    if (state !== "ok" || seconds === 0) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) fire(false);
    }, seconds * 1000);
    const onVisible = () => {
      if (!document.hidden && Date.now() - lastTick.current > seconds * 1000) fire(false);
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [state, seconds, fire]);

  const markUpdated = useCallback(() => setUpdatedAt(new Date().toISOString()), []);
  const value = useMemo(
    () => (role ? { role, tick, markUpdated } : null),
    [role, tick, markUpdated],
  );

  if (state === "denied") return <NotFound />;
  if (state === "error") {
    return (
      <main className="admin-denied">
        <p>The admin service is unavailable. Try again in a moment.</p>
      </main>
    );
  }
  if (state === "checking" || !value) return <main className="admin-denied"><p>Checking access…</p></main>;

  return (
    <AdminContext.Provider value={value}>
      <div className="admin-shell">
        <aside className="admin-side">
          <Link className="brand admin-brand" href="/admin">
            <span className="brand-logo" aria-hidden="true"><img src="/sublime_logo_icon.png" alt="" /></span>
            <span>Admin</span>
          </Link>
          <nav aria-label="Admin">
            {NAV.filter((n) => !n.superOnly || role === "super_admin").map((n) => {
              const active = n.href === "/admin" ? pathname === "/admin" : pathname.startsWith(n.href);
              return (
                <Link key={n.href} href={n.href} className={`admin-nav-link${active ? " active" : ""}`}>
                  {n.label}
                </Link>
              );
            })}
          </nav>
          <Link className="admin-nav-link admin-back" href="/">← Back to site</Link>
        </aside>
        <div className="admin-main">
          <header className="admin-topbar">
            <span className="admin-role">{role === "super_admin" ? "Super admin" : "Admin (read-only)"}</span>
            <div className="admin-refresh">
              <span className="admin-updated">{updatedAt ? `Updated ${formatDate(updatedAt)}` : "Loading…"}</span>
              <label>
                Auto refresh
                <select
                  value={seconds}
                  onChange={(e) => {
                    const next = Number(e.target.value);
                    setSeconds(next);
                    window.localStorage.setItem(STORAGE_KEY, String(next));
                  }}
                >
                  {REFRESH_CHOICES.map((c) => (
                    <option key={c.seconds} value={c.seconds}>{c.label}</option>
                  ))}
                </select>
              </label>
              <button className="admin-button" onClick={() => fire(true)}>Refresh now</button>
            </div>
          </header>
          <div className="admin-content">{children}</div>
        </div>
      </div>
    </AdminContext.Provider>
  );
}
