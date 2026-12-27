import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { proxyToBackend } from "@/lib/backend";
import { SESSION_COOKIE_NAME, isSecureRequest, sessionCookieOptions } from "@/lib/session";

export const maxDuration = 60;

export async function POST(request: Request) {
  let revokeAll = false;
  try {
    const raw = (await request.json()) as { revoke_all?: unknown };
    revokeAll = raw.revoke_all === true;
  } catch {
    // Empty body is valid for a standard single-session logout.
  }

  const store = await cookies();
  const token = store.get(SESSION_COOKIE_NAME)?.value ?? null;
  if (token || revokeAll) {
    await proxyToBackend("/api/auth/logout", {
      method: "POST",
      body: JSON.stringify({ token, revoke_all: revokeAll }),
      requestHeaders: request.headers,
    });
  }

  const secure = isSecureRequest(request.headers, request.url);
  const response = NextResponse.json({ authenticated: false }, { status: 200 });
  response.cookies.set({ ...sessionCookieOptions(0, secure), value: "" });
  return response;
}
