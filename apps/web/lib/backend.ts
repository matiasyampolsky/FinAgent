import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { getServerConfig } from "@/lib/env";
import { SESSION_COOKIE_NAME, extractClientIp } from "@/lib/session";

export function errorJson(status: number, code: string, message: string) {
  return NextResponse.json({ error: { code, message } }, { status });
}

export async function isAuthenticated(): Promise<boolean> {
  const { apiBaseUrl, apiKey } = getServerConfig();
  if (!apiKey) return false;

  const store = await cookies();
  const token = store.get(SESSION_COOKIE_NAME)?.value;
  if (!token) return false;

  try {
    const response = await fetch(`${apiBaseUrl}/api/auth/verify`, {
      method: "POST",
      headers: {
        "X-API-Key": apiKey,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ token }),
      cache: "no-store",
    });
    if (!response.ok) return false;
    const data = (await response.json()) as { authenticated?: unknown };
    return data.authenticated === true;
  } catch {
    return false;
  }
}

export async function getAuthConfig(): Promise<{ mfaEnabled: boolean }> {
  const { apiBaseUrl, apiKey } = getServerConfig();
  if (!apiKey) return { mfaEnabled: false };

  try {
    const response = await fetch(`${apiBaseUrl}/api/auth/config`, {
      method: "GET",
      headers: { "X-API-Key": apiKey },
      cache: "no-store",
    });
    if (!response.ok) return { mfaEnabled: false };
    const data = (await response.json()) as { mfa_enabled?: unknown };
    return { mfaEnabled: data.mfa_enabled === true };
  } catch {
    return { mfaEnabled: false };
  }
}

export async function proxyToBackend(
  backendPath: string,
  init: { method: "GET" | "POST"; body?: string; requestHeaders?: Headers },
): Promise<NextResponse> {
  const { apiBaseUrl, apiKey } = getServerConfig();
  if (!apiKey) {
    return errorJson(503, "server_misconfigured", "Backend API key is not configured.");
  }

  const headers: Record<string, string> = {
    "X-API-Key": apiKey,
    "Content-Type": "application/json",
  };
  if (init.requestHeaders) {
    headers["X-Forwarded-For"] = extractClientIp(init.requestHeaders);
  }

  try {
    const response = await fetch(`${apiBaseUrl}${backendPath}`, {
      method: init.method,
      headers,
      body: init.body,
      cache: "no-store",
    });
    const text = await response.text();
    const res = new NextResponse(text, {
      status: response.status,
      headers: {
        "Content-Type": response.headers.get("content-type") ?? "application/json",
        "Cache-Control": "no-store",
      },
    });
    const retryAfter = response.headers.get("retry-after");
    if (retryAfter) {
      res.headers.set("Retry-After", retryAfter);
    }
    return res;
  } catch {
    return errorJson(502, "backend_unavailable", "Unable to reach the FinAgent API right now.");
  }
}
