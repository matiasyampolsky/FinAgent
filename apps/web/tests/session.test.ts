import { describe, expect, it } from "vitest";

import {
  SESSION_COOKIE_NAME,
  SESSION_TTL_SECONDS,
  extractClientIp,
  isSecureRequest,
  sessionCookieOptions,
} from "@/lib/session";

describe("session cookie helpers", () => {
  it("uses 8-hour HttpOnly SameSite=Lax defaults", () => {
    expect(SESSION_TTL_SECONDS).toBe(60 * 60 * 8);
    const opts = sessionCookieOptions(SESSION_TTL_SECONDS, true);
    expect(opts.name).toBe(SESSION_COOKIE_NAME);
    expect(opts.httpOnly).toBe(true);
    expect(opts.sameSite).toBe("lax");
    expect(opts.secure).toBe(true);
    expect(opts.maxAge).toBe(28_800);
  });

  it("extracts the first client IP from X-Forwarded-For", () => {
    const h = new Headers({ "x-forwarded-for": "203.0.113.5, 10.0.0.1" });
    expect(extractClientIp(h)).toBe("203.0.113.5");
    expect(extractClientIp(new Headers({ "x-real-ip": "198.51.100.2" }))).toBe("198.51.100.2");
    expect(extractClientIp(new Headers())).toBe("local");
  });

  it("detects secure requests from x-forwarded-proto or URL scheme", () => {
    expect(isSecureRequest(new Headers({ "x-forwarded-proto": "https" }))).toBe(true);
    expect(isSecureRequest(new Headers({ "x-forwarded-proto": "http" }))).toBe(false);
    expect(isSecureRequest(new Headers(), "https://fin-agent-kohl.vercel.app/")).toBe(true);
    expect(isSecureRequest(new Headers(), "http://127.0.0.1:3000/")).toBe(false);
  });
});
