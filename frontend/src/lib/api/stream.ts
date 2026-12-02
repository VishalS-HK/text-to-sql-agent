// POST /chat/stream: the same turn as POST /chat, but the agent's steps arrive as
// Server-Sent Events while it works. The browser's EventSource only does GET, so this
// reads the response body with fetch and splits the SSE frames itself.

import { ApiError, failure, send } from "@/lib/api/client";
import type { ChatRequest, ChatResponse, ProgressEvent } from "@/lib/api/types";

/**
 * Ask one question, calling `onEvent` for each step, tool call and tool result.
 * Resolves with the final response (the body /chat would have returned) and throws
 * an ApiError like chat() does, including for an error event sent mid-stream.
 */
export async function chatStream(
  body: ChatRequest,
  onEvent: (event: ProgressEvent) => void,
  signal?: AbortSignal,
): Promise<ChatResponse> {
  const response = await send("/chat/stream", {
    method: "POST",
    body: JSON.stringify(body),
    signal,
  });
  // A bad request or unknown session fails before streaming starts, as a plain error.
  if (!response.ok) throw await failure(response);
  const requestId = response.headers.get("X-Request-ID");
  if (!response.body) throw new ApiError("The browser can't read a streamed response.", 0);

  for await (const { event, data } of readEvents(response.body)) {
    if (event === "final") return data as ChatResponse;
    if (event === "error") {
      const { error, status } = data as { error: string; status: number };
      throw new ApiError(error, status, requestId);
    }
    onEvent({ ...(data as object), type: event } as ProgressEvent);
  }
  // The server always ends with final or error, so this is a dropped connection.
  throw new ApiError("The connection closed before the answer arrived. Try again.", 0, requestId);
}

/** Parse an SSE body into {event, data} pairs. Frames end with a blank line. */
async function* readEvents(
  body: ReadableStream<Uint8Array>,
): AsyncGenerator<{ event: string; data: unknown }> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) return;
      // A network chunk can hold several frames, or end in the middle of one (even
      // mid-character: `stream: true` holds back a split UTF-8 sequence). Keep the
      // unfinished tail in the buffer until the rest of it arrives.
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n?/g, "\n");
      let end: number;
      while ((end = buffer.indexOf("\n\n")) !== -1) {
        const frame = parseFrame(buffer.slice(0, end));
        buffer = buffer.slice(end + 2);
        if (frame) yield frame;
      }
    }
  } finally {
    reader.releaseLock();
  }
}

function parseFrame(frame: string): { event: string; data: unknown } | null {
  let event = "message"; // the SSE default when a frame names no event
  const data: string[] = [];
  for (const line of frame.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
    // Other lines (":" comments, id:, retry:) carry nothing we use.
  }
  return data.length ? { event, data: JSON.parse(data.join("\n")) } : null;
}
