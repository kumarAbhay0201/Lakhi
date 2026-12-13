"use client";

import { useEffect, useState } from "react";
import { getBackendToken, registerForWaitingList } from "../../../lib/auth/client";

export default function AuthCallbackPage() {
  const [message, setMessage] = useState("Completing Google sign-in...");

  useEffect(() => {
    let cancelled = false;

    async function completeSignIn() {
      try {
        const token = await getBackendToken();
        if (!token) throw new Error("Google sign-in did not create a session.");

        const result = await registerForWaitingList(token);
        if (!cancelled) {
          setMessage(result);
          window.setTimeout(() => window.location.replace("/"), 1200);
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
