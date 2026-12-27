import crypto from "node:crypto";

export const SESSION_COOKIE_NAME = "finagent_session";
export const SESSION_TTL_SECONDS = 60 * 60 * 24;

interface SessionPayload {
  sub: "owner";
  exp: number;
}

function sign(encodedPayload: string, secret: string): string {
  return crypto.createHmac("sha256", secret).update(encodedPayload).digest("base64url");
}

export function createSessionToken(secret: string, nowMs = Date.now()): string {
  if (!secret) {
    throw new Error("SESSION_SECRET is not configured.");
  }
  const payload: SessionPayload = {
    sub: "owner",
    exp: Math.floor(nowMs / 1000) + SESSION_TTL_SECONDS,
  };
  const encoded = Buffer.from(JSON.stringify(payload), "utf8").toString("base64url");
  const signature = sign(encoded, secret);
  return `${encoded}.${signature}`;
}

export function verifySessionToken(
  token: string | undefined,
  secret: string,
  nowMs = Date.now(),
): boolean {
  if (!token || !secret) return false;
  const dot = token.indexOf(".");
  if (dot <= 0 || dot !== token.lastIndexOf(".")) return false;
  const encoded = token.slice(0, dot);
  const sig = token.slice(dot + 1);
  if (!sig) return false;
  const expected = sign(encoded, secret);
  const sigBuf = Buffer.from(sig, "utf8");
  const expBuf = Buffer.from(expected, "utf8");
  if (sigBuf.length !== expBuf.length) return false;
  if (!crypto.timingSafeEqual(sigBuf, expBuf)) return false;

  try {
    const parsed = JSON.parse(Buffer.from(encoded, "base64url").toString("utf8")) as unknown;
    if (typeof parsed !== "object" || parsed === null) return false;
    const record = parsed as Record<string, unknown>;
    if (record.sub !== "owner") return false;
    if (typeof record.exp !== "number" || !Number.isFinite(record.exp)) return false;
    return record.exp > Math.floor(nowMs / 1000);
  } catch {
    return false;
  }
}

export function verifyPassword(provided: string, expected: string): boolean {
  if (!provided || !expected) return false;
  const a = crypto.createHash("sha256").update(provided, "utf8").digest();
  const b = crypto.createHash("sha256").update(expected, "utf8").digest();
  return crypto.timingSafeEqual(a, b);
}

const loginHits = new Map<string, number[]>();

export function checkLoginRateLimit(ip: string, limit: number, nowMs = Date.now()): number | null {
  const windowMs = 60_000;
  const cutoff = nowMs - windowMs;
  const current = (loginHits.get(ip) ?? []).filter((ts) => ts > cutoff);
  if (current.length >= limit) {
    const oldest = current[0] ?? nowMs;
    loginHits.set(ip, current);
    return Math.max(1, Math.ceil((windowMs - (nowMs - oldest)) / 1000));
  }
  current.push(nowMs);
  loginHits.set(ip, current);
  return null;
}

export function resetLoginRateLimitsForTests(): void {
  loginHits.clear();
}

export function extractClientIp(headers: Headers): string {
  const fwd = headers.get("x-forwarded-for");
  if (fwd) {
    const first = fwd.split(",")[0]?.trim();
    if (first) return first;
  }
  return headers.get("x-real-ip")?.trim() || "local";
}

export function isSecureRequest(headers: Headers, requestUrl?: string): boolean {
  const override = process.env.COOKIE_SECURE;
  if (override === "true") return true;
  if (override === "false") return false;
  const proto = headers.get("x-forwarded-proto")?.split(",")[0]?.trim();
  if (proto) return proto === "https";
  if (requestUrl) return requestUrl.startsWith("https://");
  return process.env.NODE_ENV === "production";
}

export function sessionCookieOptions(maxAgeSeconds = SESSION_TTL_SECONDS, secure?: boolean) {
  return {
    name: SESSION_COOKIE_NAME,
    httpOnly: true,
    sameSite: "lax" as const,
    path: "/",
    secure: secure ?? process.env.NODE_ENV === "production",
    maxAge: maxAgeSeconds,
  };
}
