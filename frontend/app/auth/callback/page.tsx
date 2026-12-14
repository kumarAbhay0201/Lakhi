"use client";

import { useEffect, useState } from "react";
import { getBackendToken, registerForWaitingList } from "../../../lib/auth/client";
import { fetchMe } from "../../../lib/me";

export default function AuthCallbackPage() {
  const [message, setMessage] = useState("Completing Google sign-in...");

  useEffect(() => {
    let cancelled = false;

    async function completeSignIn() {
      try {
        const token = await getBackendToken();
        if (!token) throw new Error("Google sign-in did not create a session.");

        const result = await registerForWaitingList(token);
        // Approved users go straight to the studio; everyone else lands back on the home page.
        const me = await fetchMe().catch(() => null);
        if (cancelled) return;
        if (!me) {
          // Never guess: a failed lookup is not the same as "waiting list".
          setMessage("Signed in, but we couldn't check your access. Please try again in a moment.");
          window.setTimeout(() => window.location.replace("/"), 3500);
        } else if (me.access_status === "active") {
          setMessage("Welcome back. Opening your studio...");
          window.location.replace("/studio");
        } else if (me.access_status === "suspended") {
          setMessage("This account is suspended.");
          window.setTimeout(() => window.location.replace("/"), 2500);
        } else {
          setMessage(`${result} We'll let you in as soon as you're approved.`);
          window.setTimeout(() => window.location.replace("/"), 2500);
        }
      } catch (error) {
        if (!cancelled) {
          setMessage(error instanceof Error ? error.message : "Google sign-in failed.");
        }
      }
    }

    void completeSignIn();
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <main style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: "24px" }}>
      <p role="status">{message}</p>
    </main>
  );
}
