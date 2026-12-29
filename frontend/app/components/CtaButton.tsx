"use client";

import Link from "next/link";
import { useSessionUser } from "./AccountChip";
import WaitingListButton from "./WaitingListButton";

/** Call to action: signed-out visitors get the sign-up popup, signed-in people go to the studio. */
export default function CtaButton({ className, children }: { className: string; children: React.ReactNode }) {
  const user = useSessionUser();
  // /studio itself explains "you're on the waiting list" or "suspended".
  if (user) return <Link className={className} href="/studio">Open studio</Link>;
  return <WaitingListButton className={className} label={children} icon={false} />;
}
