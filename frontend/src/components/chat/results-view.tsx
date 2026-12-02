"use client";

import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { Cell, QueryResult } from "@/lib/api/types";
import { type ChartSpec, columnKind, pickChart, toNumber } from "@/lib/result-shape";
import { cn } from "@/lib/utils";

const NUMBER_FORMAT = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });

function formatCell(cell: Cell): string {
  const number = toNumber(cell);
  return number === null ? String(cell) : NUMBER_FORMAT.format(number);
}

/** Every row the server sent, with numbers right-aligned so their digits line up. */
function ResultsTable({ result }: { result: QueryResult }) {
  const numeric = result.columns.map((_, i) => columnKind(result.rows, i) === "number");
  const align = (i: number) => (numeric[i] ? "text-right tabular-nums" : "");
  return (
    // The cap on height keeps a 500-row result from pushing the chat off screen.
    <div className="max-h-80 overflow-auto rounded-lg border">
      <Table>
        <TableHeader className="sticky top-0 bg-background">
          <TableRow>
            {result.columns.map((column, i) => (
              <TableHead key={i} className={align(i)}>
                {column}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {result.rows.map((row, r) => (
            <TableRow key={r}>
              {row.map((cell, i) => (
                <TableCell key={i} className={align(i)}>
                  {cell === null ? (
                    <span className="text-muted-foreground italic">null</span>
                  ) : (
                    formatCell(cell)
                  )}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

// Axes and grid stay recessive (muted ink, no axis lines) so the data mark leads.
/** A timestamp as YYYY-MM-DD, in UTC like the ISO strings it came from. */
const formatDay = (t: number) => new Date(t).toISOString().slice(0, 10);

const TICK = { fill: "var(--muted-foreground)", fontSize: 12 };
const TOOLTIP_STYLE = {
  background: "var(--popover)",
  border: "1px solid var(--border)",
  borderRadius: 8,
  color: "var(--popover-foreground)",
  fontSize: 12,
};

/** One series, so no legend box: the caption names the measure instead. */
function ResultsChart({ spec }: { spec: ChartSpec }) {
  const tooltip = (
    <Tooltip
      contentStyle={TOOLTIP_STYLE}
      cursor={{ fill: "var(--muted)", stroke: "var(--border)" }}
      formatter={(value) => [NUMBER_FORMAT.format(Number(value)), spec.y]}
      labelFormatter={(label) => (spec.type === "line" ? formatDay(Number(label)) : label)}
    />
  );
  return (
    <figure className="rounded-lg border p-3">
      <figcaption className="mb-2 text-xs text-muted-foreground">
        {spec.y} by {spec.x}
      </figcaption>
      {spec.type === "line" ? (
        // A time axis spaces points by date, so a gap (months with no rows) shows as one.
        <ResponsiveContainer width="100%" height={240}>
          <LineChart
            data={spec.data.map((d) => ({ t: Date.parse(d.x), y: d.y }))}
            margin={{ top: 8, right: 16, bottom: 0, left: 0 }}
          >
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis
              dataKey="t"
              type="number"
              scale="time"
              domain={["dataMin", "dataMax"]}
              tick={TICK}
              tickLine={false}
              axisLine={false}
              tickFormatter={formatDay}
              minTickGap={24}
            />
            <YAxis
              tick={TICK}
              tickLine={false}
              axisLine={false}
              width={56}
              tickFormatter={(v: number) => NUMBER_FORMAT.format(v)}
            />
            {tooltip}
            <Line
              dataKey="y"
              type="linear" // a smoothed curve would invent values between points
              stroke="var(--chart-1)"
              strokeWidth={2}
              dot={spec.data.length <= 24 ? { r: 3, fill: "var(--chart-1)" } : false}
              activeDot={{ r: 5, stroke: "var(--background)", strokeWidth: 2 }}
            />
          </LineChart>
        </ResponsiveContainer>
      ) : (
        // Horizontal bars: long labels (film titles, names) stay readable.
        <ResponsiveContainer width="100%" height={spec.data.length * 28 + 32}>
          <BarChart data={spec.data} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid horizontal={false} stroke="var(--border)" />
            <XAxis
              type="number"
              tick={TICK}
              tickLine={false}
              axisLine={false}
              tickFormatter={(v: number) => NUMBER_FORMAT.format(v)}
            />
            <YAxis
              type="category"
              dataKey="x"
              tick={TICK}
              tickLine={false}
              axisLine={false}
              width={128}
              tickFormatter={(x: string) => (x.length > 18 ? `${x.slice(0, 17)}…` : x)}
            />
            {tooltip}
            <Bar dataKey="y" fill="var(--chart-1)" radius={[0, 4, 4, 0]} maxBarSize={14} />
          </BarChart>
        </ResponsiveContainer>
      )}
    </figure>
  );
}

function ViewToggle({ value, onChange }: { value: View; onChange: (v: View) => void }) {
  return (
    <div className="inline-flex rounded-md border p-0.5 text-xs" role="group" aria-label="Results view">
      {(["chart", "table"] as const).map((view) => (
        <button
          key={view}
          type="button"
          aria-pressed={value === view}
          onClick={() => onChange(view)}
          className={cn(
            "rounded px-2 py-0.5 capitalize text-muted-foreground hover:text-foreground",
            value === view && "bg-muted text-foreground",
          )}
        >
          {view}
        </button>
      ))}
    </div>
  );
}

type View = "chart" | "table";

/** The rows behind an answer: a chart when the shape fits one, the table always. */
export function ResultsView({ result }: { result: QueryResult }) {
  const spec = pickChart(result);
  // Open on the chart only when it shows everything: exactly (label, measure). With
  // more columns (a film list with rate and length) the table leads, chart one click away.
  const [view, setView] = useState<View>(spec && result.columns.length === 2 ? "chart" : "table");
  if (result.error || result.rows.length === 0) return null;
  return (
    <div className="space-y-2">
      {spec && <ViewToggle value={view} onChange={setView} />}
      {spec && view === "chart" ? <ResultsChart spec={spec} /> : <ResultsTable result={result} />}
      {result.truncated && (
        <p className="text-xs text-muted-foreground">
          Showing the first {result.rows.length} rows; the query matched more.
        </p>
      )}
    </div>
  );
}
