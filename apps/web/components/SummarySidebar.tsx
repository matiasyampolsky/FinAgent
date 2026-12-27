"use client";

import { useEffect, useState } from "react";

import {
  MAX_MONTH,
  MIN_MONTH,
  formatAgorot,
  formatMonthLabel,
  shiftMonth,
} from "@/lib/format";
import type { ApiErrorEnvelope, MonthlySummary } from "@/lib/types";

interface SummarySidebarProps {
  month: string;
  onMonthChange: (nextMonth: string) => void;
  onCategorySelect: (category: string, month: string) => void;
}

export function SummarySidebar({
  month,
  onMonthChange,
  onCategorySelect,
}: SummarySidebarProps) {
  const [summary, setSummary] = useState<MonthlySummary | null>(null);
  const [loadedMonth, setLoadedMonth] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reloadCount, setReloadCount] = useState(0);

  const loading = loadedMonth !== `${month}:${reloadCount}`;

  useEffect(() => {
    const controller = new AbortController();
    const requestKey = `${month}:${reloadCount}`;

    fetch(`/api/summary?month=${encodeURIComponent(month)}`, {
      cache: "no-store",
      signal: controller.signal,
    })
      .then(async (response) => {
        if (!response.ok) {
          const body = (await response.json().catch(() => null)) as ApiErrorEnvelope | null;
          setError(body?.error?.message ?? "Could not load monthly summary.");
          setSummary(null);
          setLoadedMonth(requestKey);
          return;
        }
        const data = (await response.json()) as MonthlySummary;
        setError(null);
        setSummary(data);
        setLoadedMonth(requestKey);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setError("Network error while loading summary.");
        setSummary(null);
        setLoadedMonth(requestKey);
      });

    return () => {
      controller.abort();
    };
  }, [month, reloadCount]);

  const maxCategoryCents =
    summary && summary.categories.length > 0
      ? Math.max(...summary.categories.map((c) => c.total_cents))
      : 0;

  return (
    <aside
      aria-label="Monthly spending summary"
      className="flex flex-col gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => onMonthChange(shiftMonth(month, -1))}
          disabled={month <= MIN_MONTH}
          aria-label="Previous month"
          className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40"
        >
          ←
        </button>
        <div className="text-center">
          <p className="text-xs font-medium uppercase tracking-wide text-slate-500">Summary</p>
          <h2 className="text-base font-bold text-slate-900">{formatMonthLabel(month)}</h2>
        </div>
        <button
          type="button"
          onClick={() => onMonthChange(shiftMonth(month, 1))}
          disabled={month >= MAX_MONTH}
          aria-label="Next month"
          className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40"
        >
          →
        </button>
      </div>

      {loading && (
        <div aria-busy="true" className="space-y-3 py-2">
          <div className="h-16 animate-pulse rounded-xl bg-slate-100" />
          <div className="h-10 animate-pulse rounded-lg bg-slate-100" />
          <div className="h-4 animate-pulse rounded bg-slate-100" />
          <div className="h-4 animate-pulse rounded bg-slate-100" />
          <div className="h-4 animate-pulse rounded bg-slate-100" />
        </div>
      )}

      {!loading && error && (
        <div
          role="alert"
          className="space-y-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800"
        >
          <p>{error}</p>
          <button
            type="button"
            onClick={() => setReloadCount((c) => c + 1)}
            className="rounded-lg bg-red-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-red-800"
          >
            Retry
          </button>
        </div>
      )}

      {!loading && !error && summary && (
        <>
          <div className="rounded-xl border border-teal-100 bg-teal-50/70 p-4">
            <p className="text-xs font-medium text-teal-900">Total spent</p>
            <p className="mt-1 text-2xl font-bold tracking-tight text-teal-950">
              {formatAgorot(summary.total_spending_cents, summary.currency)}
            </p>
            <div className="mt-2 flex items-center justify-between text-xs text-teal-900/80">
              <span>Income: {formatAgorot(summary.total_income_cents, summary.currency)}</span>
              <span>{summary.transaction_count} expenses</span>
            </div>
          </div>

          <div>
            <h3 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Spending by category
            </h3>
            {summary.categories.length === 0 ? (
              <p className="text-sm text-slate-500">No expenses recorded for this month.</p>
            ) : (
              <ul className="space-y-2.5">
                {summary.categories.map((cat) => {
                  const widthPct =
                    maxCategoryCents > 0
                      ? Math.max(4, Math.round((cat.total_cents / maxCategoryCents) * 100))
                      : 0;
                  return (
                    <li key={cat.category}>
                      <button
                        type="button"
                        onClick={() => onCategorySelect(cat.category, month)}
                        title={`Ask about ${cat.category} in ${formatMonthLabel(month)}`}
                        className="group w-full rounded-lg p-1.5 text-left transition hover:bg-slate-50"
                      >
                        <div className="flex items-baseline justify-between gap-2 text-xs">
                          <span className="font-medium text-slate-800 group-hover:text-teal-800">
                            {cat.category}
                          </span>
                          <span className="tabular-nums text-slate-600">
                            {formatAgorot(cat.total_cents, summary.currency)}{" "}
                            <span className="text-slate-400">({cat.share_pct}%)</span>
                          </span>
                        </div>
                        <div
                          className="mt-1 h-2 w-full overflow-hidden rounded-full bg-slate-100"
                          aria-hidden="true"
                        >
                          <div
                            className="h-full rounded-full bg-teal-600 transition-all group-hover:bg-teal-700"
                            style={{ width: `${widthPct}%` }}
                          />
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          <p className="pt-1 text-center text-[11px] text-slate-500">
            Click any category to ask about it in chat.
          </p>
        </>
      )}
    </aside>
  );
}
