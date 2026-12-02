// TypeScript mirrors of the backend's response models (backend/app/main.py and the
// modules it imports). Keep them in step by hand: when a Pydantic model changes,
// change its twin here. Field names stay snake_case, exactly as the JSON arrives.

export type Status = "answered" | "step_limit" | "refused" | "max_tokens";

export type ErrorKind = "rejected" | "timeout" | "database";

/** One cell of a result row: whatever JSON value Postgres's value became. */
export type Cell = string | number | boolean | null;

/** executor.QueryResult: the rows of one query, or why it failed. */
export interface QueryResult {
  sql: string;
  columns: string[];
  rows: Cell[][]; // one array per row, in `columns` order
  row_count: number;
  truncated: boolean; // more rows existed than the server sends
  elapsed_ms: number;
  error: string | null;
  error_kind: ErrorKind | null;
}

/** agent.ToolCall: one tool the agent ran during the turn. */
export interface ToolCall {
  name: string;
  input: Record<string, unknown>;
  is_error: boolean;
}

export interface Usage {
  steps: number;
  input_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  output_tokens: number;
}

/** POST /chat request body. Omit session_id to start a new conversation. */
export interface ChatRequest {
  question: string;
  session_id?: string;
}

/** POST /chat response, and the `final` event of /chat/stream. */
export interface ChatResponse {
  session_id: string;
  status: Status;
  answer: string;
  sql: string | null;
  result: QueryResult | null;
  tool_calls: ToolCall[];
  usage: Usage;
}

/** GET /health. Returned with 503 (not thrown) when the database is down. */
export interface HealthResponse {
  status: "ok" | "degraded";
  database: boolean;
  version: string;
}

/** One entry of GET /sessions/{id}: `response` is the ChatResponse of that turn. */
export interface Turn {
  question: string;
  created_at: string;
  response: ChatResponse;
}

/** Every error body the API sends: {"error": "..."}. */
export interface ErrorBody {
  error: string;
}
