"use client";

import { useState } from "react";

import { StepsSummary } from "@/components/chat/agent-steps";
import { ResultsView } from "@/components/chat/results-view";
import { EditableSql } from "@/components/chat/sql-editor";
import type { ChatResponse, QueryResult, Status } from "@/lib/api/types";

// Shown when a turn ended some other way than a normal answer.
const STATUS_LABELS: Record<Exclude<Status, "answered">, string> = {
  step_limit: "Step limit reached",
  refused: "Declined",
  max_tokens: "Answer cut off",
};

export function UserMessage({ text }: { text: string }) {
  return (
    <div className="ml-auto max-w-[85%] rounded-2xl bg-muted px-4 py-2 whitespace-pre-wrap">
      {text}
    </div>
  );
}

/** One line on the rows behind an answer, shown next to the SQL. */
function resultSummary(result: QueryResult | null): string | undefined {
  if (!result) return undefined;
  if (result.error) return `failed when re-run: ${result.error}`;
  const rows = `${result.row_count} ${result.row_count === 1 ? "row" : "rows"}`;
  return `${rows}${result.truncated ? " (first ones only)" : ""} · ${result.elapsed_ms} ms`;
}

/** The user's edited SQL and its rows, shown in place of the agent's until Reset. */
interface Rerun {
  sql: string;
  result: QueryResult;
}

/** One answer: the text, how the agent got there, its rows, and the SQL behind it. */
export function AgentMessage({ response }: { response: ChatResponse }) {
  const { status, answer, sql, result, tool_calls } = response;
  const [rerun, setRerun] = useState<Rerun | null>(null);
  const shown = rerun?.result ?? result;
  return (
    <div className="space-y-3">
      {status !== "answered" && (
        <span className="inline-block rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-xs text-amber-700 dark:text-amber-400">
          {STATUS_LABELS[status]}
        </span>
      )}
      <StepsSummary calls={tool_calls} />
      <p className="whitespace-pre-wrap">{answer}</p>
      {rerun && (
        <p className="text-xs text-muted-foreground">
          The rows below come from your edited SQL; the answer above is about the
          agent&apos;s.
        </p>
      )}
      {/* The key remounts the view, so a rerun with a new shape picks its view afresh. */}
      {shown && <ResultsView key={rerun ? rerun.sql : "agent"} result={shown} />}
      {sql && (
        <EditableSql
          sql={rerun?.sql ?? sql}
          summary={resultSummary(shown)}
          edited={rerun !== null}
          onRun={(edited, rows) => setRerun({ sql: edited, result: rows })}
          onReset={() => setRerun(null)}
        />
      )}
    </div>
  );
}
