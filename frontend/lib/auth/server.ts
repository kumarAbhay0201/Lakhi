import { createNeonAuth } from "@neon/auth/next/server";

// Server-only: NEON_AUTH_BASE_URL and NEON_AUTH_COOKIE_SECRET must never be
// exposed through NEXT_PUBLIC_* variables.
export const auth = createNeonAuth({
  baseUrl: process.env.NEON_AUTH_BASE_URL!,
  cookies: {
    secret: process.env.NEON_AUTH_COOKIE_SECRET!,
    // The session cookie is set by Next.js, so "lax" is needed for the
    // redirect back from Google to carry it.
    sameSite: "lax",
  },
});
