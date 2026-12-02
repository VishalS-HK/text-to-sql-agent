"use client";

// A small badge in the header: can the browser reach the API, and can the API reach
// the database? It is the first real use of the API client, and it checks that
// NEXT_PUBLIC_API_URL and the backend's CORS_ORIGINS are set up right.

import { useEffect, useState } from "react";

import { getHealth } from "@/lib/api/client";
import { cn } from "@/lib/utils";

type State = "checking" | "ok" | "degraded" | "offline";

const LABELS: Record<State, string> = {
  checking: "Checking API…",
  ok: "API online",
  degraded: "Database down",
  offline: "API offline",
};

const DOT: Record<State, string> = {
  checking: "bg-muted-foreground animate-pulse",
  ok: "bg-emerald-500",
  degraded: "bg-amber-500",
  offline: "bg-red-500",
};

const POLL_MS = 30_000;

export function ApiStatus() {
  const [state, setState] = useState<State>("checking");
  const [detail, setDetail] = useState("");

  useEffect(() => {
    let active = true; // ignore answers that arrive after unmount
    const check = () =>
      getHealth()
        .then((health) => {
          if (!active) return;
          setState(health.database ? "ok" : "degraded");
          setDetail(health.version ? `Backend v${health.version}` : "");
        })
        .catch((error: Error) => {
          if (!active) return;
          setState("offline");
          setDetail(error.message);
        });
    check();
    const timer = setInterval(check, POLL_MS);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  return (
    <span
      className="inline-flex items-center gap-2 rounded-full border px-2.5 py-1 text-xs text-muted-foreground"
      title={detail || undefined}
      role="status"
    >
      <span className={cn("size-2 rounded-full", DOT[state])} aria-hidden />
      {LABELS[state]}
    </span>
  );
}
