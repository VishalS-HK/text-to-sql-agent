"use client";

// The conversation: past turns, the question being answered, and the input box.
// Follow-ups work by sending back the session_id of the first answer; the backend
// keeps the history, so the page only needs what it shows.

import { RotateCcw, SquarePen } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { ChatInput } from "@/components/chat/chat-input";
import { LiveSteps } from "@/components/chat/agent-steps";
import { AgentMessage, UserMessage } from "@/components/chat/message";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import { chatStream } from "@/lib/api/stream";
import type { ChatResponse, ProgressEvent } from "@/lib/api/types";

const EXAMPLES = [
  "Which 5 films were rented the most?",
  "How much revenue did each store make per month in 2022?",
  "Which film categories bring in the most revenue?",
];

interface Turn {
  question: string;
  response: ChatResponse;
}

interface Failure {
  question: string;
  message: string;
  /** False when retrying can't help: the session is unknown (404) or full (409). */
  retryable: boolean;
}

export function Chat() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [pending, setPending] = useState<string | null>(null); // question in flight
  const [failure, setFailure] = useState<Failure | null>(null);
  const [events, setEvents] = useState<ProgressEvent[]>([]); // steps of the pending turn
  const request = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);

  // Keep the newest message in view. `bottom` is an empty marker after the sticky input
  // bar, at the very end of the scroll area. Scrolling to the end of the messages
  // would leave the newest lines behind the bar, and scrolling to the bar itself does
  // nothing, because a sticky element always counts as already in view.
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns, pending, failure, events]);

  async function send(question: string) {
    const controller = new AbortController();
    request.current = controller;
    setPending(question);
    setFailure(null);
    setEvents([]);
    try {
      const response = await chatStream(
        { question, session_id: sessionId ?? undefined },
        // Ignore events from a request that "New chat" has already replaced.
        (event) => request.current === controller && setEvents((old) => [...old, event]),
        controller.signal,
      );
      setTurns((previous) => [...previous, { question, response }]);
      setSessionId(response.session_id);
    } catch (error) {
      if (controller.signal.aborted) return; // "New chat" cancelled it
      const status = error instanceof ApiError ? error.status : 0;
      setFailure({
        question,
        message: error instanceof Error ? error.message : "Something went wrong.",
        retryable: status !== 404 && status !== 409,
      });
    } finally {
      if (request.current === controller) {
        request.current = null;
        setPending(null);
        setEvents([]);
      }
    }
  }

  function newChat() {
    request.current?.abort();
    request.current = null;
    setTurns([]);
    setSessionId(null);
    setPending(null);
    setFailure(null);
    setEvents([]);
  }

  const empty = turns.length === 0 && !pending && !failure;

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col px-4">
      {empty ? (
        <div className="flex flex-1 flex-col justify-center gap-6 py-8">
          <div className="space-y-2">
            <h1 className="text-2xl font-semibold tracking-tight">Ask the database a question</h1>
            <p className="text-muted-foreground">
              Plain English in, SQL and results out, from the Pagila DVD-rental sample
              database. Follow-ups such as &ldquo;now only for store 1&rdquo; refine the last
              answer.
            </p>
          </div>
          <div className="grid gap-2">
            {EXAMPLES.map((example) => (
              <button
                key={example}
                type="button"
                onClick={() => send(example)}
                className="rounded-lg border px-3 py-2 text-left text-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
              >
                {example}
              </button>
            ))}
          </div>
        </div>
      ) : (
        <div className="flex-1 space-y-6 py-6" aria-live="polite">
          {turns.map((turn, index) => (
            <div key={index} className="space-y-4">
              <UserMessage text={turn.question} />
              <AgentMessage response={turn.response} />
            </div>
          ))}
          {pending && (
            <div className="space-y-4">
              <UserMessage text={pending} />
              <LiveSteps events={events} />
            </div>
          )}
          {failure && (
            <div className="space-y-4">
              <UserMessage text={failure.question} />
              <div
                role="alert"
                className="flex flex-wrap items-center gap-3 rounded-lg border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm"
              >
                <span className="flex-1">{failure.message}</span>
                {failure.retryable ? (
                  <Button size="sm" variant="outline" onClick={() => send(failure.question)}>
                    <RotateCcw /> Retry
                  </Button>
                ) : (
                  <Button size="sm" variant="outline" onClick={newChat}>
                    <SquarePen /> New chat
                  </Button>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      <div className="sticky bottom-0 space-y-2 bg-background pt-2 pb-4">
        {!empty && (
          <Button size="sm" variant="ghost" onClick={newChat}>
            <SquarePen /> New chat
          </Button>
        )}
        <ChatInput
          onSend={send}
          disabled={pending !== null}
          placeholder={turns.length ? "Ask a follow-up…" : "Ask a question about the data…"}
        />
      </div>
      <div ref={bottom} aria-hidden />
    </div>
  );
}
