// Decides whether a query result can be drawn as a chart, and as which kind. Pure
// functions, no React: the rules are easy to read (and to test) on their own.
//
// The backend sends Postgres NUMERIC as a string ("4.99", to keep it exact) and dates
// as ISO strings, so the types are recognised from the values, not from JSON types.

import type { Cell, QueryResult } from "@/lib/api/types";

export type ColumnKind = "number" | "date" | "text";

/** A chart the result fits: `x` labels each point, `y` is the measured value. */
export interface ChartSpec {
  type: "line" | "bar";
  x: string; // column name
  y: string;
  data: { x: string; y: number }[];
}

// Bars past this count stop being readable; the table shows them better.
const MAX_BARS = 25;

const NUMERIC = /^-?\d+(\.\d+)?$/;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}/; // a date, or a timestamp starting with one

/** The cell as a number, or null when it isn't one. */
export function toNumber(cell: Cell): number | null {
  if (typeof cell === "number") return cell;
  if (typeof cell === "string" && NUMERIC.test(cell)) return Number(cell);
  return null;
}

/** What one column holds, judged on its non-null cells. All nulls counts as text. */
export function columnKind(rows: Cell[][], index: number): ColumnKind {
  const cells = rows.map((row) => row[index]).filter((cell) => cell !== null);
  if (cells.length === 0) return "text";
  if (cells.every((cell) => toNumber(cell) !== null)) return "number";
  if (cells.every((cell) => typeof cell === "string" && ISO_DATE.test(cell))) return "date";
  return "text";
}

/**
 * The chart that fits the result, or null to show only the table. The first column
 * labels the points and the first number column after it is drawn (more measures stay
 * in the table). Two shapes qualify:
 * - (date, number): a line over time, e.g. rentals per month
 * - (text, number) with few, distinct labels: a bar per label, e.g. revenue by category
 * Anything else, including results cut short by the row cap, stays a table: a chart of
 * part of the data would look complete when it isn't.
 */
export function pickChart(result: QueryResult): ChartSpec | null {
  const { columns, rows, truncated } = result;
  if (truncated || columns.length < 2 || rows.length < 2) return null;
  const yIndex = columns.findIndex((_, i) => i > 0 && columnKind(rows, i) === "number");
  if (yIndex === -1) return null;

  const data = rows
    .filter((row) => row[0] !== null && row[yIndex] !== null)
    .map((row) => ({ x: String(row[0]), y: toNumber(row[yIndex]) as number }));
  if (data.length < 2) return null;

  const [x, y] = [columns[0], columns[yIndex]];
  const xKind = columnKind(rows, 0);
  if (xKind === "date") {
    data.sort((a, b) => a.x.localeCompare(b.x)); // ISO strings sort by time
    return { type: "line", x, y, data };
  }
  if (xKind === "text") {
    const distinct = new Set(data.map((d) => d.x)).size === data.length;
    if (distinct && data.length <= MAX_BARS) return { type: "bar", x, y, data };
  }
  return null; // (number, number), e.g. ids against counts: no safe reading as a chart
}
