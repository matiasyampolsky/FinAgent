"use client";

import { useId, useState } from "react";

import type { ToolCallLog } from "@/lib/types";

interface ToolCallsPanelProps {
  toolCalls: ToolCallLog[];
  latencyMs?: number;
}

export function ToolCallsPanel({ toolCalls, latencyMs }: ToolCallsPanelProps) {
  const [expanded, setExpanded] = useState(false);
  const panelId = useId();

  if (toolCalls.length === 0 && latencyMs === undefined) {
    return null;
  }

  const label =
    toolCalls.length === 0
      ? "No tools used"
      : `${toolCalls.length} tool${toolCalls.length === 1 ? "" : "s"} used`;

  return (
    <div className="mt-2.5 border-t border-slate-200/80 pt-2">
      <button
        type="button"
        aria-expanded={expanded}
        aria-controls={panelId}
        onClick={() => setExpanded((prev) => !prev)}
        className="inline-flex items-center gap-2 rounded-md px-1.5 py-1 text-xs font-medium text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
      >
        <span aria-hidden="true" className="inline-block w-3 text-center">
          {expanded ? "▾" : "▸"}
        </span>
        <span>{label}</span>
        {latencyMs !== undefined && (
          <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-700">
            {latencyMs} ms
          </span>
        )}
      </button>

      {expanded && (
        <div id={panelId} className="mt-2 space-y-2">
          {toolCalls.length === 0 ? (
            <p className="text-xs text-slate-500">Answered directly without querying tools.</p>
          ) : (
            toolCalls.map((call, idx) => (
              <div
                key={`${call.name}-${idx}`}
                className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono font-semibold text-teal-800">{call.name}</span>
                  <span className="font-mono text-[11px] text-slate-600">
                    {call.duration_ms} ms
                  </span>
                </div>
                <pre className="mt-1.5 overflow-x-auto rounded bg-white p-2 font-mono text-[11px] text-slate-700 border border-slate-200">
                  {JSON.stringify(call.arguments, null, 2)}
                </pre>
                {call.error && (
                  <p className="mt-1.5 rounded bg-red-50 px-2 py-1 text-[11px] text-red-800">
                    Error: {call.error}
                  </p>
                )}
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
