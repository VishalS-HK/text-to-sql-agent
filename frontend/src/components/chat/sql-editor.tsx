"use client";

// Edit-and-rerun for the SQL behind an answer. The edited SQL goes to POST /sql/run,
// which uses the same guard, read-only role and timeout as the agent, so the browser
// can't run anything the agent couldn't. The agent's own SQL is never lost: Reset
// brings it and its rows back.

import { Pencil, Play, RotateCcw } from "lucide-react";
import { useState, type KeyboardEvent } from "react";

import { SqlBlock, SqlCode } from "@/components/chat/sql-block";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { runSql } from "@/lib/api/client";
import type { QueryResult } from "@/lib/api/types";

interface EditableSqlProps {
  /** The SQL shown now: the agent's, or the user's last edit that ran. */
  sql: string;
  summary?: string;
  /** True when `sql` is the user's edit rather than the agent's. */
  edited: boolean;
  /** Called with the SQL as typed and its rows, after an edit runs without error. */
  onRun: (sql: string, result: QueryResult) => void;
  /** Go back to the agent's SQL and rows. */
  onReset: () => void;
}

export function EditableSql({ sql, summary, edited, onRun, onReset }: EditableSqlProps) {
  const [draft, setDraft] = useState<string | null>(null); // null: not editing
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function stopEditing() {
    setDraft(null);
    setError(null);
  }

  async function run() {
    if (draft === null || !draft.trim() || running) return;
    setRunning(true);
    setError(null);
    try {
      const result = await runSql(draft);
      // A rejected or failed query keeps the editor open, with the reason under it,
      // and the rows on screen stay those of the last query that worked.
      if (result.error) setError(result.error);
      else {
        onRun(draft, result);
        stopEditing();
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "The SQL could not be run.");
    } finally {
      setRunning(false);
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      void run();
    } else if (event.key === "Escape") {
      stopEditing();
    }
  }

  const label = edited ? `edited${summary ? ` · ${summary}` : ""}` : summary;

  if (draft === null) {
    return (
      <SqlBlock sql={sql} summary={label}>
        <SqlCode sql={sql} />
        <div className="mt-2 flex gap-2">
          <Button variant="outline" size="sm" onClick={() => setDraft(sql)}>
            <Pencil /> Edit
          </Button>
          {edited && (
            <Button variant="ghost" size="sm" onClick={onReset}>
              <RotateCcw /> Back to the agent&apos;s SQL
            </Button>
          )}
        </div>
      </SqlBlock>
    );
  }

  return (
    <SqlBlock sql={sql} summary={label}>
      <Textarea
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={onKeyDown}
        aria-label="SQL"
        aria-invalid={error !== null}
        spellCheck={false}
        autoFocus
        className="font-mono text-xs leading-relaxed md:text-xs"
      />
      {error && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          {error}
        </p>
      )}
      <div className="mt-2 flex items-center gap-2">
        <Button size="sm" onClick={() => void run()} disabled={running || !draft.trim()}>
          <Play /> {running ? "Running…" : "Run"}
        </Button>
        <Button variant="ghost" size="sm" onClick={stopEditing} disabled={running}>
          Cancel
        </Button>
        <span className="text-xs text-muted-foreground">⌘/Ctrl + Enter to run, Esc to cancel</span>
      </div>
    </SqlBlock>
  );
}
