"use client";

import { useEffect, useState } from "react";
import { clearSignInPending, resolveSignIn } from "../../../lib/auth/flow";

export default function AuthCallbackPage() {
  const [message, setMessage] = useState("Completing Google sign-in...");

  useEffect(() => {
    let cancelled = false;
    const home = (ms: number) => window.setTimeout(() => window.location.replace("/"), ms);

    async function completeSignIn() {
      try {
        const outcome = await resolveSignIn();
        if (cancelled) return;
        clearSignInPending();
        if (outcome.kind === "active") {
          setMessage("Welcome back. Opening your studio...");
          window.location.replace("/studio");
        } else if (outcome.kind === "suspended") {
          setMessage("This account is suspended.");
          home(2500);
        } else if (outcome.kind === "waitlist") {
          setMessage(`${outcome.message} We'll let you in as soon as you're approved.`);
          home(2500);
        } else {
          // Never guess: a failed lookup is not the same as "waiting list".
          setMessage("Signed in, but we couldn't check your access. Please try again in a moment.");
          home(3500);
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
