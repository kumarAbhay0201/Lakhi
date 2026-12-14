"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { clearApiToken } from "../../lib/api";
import { getSessionUser, signOut, type SessionUser } from "../../lib/auth/client";
import { fetchMe, type Me } from "../../lib/me";

function Avatar({ user }: { user: SessionUser }) {
  const [failed, setFailed] = useState(false);
  const initial = (user.name || user.email).trim().charAt(0).toUpperCase();
  if (!user.image || failed) return <span className="account-avatar account-avatar-fallback" aria-hidden="true">{initial}</span>;
  return (
    // Google avatars are served from googleusercontent.com; no-referrer keeps them loading.
    <img className="account-avatar" src={user.image} alt="" referrerPolicy="no-referrer" onError={() => setFailed(true)} />
  );
}

const PLAN_NAME = { free: "Free plan", pro: "Pro plan", editors_pro: "Editors Pro plan" } as const;

/** Signed-in account menu for the site nav: picture, name, plan, quota, studio, sign out. */
export function useSessionUser() {
  const [user, setUser] = useState<SessionUser | null | undefined>(undefined);
  useEffect(() => {
    let cancelled = false;
    getSessionUser().then((u) => !cancelled && setUser(u)).catch(() => !cancelled && setUser(null));
    return () => { cancelled = true; };
  }, []);
  return user;
}

export default function AccountChip({ user }: { user: SessionUser }) {
  const [open, setOpen] = useState(false);
  const [me, setMe] = useState<Me | null>(null);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    fetchMe().then(setMe).catch(() => setMe(null));
  }, []);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const quota = me?.quota.auto_caption;
  const firstName = user.name.split(" ")[0];

  async function handleSignOut() {
    clearApiToken();
    await signOut();
    window.location.replace("/");
  }

  return (
    <div className="account" ref={box}>
      <button className="account-button" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <Avatar user={user} />
        <span className="account-name">{firstName}</span>
      </button>
      {open ? (
        <div className="account-menu" role="menu">
          <div className="account-who">
            <Avatar user={user} />
            <div><strong>{user.name}</strong><span>{user.email}</span></div>
          </div>
          {me ? (
            <div className="account-plan">
              <span>{PLAN_NAME[me.plan_code]}</span>
              {me.access_status === "active" && quota ? <b>{quota.used} of {quota.limit} captions used this month</b> : null}
              {me.access_status === "waitlist" ? <b>On the waiting list</b> : null}
              {me.access_status === "suspended" ? <b>Account suspended</b> : null}
            </div>
          ) : null}
          {me?.access_status === "active" ? <Link role="menuitem" href="/studio" onClick={() => setOpen(false)}>Open studio</Link> : null}
          {me?.admin_role ? <Link role="menuitem" href="/admin" onClick={() => setOpen(false)}>Admin</Link> : null}
          <button role="menuitem" onClick={handleSignOut}>Sign out</button>
        </div>
      ) : null}
    </div>
  );
}
