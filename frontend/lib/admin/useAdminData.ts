"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useAdmin } from "../../app/admin/AdminShell";
import { AdminApiError, adminFetch } from "./api";

type State<T> = { data: T | null; error: string | null; loading: boolean };

/**
 * Loads `path` now, whenever it changes, and on every refresh tick. Previous data stays
 * on screen while a refresh is in flight, so tables do not flicker. `path` may be a
 * function of "was this tick a manual Refresh now" (used to force a storage re-measure).
 * Pass null to skip loading.
 */
export function useAdminData<T>(path: string | null | ((manual: boolean) => string)) {
  const { tick, markUpdated } = useAdmin();
  const [state, setState] = useState<State<T>>({ data: null, error: null, loading: true });
  const request = useRef(0);
  const seenTick = useRef(tick.n);

  const resolved = typeof path === "function" ? null : path;
  const resolver = typeof path === "function" ? path : null;

  const load = useCallback(
    async (manual: boolean) => {
      const target = resolver ? resolver(manual) : resolved;
      if (!target) return;
      const id = ++request.current;
      setState((s) => ({ ...s, loading: true }));
      try {
        const data = await adminFetch<T>(target);
        if (id !== request.current) return;
        setState({ data, error: null, loading: false });
        markUpdated();
      } catch (error) {
        if (id !== request.current) return;
        const message = error instanceof AdminApiError ? error.message : "Could not load data.";
        setState((s) => ({ ...s, error: message, loading: false }));
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [resolved, markUpdated],
  );

  useEffect(() => {
    const isTick = tick.n !== seenTick.current;
    seenTick.current = tick.n;
    void load(isTick && tick.manual);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load, tick.n]);

  return { ...state, reload: () => load(true) };
}
