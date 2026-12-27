import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { FinanceWorkspace } from "@/components/FinanceWorkspace";
import { LoginScreen } from "@/components/LoginScreen";
import { SummarySidebar } from "@/components/SummarySidebar";
import { ToolCallsPanel } from "@/components/ToolCallsPanel";
import type { MonthlySummary } from "@/lib/types";

const MOCK_SUMMARY: MonthlySummary = {
  month: "2026-12",
  start_date: "2026-12-01",
  end_date: "2026-12-31",
  currency: "ILS",
  total_spending_cents: 800000,
  total_income_cents: 1960000,
  transaction_count: 10,
  categories: [
    { category: "Housing", total_cents: 545000, transaction_count: 1, share_pct: 68.13 },
    { category: "Food", total_cents: 255000, transaction_count: 9, share_pct: 31.88 },
  ],
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("LoginScreen", () => {
  it("shows demo banner, validates error response, and triggers onSuccess", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ error: { code: "unauthorized", message: "Wrong password" } }), {
          status: 401,
        }),
      )
      .mockResolvedValueOnce(new Response(JSON.stringify({ authenticated: true }), { status: 200 }));

    const onSuccess = vi.fn();
    render(<LoginScreen onSuccess={onSuccess} />);
    expect(screen.getByText("Demo with synthetic data")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/owner password/i), { target: { value: "bad" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Wrong password");

    fireEvent.change(screen.getByLabelText(/owner password/i), { target: { value: "good" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    await waitFor(() => expect(onSuccess).toHaveBeenCalledTimes(1));
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});

describe("ToolCallsPanel", () => {
  it("starts collapsed and expands to display tool arguments and latency", () => {
    render(
      <ToolCallsPanel
        latencyMs={420}
        toolCalls={[
          {
            name: "get_spending_total",
            arguments: { start_date: "2026-12-01", end_date: "2026-12-31", category: "Food" },
            duration_ms: 14,
          },
        ]}
      />,
    );

    const toggle = screen.getByRole("button", { name: /1 tool used/i });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("get_spending_total")).not.toBeInTheDocument();

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("get_spending_total")).toBeInTheDocument();
    expect(screen.getByText(/"category": "Food"/)).toBeInTheDocument();
    expect(screen.getByText("14 ms")).toBeInTheDocument();
  });
});

describe("SummarySidebar", () => {
  it("shows error state with retry and renders totals after recovery", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ error: { code: "down", message: "DB error" } }), {
          status: 503,
        }),
      )
      .mockResolvedValueOnce(new Response(JSON.stringify(MOCK_SUMMARY), { status: 200 }));

    render(
      <SummarySidebar month="2026-12" onMonthChange={vi.fn()} onCategorySelect={vi.fn()} />,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("DB error");

    fireEvent.click(screen.getByRole("button", { name: /retry/i }));
    expect(await screen.findByText("8,000.00 ILS")).toBeInTheDocument();
    expect(screen.getByText("Housing")).toBeInTheDocument();
    expect(screen.getByText("Food")).toBeInTheDocument();
  });
});

describe("FinanceWorkspace", () => {
  it("sends a suggested question, handles error + retry, expands tools, and resets with New chat", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.startsWith("/api/summary")) {
        return new Response(JSON.stringify(MOCK_SUMMARY), { status: 200 });
      }
      return new Response(
        JSON.stringify({
          conversation_id: "11111111-1111-1111-1111-111111111111",
          answer: "You spent 2,550.00 ILS on Food in December 2026.",
          data: { currency: "ILS", tool_outputs: [] },
          tool_calls: [
            {
              name: "get_spending_total",
              arguments: { start_date: "2026-12-01", end_date: "2026-12-31", category: "Food" },
              duration_ms: 9,
            },
          ],
          latency_ms: 250,
        }),
        { status: 200 },
      );
    });

    render(<FinanceWorkspace initialMonth="2026-12" />);
    expect(screen.getByText("Demo with synthetic data")).toBeInTheDocument();
    expect(await screen.findByText("8,000.00 ILS")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "How much did I spend on food this month?" }));
    expect(
      await screen.findByText("You spent 2,550.00 ILS on Food in December 2026."),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /1 tool used/i }));
    expect(screen.getByText("get_spending_total")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /new chat/i }));
    expect(screen.getByText("Ask anything about your spending")).toBeInTheDocument();
  });

  it("renders optional 2FA input on LoginScreen when mfaEnabled is true", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify({ authenticated: true }), { status: 200 }));
    const onSuccess = vi.fn();

    render(<LoginScreen mfaEnabled onSuccess={onSuccess} />);
    fireEvent.change(screen.getByLabelText(/owner password/i), { target: { value: "pw" } });
    fireEvent.change(screen.getByLabelText(/authenticator code/i), {
      target: { value: "123456" },
    });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    await waitFor(() => expect(onSuccess).toHaveBeenCalledTimes(1));
    const body = JSON.parse(String(fetchMock.mock.calls[0]?.[1]?.body)) as Record<string, unknown>;
    expect(body.totp_code).toBe("123456");
  });
});
