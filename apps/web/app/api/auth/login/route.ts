import { NextResponse } from "next/server";

import { errorJson } from "@/lib/backend";
import { getServerConfig } from "@/lib/env";
import {
  checkLoginRateLimit,
  createSessionToken,
  extractClientIp,
  isSecureRequest,
  sessionCookieOptions,
  verifyPassword,
} from "@/lib/session";

export async function POST(request: Request) {
  const cfg = getServerConfig();
  if (!cfg.accessPassword || !cfg.sessionSecret) {
    return errorJson(503, "server_misconfigured", "Authentication is not configured.");
  }

  const ip = extractClientIp(request.headers);
  const retryAfter = checkLoginRateLimit(ip, cfg.rateLimitLoginPerMinute);
  if (retryAfter !== null) {
    const res = errorJson(
      429,
      "rate_limited",
      `Too many login attempts. Please try again in ${retryAfter}s.`,
    );
    res.headers.set("Retry-After", String(retryAfter));
    return res;
  }

  let password = "";
  try {
    const body = (await request.json()) as { password?: unknown };
    if (typeof body.password === "string") {
      password = body.password;
    }
  } catch {
    return errorJson(400, "bad_request", "Invalid JSON body.");
  }

  if (!verifyPassword(password, cfg.accessPassword)) {
    return errorJson(401, "unauthorized", "Incorrect password. Please try again.");
  }

  const token = createSessionToken(cfg.sessionSecret);
  const response = NextResponse.json({ authenticated: true }, { status: 200 });
  const secure = isSecureRequest(request.headers, request.url);
  response.cookies.set({ ...sessionCookieOptions(undefined, secure), value: token });
  return response;
}
