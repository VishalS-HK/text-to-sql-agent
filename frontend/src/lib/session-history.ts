// The conversations this browser started, kept in localStorage. The backend has no
// "list all sessions" endpoint on purpose: on a public demo it would show every
// visitor's questions. A session id works like a private link, so each browser lists
// only the ids it was given, and loads each one with GET /sessions/{id}.

import { useSyncExternalStore } from "react";

export interface SessionEntry {
  id: string;
  title: string; // the first question
  updatedAt: string; // ISO time of the last answer
}

const KEY = "text2sql.sessions";
const MAX_ENTRIES = 50;
const EMPTY: SessionEntry[] = [];
const listeners = new Set<() => void>();

// useSyncExternalStore needs the same array back until the data changes, so the
// parsed list is cached against the raw string it came from.
let cachedRaw: string | null = null;
let cachedList: SessionEntry[] = EMPTY;

function read(): SessionEntry[] {
  const raw = localStorage.getItem(KEY);
  if (raw !== cachedRaw) {
    cachedRaw = raw;
    try {
      const parsed: unknown = raw ? JSON.parse(raw) : [];
      cachedList = Array.isArray(parsed) ? (parsed as SessionEntry[]) : EMPTY;
    } catch {
      cachedList = EMPTY; // hand-edited or corrupt: start over rather than crash
    }
  }
  return cachedList;
}

function write(list: SessionEntry[]) {
  localStorage.setItem(KEY, JSON.stringify(list.slice(0, MAX_ENTRIES)));
  listeners.forEach((notify) => notify()); // the "storage" event only reaches other tabs
}

/** Record an answered turn: a new session goes on top, an old one moves there. */
export function rememberSession(id: string, firstQuestion: string) {
  const list = read();
  const existing = list.find((entry) => entry.id === id);
  const entry = {
    id,
    title: existing?.title ?? firstQuestion,
    updatedAt: new Date().toISOString(),
  };
  write([entry, ...list.filter((other) => other.id !== id)]);
}

/** Drop a session, e.g. one the server no longer knows (its database was reset). */
export function forgetSession(id: string) {
  write(read().filter((entry) => entry.id !== id));
}

function subscribe(notify: () => void) {
  listeners.add(notify);
  window.addEventListener("storage", notify); // another tab changed the list
  return () => {
    listeners.delete(notify);
    window.removeEventListener("storage", notify);
  };
}

/** The remembered sessions, newest first. Empty during server rendering. */
export function useSessionHistory(): SessionEntry[] {
  return useSyncExternalStore(subscribe, read, () => EMPTY);
}
