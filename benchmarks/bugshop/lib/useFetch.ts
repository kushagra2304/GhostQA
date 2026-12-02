"use client";

import { useEffect, useState } from "react";

type State<T> = { data: T | null; error: string | null; status: number | null; loading: boolean };

/** Minimal GET hook. Re-fetches when the URL changes; pass null to skip. */
export function useFetch<T>(url: string | null, reloadKey = 0): State<T> {
  const [state, setState] = useState<State<T>>({ data: null, error: null, status: null, loading: !!url });

  useEffect(() => {
    if (!url) return;
    let cancelled = false;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- reset before refetch
    setState((s) => ({ ...s, loading: true }));
    fetch(url)
      .then(async (res) => {
        const body = await res.json().catch(() => ({}));
        if (cancelled) return;
        setState({
          data: res.ok ? (body as T) : null,
          error: res.ok ? null : (body.error ?? `Request failed (${res.status})`),
          status: res.status,
          loading: false,
        });
      })
      .catch(() => {
        if (!cancelled) setState({ data: null, error: "Network error", status: null, loading: false });
      });
    return () => {
      cancelled = true;
    };
  }, [url, reloadKey]);

  return state;
}

export async function sendJson(url: string, method: string, body?: unknown) {
  const res = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  return { ok: res.ok, status: res.status, data };
}
