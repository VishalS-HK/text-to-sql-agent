import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";

// The agent only writes SELECT/WITH queries, so a small tokenizer covers what it
// produces, with no highlighting library in the bundle.
const KEYWORDS = new Set(
  (
    "select from where and or not in is null as on join left right inner outer full " +
    "cross group by order having limit offset distinct with union all except intersect " +
    "case when then else end asc desc between like ilike exists over partition interval " +
    "coalesce count sum avg min max extract date_trunc cast true false nulls first last"
  ).split(" "),
);

// One alternative per token kind; the first that matches at a position wins.
const TOKEN =
  /(--[^\n]*)|('(?:[^']|'')*'?)|("(?:[^"]|"")*"?)|(\b\d+(?:\.\d+)?\b)|([A-Za-z_][A-Za-z0-9_]*)/g;

function highlight(sql: string): ReactNode[] {
  const parts: ReactNode[] = [];
  let last = 0;
  for (const match of sql.matchAll(TOKEN)) {
    const [text, comment, string, , number, word] = match;
    const start = match.index;
    if (start > last) parts.push(sql.slice(last, start)); // spaces, operators, commas
    let className: string | null = null;
    if (comment) className = "text-muted-foreground italic";
    else if (string) className = "text-emerald-700 dark:text-emerald-400";
    else if (number) className = "text-amber-700 dark:text-amber-400";
    else if (word && KEYWORDS.has(word.toLowerCase()))
      className = "font-semibold text-sky-700 dark:text-sky-400";
    // Quoted identifiers and plain names keep the default colour.
    parts.push(className ? <span key={start} className={className}>{text}</span> : text);
    last = start + text.length;
  }
  parts.push(sql.slice(last));
  return parts;
}

/** Highlighted SQL, without a frame: for inline use in the live step list. */
export function SqlCode({ sql }: { sql: string }) {
  return (
    <pre className="overflow-x-auto rounded-md border bg-muted/50 p-3 font-mono text-xs leading-relaxed">
      <code>{highlight(sql)}</code>
    </pre>
  );
}

/**
 * The query behind an answer, collapsed by default so the answer stays in front.
 * `children` replaces the highlighted SQL as the body (the editor uses it).
 */
export function SqlBlock({
  sql,
  summary,
  children,
}: {
  sql: string;
  summary?: string;
  children?: ReactNode;
}) {
  return (
    <details className="group rounded-lg border">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2 text-sm text-muted-foreground select-none hover:text-foreground [&::-webkit-details-marker]:hidden">
        <ChevronRight className="size-4 transition-transform group-open:rotate-90" />
        <span className="font-medium">SQL</span>
        {summary && <span className="text-xs">· {summary}</span>}
      </summary>
      <div className="px-3 pb-3">{children ?? <SqlCode sql={sql} />}</div>
    </details>
  );
}
