export interface ToolCallLog {
  name: string;
  arguments: Record<string, unknown>;
  duration_ms: number;
  error?: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  toolCalls?: ToolCallLog[];
  latencyMs?: number;
}

export interface ChatApiResponse {
  conversation_id: string;
  answer: string;
  data: {
    currency: string;
    tool_outputs: Array<{
      tool: string;
      arguments: Record<string, unknown>;
      result: Record<string, unknown>;
    }>;
  };
  tool_calls: ToolCallLog[];
  latency_ms: number;
}

export interface CategorySpend {
  category: string;
  total_cents: number;
  transaction_count: number;
  share_pct: number;
}

export interface MonthlySummary {
  month: string;
  start_date: string;
  end_date: string;
  currency: string;
  total_spending_cents: number;
  total_income_cents: number;
  transaction_count: number;
  categories: CategorySpend[];
}

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
  };
}
