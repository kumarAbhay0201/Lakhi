"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useSessionUser } from "./AccountChip";
import WaitingListButton from "./WaitingListButton";

const LINKS = [
  { label: "Features", href: "/#features" },
  { label: "Pricing", href: "/#pricing" },
  { label: "Blogs", href: "/blogs" },
];

/** Top navigation. On narrow screens the links and sign-up button sit behind a hamburger menu. */
export default function SiteNav({ current }: { current: string }) {
  const user = useSessionUser();
  const [active, setActive] = useState(current);
  const [open, setOpen] = useState(false);
  const nav = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => !nav.current?.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  function choose(label: string) {
    setActive(label);
    setOpen(false);
  }

  return (
    <nav className="site-nav" aria-label="Main navigation" ref={nav}>
      <Link className="brand" href="/" onClick={() => choose("Features")} aria-label="Sublimer home">
        <span className="brand-logo" aria-hidden="true"><img src="/sublime_logo_icon.png" alt="" /></span>
        <span>Sublimer</span>
      </Link>

      <div className={open ? "nav-menu open" : "nav-menu"} id="nav-menu">
        <div className="nav-links">
          {LINKS.map((item) => (
            <Link
              key={item.label}
              className={active === item.label ? "nav-link active" : "nav-link"}
              href={item.href}
              onClick={() => choose(item.label)}
            >
              {item.label}
            </Link>
          ))}
        </div>
        {user ? null : <WaitingListButton showAccount />}
      </div>

      {/* Signed in: the account chip stays in the bar, outside the menu. */}
      {user ? <div className="nav-account"><WaitingListButton showAccount /></div> : null}

      <button
        className="nav-toggle"
        type="button"
        aria-label={open ? "Close menu" : "Open menu"}
        aria-expanded={open}
        aria-controls="nav-menu"
        onClick={() => setOpen((o) => !o)}
      >
        <span /><span /><span />
      </button>
    </nav>
  );
}
