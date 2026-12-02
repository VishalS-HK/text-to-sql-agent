"use client";

import { ArrowUp } from "lucide-react";
import { useState, type FormEvent, type KeyboardEvent } from "react";

import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { MAX_QUESTION_CHARS } from "@/lib/config";

interface Props {
  onSend: (question: string) => void;
  disabled: boolean;
  placeholder: string;
}

/** The question box. Enter sends, Shift+Enter starts a new line. */
export function ChatInput({ onSend, disabled, placeholder }: Props) {
  const [text, setText] = useState("");
  const question = text.trim();
  const canSend = !disabled && question.length > 0;

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!canSend) return;
    onSend(question);
    setText("");
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // isComposing: Enter that confirms an IME character (e.g. Japanese) must not send.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  }

  return (
    <form onSubmit={submit} className="relative">
      <Textarea
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={onKeyDown}
        placeholder={placeholder}
        maxLength={MAX_QUESTION_CHARS}
        aria-label="Question"
        rows={1}
        className="max-h-48 min-h-12 resize-none pr-12"
      />
      <Button
        type="submit"
        size="icon"
        disabled={!canSend}
        aria-label="Send"
        className="absolute right-2 bottom-2"
      >
        <ArrowUp />
      </Button>
    </form>
  );
}
