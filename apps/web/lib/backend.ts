import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { getServerConfig } from "@/lib/env";
import { SESSION_COOKIE_NAME, verifySessionToken } from "@/lib/session";

export function errorJson(status: number, code: string, message: string) {
  return NextResponse.json({ error: { code, message } }, { status });
}

export async function isAuthenticated(): Promise<boolean> {
  const { sessionSecret } = getServerConfig();
  const store = await cookies();
  const token = store.get(SESSION_COOKIE_NAME)?.value;
  return verifySessionToken(token, sessionSecret);
}

export async function proxyToBackend(
  backendPath: string,
  init: { method: "GET" | "POST"; body?: string },
): Promise<NextResponse> {
  const { apiBaseUrl, apiKey } = getServerConfig();
  if (!apiKey) {
    return errorJson(503, "server_misconfigured", "Backend API key is not configured.");
  }

  try {
    const response = await fetch(`${apiBaseUrl}${backendPath}`, {
      method: init.method,
      headers: {
        "X-API-Key": apiKey,
        "Content-Type": "application/json",
      },
      body: init.body,
      cache: "no-store",
    });
    const text = await response.text();
    return new NextResponse(text, {
      status: response.status,
      headers: {
        "Content-Type": response.headers.get("content-type") ?? "application/json",
        "Cache-Control": "no-store",
      },
    });
  } catch {
    return errorJson(502, "backend_unavailable", "Unable to reach the FinAgent API right now.");
  }
}
