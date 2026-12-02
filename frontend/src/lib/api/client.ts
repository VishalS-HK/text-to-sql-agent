// A small typed client for the backend API. Every call either returns the parsed body
// or throws an ApiError, so components handle one error type with a readable message.
// The streaming endpoint (/chat/stream) has its own reader in stream.ts.

import { API_URL } from "@/lib/config";
import type {
  ChatRequest,
  ChatResponse,
  ErrorBody,
  HealthResponse,
  QueryResult,
  Turn,
} from "@/lib/api/types";

export class ApiError extends Error {
  /** HTTP status, or 0 when the request never got a response (offline, CORS). */
  readonly status: number;
  /** The backend's X-Request-ID, to find this request in the server logs. */
  readonly requestId: string | null;

  constructor(message: string, status: number, requestId: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.requestId = requestId;
  }
}

/** fetch, with "no response at all" turned into an ApiError (status 0). */
export async function send(path: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch (error) {
    // We cancelled it ourselves (AbortController): not an API failure, let it through.
    if (init?.signal?.aborted) throw error;
    // fetch only rejects when there is no response at all: server down, wrong
    // NEXT_PUBLIC_API_URL, or a CORS rejection (the browser hides which one).
    throw new ApiError(`Can't reach the API at ${API_URL}. Is the backend running?`, 0);
  }
}

/** An ApiError for a non-2xx response, with the backend's message and request ID. */
export async function failure(
  response: Response,
  invalidMessage?: string,
): Promise<ApiError> {
  return new ApiError(
    await errorMessage(response, invalidMessage),
    response.status,
    response.headers.get("X-Request-ID"),
  );
}

/** `invalidMessage` replaces the generic text for a 422 (the body failed validation). */
async function request<T>(path: string, init?: RequestInit, invalidMessage?: string): Promise<T> {
  const response = await send(path, init);
  if (!response.ok) throw await failure(response, invalidMessage);
  return (await response.json()) as T;
}

/** The backend's own message when it sent {"error": ...}, else a generic one. */
async function errorMessage(
  response: Response,
  invalidMessage = "The question was empty or too long.",
): Promise<string> {
  try {
    const body = (await response.json()) as Partial<ErrorBody> & { detail?: unknown };
    if (typeof body.error === "string") return body.error;
    // FastAPI's 422 validation errors use {"detail": [...]} instead.
    if (response.status === 422) return invalidMessage;
  } catch {
    // Not JSON (e.g. a proxy's HTML error page): fall through.
  }
  return `The API answered ${response.status} ${response.statusText}.`.trim();
}

/**
 * GET /health. A 503 still has a useful body (database: false), so it is returned
 * rather than thrown; only "can't reach the API" throws.
 */
export async function getHealth(): Promise<HealthResponse> {
  try {
    return await request<HealthResponse>("/health", { cache: "no-store" });
  } catch (error) {
    if (error instanceof ApiError && error.status === 503) {
      return { status: "degraded", database: false, version: "" };
    }
    throw error;
  }
}

/** POST /chat: ask one question. Send back the returned session_id for a follow-up. */
export function chat(body: ChatRequest, signal?: AbortSignal): Promise<ChatResponse> {
  return request<ChatResponse>("/chat", {
    method: "POST",
    body: JSON.stringify(body),
    signal,
  });
}

/** GET /sessions/{id}: the turns of one conversation, oldest first. */
export function getSession(sessionId: string): Promise<Turn[]> {
  return request<Turn[]>(`/sessions/${encodeURIComponent(sessionId)}`);
}

/**
 * POST /sql/run: run SQL the user edited, through the same guard as the agent's.
 * A rejected or failed query still resolves, with `error` set; only HTTP failures throw.
 */
export function runSql(sql: string, signal?: AbortSignal): Promise<QueryResult> {
  return request<QueryResult>(
    "/sql/run",
    { method: "POST", body: JSON.stringify({ sql }), signal },
    "The SQL was empty or too long.",
  );
}
