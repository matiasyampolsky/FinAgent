import { NextResponse } from "next/server";

import { errorJson, proxyToBackend } from "@/lib/backend";
import { isSecureRequest, sessionCookieOptions } from "@/lib/session";

export const maxDuration = 60;

export async function POST(request: Request) {
  let password = "";
  let totpCode: string | undefined;
  try {
    const body = (await request.json()) as { password?: unknown; totp_code?: unknown };
    if (typeof body.password === "string") {
      password = body.password;
    }
    if (typeof body.totp_code === "string" && body.totp_code.trim()) {
      totpCode = body.totp_code.trim();
    }
  } catch {
    return errorJson(400, "bad_request", "Invalid JSON body.");
  }

  if (!password) {
    return errorJson(401, "unauthorized", "Please enter your password.");
  }

  const backendRes = await proxyToBackend("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ password, totp_code: totpCode }),
    requestHeaders: request.headers,
  });

  if (!backendRes.ok) {
    return backendRes;
  }

  const data = (await backendRes.json()) as { token?: string; max_age_seconds?: number };
  if (!data.token) {
    return errorJson(502, "backend_error", "Authentication service returned an invalid response.");
  }

  const secure = isSecureRequest(request.headers, request.url);
  const response = NextResponse.json({ authenticated: true }, { status: 200 });
  response.cookies.set({
    ...sessionCookieOptions(data.max_age_seconds, secure),
    value: data.token,
  });
  return response;
}
