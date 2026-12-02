"use client";

// The sidebar's list of past conversations, from this browser's history. Each entry
// is a link to /?s=<id>; the chat loads whichever session the URL names.

import Link from "next/link";
import { useSearchParams } from "next/navigation";

import { useSessionHistory } from "@/lib/session-history";
import { cn } from "@/lib/utils";

export function SessionsSidebar() {
  const sessions = useSessionHistory();
  const active = useSearchParams().get("s");

  return (
    <nav aria-label="Conversations" className="flex min-h-0 flex-col gap-2">
      <h2 className="text-sm font-medium">Conversations</h2>
      {sessions.length === 0 ? (
        <p className="text-sm text-muted-foreground">No conversations yet.</p>
      ) : (
        <ul className="-mx-2 space-y-0.5 overflow-y-auto">
          {sessions.map((session) => (
            <li key={session.id}>
              <Link
                href={`/?s=${encodeURIComponent(session.id)}`}
                aria-current={session.id === active ? "page" : undefined}
                title={session.title}
                className={cn(
                  "block truncate rounded-md px-2 py-1.5 text-sm text-muted-foreground hover:bg-muted hover:text-foreground",
                  session.id === active && "bg-muted font-medium text-foreground",
                )}
              >
                {session.title}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </nav>
  );
}
