import { Check, ChevronRight, LoaderCircle, X } from "lucide-react";

import { SqlCode } from "@/components/chat/sql-block";
import type { ProgressEvent, ToolCall } from "@/lib/api/types";

type State = "running" | "ok" | "error";

interface ToolRow {
  key: string;
  name: string;
  input: Record<string, unknown>;
  state: State;
}

/** What the agent is doing, in words. Unknown tools fall back to their name. */
function describe(name: string, input: Record<string, unknown>): string {
  if (name === "list_tables") return "Listed the tables";
  if (name === "describe_table") return `Read the columns of ${String(input.table_name)}`;
  if (name === "run_sql") return "Ran a query";
  return name;
}

function ToolLine({ row }: { row: ToolRow }) {
  const icon = {
    running: <LoaderCircle className="size-3.5 animate-spin" />,
    ok: <Check className="size-3.5 text-emerald-600" />,
    error: <X className="size-3.5 text-destructive" />,
  }[row.state];
  const sql = row.name === "run_sql" ? String(row.input.sql ?? "") : "";
  return (
    <li className="space-y-1.5">
      <div className="flex items-center gap-2">
        {icon}
        <span>{describe(row.name, row.input)}</span>
        {/* The agent sees the error too, and usually fixes its query on the next step. */}
        {row.state === "error" && <span className="text-xs">(failed)</span>}
      </div>
      {/* The query being run right now; finished queries stay out of the way. */}
      {sql && row.state === "running" && <SqlCode sql={sql} />}
    </li>
  );
}

/** Fold the events so far into one row per tool, each updated by its tool_result. */
function toRows(events: ProgressEvent[]): ToolRow[] {
  const rows: ToolRow[] = [];
  for (const event of events) {
    if (event.type === "tool_call") {
      rows.push({ key: event.id, name: event.name, input: event.input, state: "running" });
    } else if (event.type === "tool_result") {
      const row = rows.find((r) => r.key === event.id);
      if (row) row.state = event.is_error ? "error" : "ok";
    }
  }
  return rows;
}

/** The turn in progress: each tool as it starts and finishes, then "Thinking…". */
export function LiveSteps({ events }: { events: ProgressEvent[] }) {
  const rows = toRows(events);
  const last = events.at(-1);
  // Between tools the agent is waiting on Claude: say so, with the step number.
  const thinking = !last || last.type !== "tool_call";
  const step = events.filter((e) => e.type === "step").length;
  return (
    <ul className="space-y-2 text-sm text-muted-foreground" aria-label="Agent progress">
      {rows.map((row) => (
        <ToolLine key={row.key} row={row} />
      ))}
      {thinking && (
        <li className="flex items-center gap-2 animate-pulse">
          <LoaderCircle className="size-3.5 animate-spin" />
          {step > 1 ? `Thinking (step ${step})…` : "Thinking…"}
        </li>
      )}
    </ul>
  );
}

/** A finished turn's tools, collapsed: how the agent got to its answer. */
export function StepsSummary({ calls }: { calls: ToolCall[] }) {
  if (calls.length === 0) return null;
  const failed = calls.filter((c) => c.is_error).length;
  return (
    <details className="group text-sm text-muted-foreground">
      <summary className="flex w-fit cursor-pointer list-none items-center gap-1 select-none hover:text-foreground [&::-webkit-details-marker]:hidden">
        <ChevronRight className="size-4 transition-transform group-open:rotate-90" />
        {calls.length} {calls.length === 1 ? "tool call" : "tool calls"}
        {failed > 0 && ` · ${failed} retried`}
      </summary>
      <ul className="mt-2 space-y-2 pl-5">
        {calls.map((call, index) => (
          <ToolLine
            key={index}
            row={{ key: String(index), ...call, state: call.is_error ? "error" : "ok" }}
          />
        ))}
      </ul>
    </details>
  );
}
