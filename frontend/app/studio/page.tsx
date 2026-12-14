"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import AccountChip, { useSessionUser } from "../components/AccountChip";
import { fetchMe, type Me } from "../../lib/me";
import Studio from "./Studio";

function Shell({ children, chip }: { children: React.ReactNode; chip?: React.ReactNode }) {
  return (
    <main className="studio-page">
      <nav className="site-nav" aria-label="Main navigation">
        <Link className="brand" href="/">
          <span className="brand-logo" aria-hidden="true"><img src="/sublime_logo_icon.png" alt="" /></span>
          <span>Sublimer</span>
        </Link>
        {chip}
      </nav>
      <div className="studio-wrap">{children}</div>
    </main>
  );
}

export default function StudioPage() {
  const user = useSessionUser();
  const [me, setMe] = useState<Me | null>(null);
  const [failed, setFailed] = useState(false);

  const refresh = useCallback(() => {
    fetchMe().then((m) => { setMe(m); setFailed(false); }).catch(() => setFailed(true));
  }, []);
  useEffect(() => { if (user) refresh(); }, [user, refresh]);

  // Signed out: same plain 404 as /admin, so the page is not advertised.
  if (user === null) {
    return <main className="admin-denied"><h1>404</h1><p>This page could not be found.</p></main>;
  }
  if (user === undefined || (!me && !failed)) return <main className="admin-denied"><p>Loading…</p></main>;

  const chip = user ? <AccountChip user={user} /> : null;
  if (failed || !me) {
    return (
      <Shell chip={chip}>
        <section className="studio-card"><h1>Studio</h1><p className="studio-hint">The studio is unavailable right now. Please try again in a moment.</p>
          <button className="studio-button" onClick={refresh}>Try again</button></section>
      </Shell>
    );
  }
  if (me.access_status === "waitlist") {
    return (
      <Shell chip={chip}>
        <section className="studio-card">
          <h1>You&apos;re on the waiting list</h1>
          <p className="studio-hint">Thanks for signing up. We&apos;re letting people in a few at a time, and we&apos;ll open the studio for you as soon as you&apos;re approved.</p>
          <Link className="studio-button" href="/">Back to the site</Link>
        </section>
      </Shell>
    );
  }
  if (me.access_status === "suspended") {
    return (
      <Shell chip={chip}>
        <section className="studio-card"><h1>This account is suspended</h1><p className="studio-hint">If you think this is a mistake, please get in touch.</p></section>
      </Shell>
    );
  }
  return <Shell chip={chip}><Studio me={me} onMeChange={refresh} /></Shell>;
}
