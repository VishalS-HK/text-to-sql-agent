"use client";

// The conversation: past turns, the question being answered, and the input box.
// Follow-ups work by sending back the session_id of the first answer; the backend
// keeps the history, so the page only needs what it shows.
//
// The URL names the conversation (/?s=<id>), so reload, back/forward and the sidebar's
// links all work the same way: when ?s= changes, the chat loads that session.

import { RotateCcw, SquarePen } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { ChatInput } from "@/components/chat/chat-input";
import { LiveSteps } from "@/components/chat/agent-steps";
import { AgentMessage, UserMessage } from "@/components/chat/message";
import { Button } from "@/components/ui/button";
import { ApiError, getSession } from "@/lib/api/client";
import { chatStream } from "@/lib/api/stream";
import type { ChatResponse, ProgressEvent } from "@/lib/api/types";
import { forgetSession, rememberSession } from "@/lib/session-history";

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
  const [loading, setLoading] = useState(false); // fetching a past session's turns
  const request = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const router = useRouter();
  const urlSessionId = useSearchParams().get("s");

  // When ?s= changes (sidebar link, back/forward, "New chat"), switch conversations.
  // This adjusts state during render, React's pattern for following a changing input,
  // so the old conversation never flashes under the new URL. A URL that names the
  // session already on screen (a new chat just got its URL) changes nothing.
  const [syncedUrl, setSyncedUrl] = useState<string | null | undefined>(undefined);
  if (urlSessionId !== syncedUrl) {
    setSyncedUrl(urlSessionId);
    if (urlSessionId !== sessionId) {
      reset();
      setSessionId(urlSessionId);
      setLoading(urlSessionId !== null);
    }
  }

  // Fetch the turns of the session being loaded. The cleanup drops a late reply when
  // the user has moved on, so it can't land in another conversation.
  useEffect(() => {
    if (!loading || sessionId === null) return;
    let current = true;
    getSession(sessionId)
      .then((loaded) => current && setTurns(loaded))
      .catch((error) => {
        if (!current) return;
        const missing = error instanceof ApiError && error.status === 404;
        if (missing) forgetSession(sessionId); // e.g. the server's store was reset
        setFailure({
          question: "",
          message: missing
            ? "This conversation is no longer on the server."
            : error instanceof Error
              ? error.message
              : "Couldn't load this conversation.",
          retryable: false,
        });
      })
      .finally(() => current && setLoading(false));
    return () => {
      current = false;
    };
  }, [loading, sessionId]);

  // Leaving a conversation cancels its question in flight, so the answer can't be
  // added to the next one. (After an answer, request.current is already null.)
  useEffect(() => () => request.current?.abort(), [urlSessionId]);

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
      rememberSession(response.session_id, question);
      if (sessionId !== response.session_id) {
        // A new conversation: give it a URL, so it can be reloaded and found again.
        router.replace(`/?s=${encodeURIComponent(response.session_id)}`, { scroll: false });
      }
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

  /** Clear the screen. "New chat" also cancels the question in flight. */
  function reset() {
    setTurns([]);
    setSessionId(null);
    setPending(null);
    setFailure(null);
    setEvents([]);
    setLoading(false);
  }

  function newChat() {
    request.current?.abort();
    request.current = null;
    reset();
    router.push("/");
  }

  const empty = turns.length === 0 && !pending && !failure && !loading;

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
          {loading && <p className="text-sm text-muted-foreground">Loading conversation…</p>}
          {turns.map((turn, index) => (
            // Keyed by session too, so a results view's chart/table choice doesn't
            // carry over to the same position in another conversation.
            <div key={`${sessionId}-${index}`} className="space-y-4">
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
              {failure.question && <UserMessage text={failure.question} />}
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
          disabled={pending !== null || loading}
          placeholder={turns.length ? "Ask a follow-up…" : "Ask a question about the data…"}
        />
      </div>
      <div ref={bottom} aria-hidden />
    </div>
  );
}
