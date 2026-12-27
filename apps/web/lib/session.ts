export const SESSION_COOKIE_NAME = "finagent_session";
export const SESSION_TTL_SECONDS = 60 * 60 * 8;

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
