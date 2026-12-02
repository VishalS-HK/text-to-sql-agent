import type { ChatResponse, Status } from "@/lib/api/types";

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

/** One answer: the text, then the SQL that produced it and how many rows came back. */
export function AgentMessage({ response }: { response: ChatResponse }) {
  const { status, answer, sql, result } = response;
  return (
    <div className="space-y-3">
      {status !== "answered" && (
        <span className="inline-block rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-xs text-amber-700 dark:text-amber-400">
          {STATUS_LABELS[status]}
        </span>
      )}
      <p className="whitespace-pre-wrap">{answer}</p>
      {sql && (
        <pre className="overflow-x-auto rounded-lg border bg-muted/50 p-3 font-mono text-xs">
          {sql}
        </pre>
      )}
      {result && (
        <p className="text-xs text-muted-foreground">
          {result.error
            ? `The query failed when re-run: ${result.error}`
            : `${result.row_count} ${result.row_count === 1 ? "row" : "rows"}` +
              (result.truncated ? " (more exist; only the first ones were returned)" : "") +
              ` · ${result.elapsed_ms} ms`}
        </p>
      )}
    </div>
  );
}
