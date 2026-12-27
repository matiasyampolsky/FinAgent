"use client";

import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import { DemoBanner } from "@/components/DemoBanner";
import { MarkdownMessage } from "@/components/MarkdownMessage";
import { SummarySidebar } from "@/components/SummarySidebar";
import { ToolCallsPanel } from "@/components/ToolCallsPanel";
import { formatMonthLabel } from "@/lib/format";
import type { ApiErrorEnvelope, ChatApiResponse, ChatMessage } from "@/lib/types";

const SUGGESTED_QUESTIONS = [
  "How much did I spend on food this month?",
  "Compare November and December.",
  "What are my top 5 merchants this year?",
  "Which subscriptions am I paying?",
  "Did I have any unusual charges?",
] as const;

const MAX_MESSAGE_LEN = 500;

interface FinanceWorkspaceProps {
  initialMonth: string;
}

export function FinanceWorkspace({ initialMonth }: FinanceWorkspaceProps) {
  const [month, setMonth] = useState(initialMonth);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastFailedMessage, setLastFailedMessage] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ behavior: "smooth" });
  }, [messages, sending]);

  async function sendMessage(rawText: string, { appendUser = true } = {}) {
    const trimmed = rawText.trim();
    if (!trimmed || sending) return;
    if (trimmed.length > MAX_MESSAGE_LEN) {
      setError(`Messages must be ${MAX_MESSAGE_LEN} characters or fewer.`);
      return;
    }

    setSending(true);
    setError(null);
    setLastFailedMessage(null);

    if (appendUser) {
      setDraft("");
      setMessages((prev) => [
        ...prev,
        { id: `u-${Date.now()}-${prev.length}`, role: "user", content: trimmed },
      ]);
    }

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          conversation_id: conversationId ?? undefined,
          message: trimmed,
        }),
      });

      if (response.status === 401) {
        window.location.reload();
        return;
      }

      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as ApiErrorEnvelope | null;
        setError(body?.error?.message ?? "Something went wrong. Please retry.");
        setLastFailedMessage(trimmed);
        return;
      }

      const data = (await response.json()) as ChatApiResponse;
      setConversationId(data.conversation_id);
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}-${prev.length}`,
          role: "assistant",
          content: data.answer,
          toolCalls: data.tool_calls,
          latencyMs: data.latency_ms,
        },
      ]);
    } catch {
      setError("Network error while contacting the assistant. Please retry.");
      setLastFailedMessage(trimmed);
    } finally {
      setSending(false);
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void sendMessage(draft);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void sendMessage(draft);
    }
  }

  function handleNewChat() {
    setMessages([]);
    setConversationId(null);
    setError(null);
    setLastFailedMessage(null);
    setDraft("");
  }

  async function handleSignOut(revokeAll = false) {
    await fetch("/api/auth/logout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ revoke_all: revokeAll }),
    });
    window.location.reload();
  }

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex flex-wrap items-center gap-3">
            <div
              className="flex h-9 w-9 items-center justify-center rounded-lg bg-teal-700 text-sm font-bold text-white"
              aria-hidden="true"
            >
              FA
            </div>
            <div>
              <h1 className="text-base font-bold leading-tight text-slate-900">FinAgent</h1>
              <p className="text-xs text-slate-500">Personal finance Q&amp;A</p>
            </div>
            <DemoBanner />
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleNewChat}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 transition hover:bg-slate-100"
            >
              New chat
            </button>
            <button
              type="button"
              onClick={() => void handleSignOut(false)}
              className="rounded-lg px-3 py-1.5 text-sm font-medium text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
            >
              Sign out
            </button>
            <button
              type="button"
              onClick={() => void handleSignOut(true)}
              title="Revoke all active sessions across all browsers"
              className="rounded-lg px-2.5 py-1.5 text-xs font-medium text-slate-500 transition hover:bg-red-50 hover:text-red-700"
            >
              Sign out all
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto grid max-w-7xl grid-cols-1 gap-6 px-4 py-6 sm:px-6 lg:grid-cols-[1fr_360px]">
        <section
          aria-label="Conversation"
          className="flex min-h-[70vh] flex-col rounded-2xl border border-slate-200 bg-white shadow-sm"
        >
          <div
            aria-live="polite"
            className="flex-1 space-y-4 overflow-y-auto px-4 py-5 sm:px-6"
          >
            {messages.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center py-10 text-center">
                <div
                  className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-teal-50 text-teal-700"
                  aria-hidden="true"
                >
                  <svg
                    className="h-6 w-6"
                    fill="none"
                    viewBox="0 0 24 24"
                    stroke="currentColor"
                    strokeWidth={1.8}
                  >
                    <path
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      d="M8 10h.01M12 10h.01M16 10h.01M21 12c0 4.418-4.03 8-9 8a9.86 9.86 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z"
                    />
                  </svg>
                </div>
                <h2 className="text-lg font-semibold text-slate-900">
                  Ask anything about your spending
                </h2>
                <p className="mt-1 max-w-md text-sm text-slate-600">
                  Every number is computed directly from PostgreSQL through typed read-only tools.
                  Reference date: <span className="font-mono font-medium">2026-12-31</span>.
                </p>

                <div className="mt-6 flex max-w-xl flex-wrap justify-center gap-2">
                  {SUGGESTED_QUESTIONS.map((question) => (
                    <button
                      key={question}
                      type="button"
                      onClick={() => void sendMessage(question)}
                      className="rounded-full border border-slate-200 bg-slate-50 px-3.5 py-2 text-xs font-medium text-slate-700 transition hover:border-teal-300 hover:bg-teal-50 hover:text-teal-900"
                    >
                      {question}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg) => (
                <article
                  key={msg.id}
                  className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  <div
                    className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                      msg.role === "user"
                        ? "bg-teal-700 text-white"
                        : "border border-slate-200 bg-slate-50 text-slate-900"
                    }`}
                  >
                    <p className="sr-only">
                      {msg.role === "user" ? "You said:" : "FinAgent replied:"}
                    </p>
                    {msg.role === "assistant" ? (
                      <MarkdownMessage content={msg.content} />
                    ) : (
                      <p className="whitespace-pre-wrap">{msg.content}</p>
                    )}
                    {msg.role === "assistant" && (
                      <ToolCallsPanel
                        toolCalls={msg.toolCalls ?? []}
                        latencyMs={msg.latencyMs}
                      />
                    )}
                  </div>
                </article>
              ))
            )}

            {sending && (
              <div className="flex justify-start" aria-busy="true">
                <div className="inline-flex items-center gap-2 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
                  <span className="h-2 w-2 animate-bounce rounded-full bg-teal-600" />
                  <span className="h-2 w-2 animate-bounce rounded-full bg-teal-600 [animation-delay:120ms]" />
                  <span className="h-2 w-2 animate-bounce rounded-full bg-teal-600 [animation-delay:240ms]" />
                  <span className="ml-1">Querying your data...</span>
                </div>
              </div>
            )}

            {error && (
              <div
                role="alert"
                className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
              >
                <span>{error}</span>
                {lastFailedMessage && (
                  <button
                    type="button"
                    onClick={() => void sendMessage(lastFailedMessage, { appendUser: false })}
                    disabled={sending}
                    className="rounded-lg bg-red-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-red-800 disabled:opacity-60"
                  >
                    Retry
                  </button>
                )}
              </div>
            )}

            <div ref={endRef} />
          </div>

          <form
            onSubmit={handleSubmit}
            className="border-t border-slate-200 bg-white p-4 sm:px-6"
          >
            <label htmlFor="chat-input" className="sr-only">
              Ask a question about your finances
            </label>
            <div className="flex items-end gap-2">
              <textarea
                id="chat-input"
                rows={1}
                maxLength={MAX_MESSAGE_LEN}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={handleKeyDown}
                disabled={sending}
                placeholder="Ask about your spending, e.g. 'And the month before?'"
                className="max-h-32 flex-1 resize-none rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-600 disabled:bg-slate-100"
              />
              <button
                type="submit"
                disabled={sending || !draft.trim()}
                className="rounded-xl bg-teal-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Send
              </button>
            </div>
            <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-500">
              <span>Press Enter to send, Shift+Enter for a new line.</span>
              <span className="tabular-nums">
                {draft.length}/{MAX_MESSAGE_LEN}
              </span>
            </div>
          </form>
        </section>

        <div className="lg:sticky lg:top-20 lg:self-start">
          <SummarySidebar
            month={month}
            onMonthChange={setMonth}
            onCategorySelect={(category, targetMonth) =>
              void sendMessage(
                `How much did I spend on ${category} in ${formatMonthLabel(targetMonth)}?`,
              )
            }
          />
        </div>
      </main>
    </div>
  );
}
