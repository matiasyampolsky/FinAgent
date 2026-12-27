import { describe, expect, it } from "vitest";

import {
  SESSION_TTL_SECONDS,
  checkLoginRateLimit,
  createSessionToken,
  resetLoginRateLimitsForTests,
  verifyPassword,
  verifySessionToken,
} from "@/lib/session";

const SECRET = "unit-test-secret-value-at-least-32-chars";

describe("session tokens", () => {
  it("accepts a freshly signed token", () => {
    const now = 1_700_000_000_000;
    const token = createSessionToken(SECRET, now);
    expect(verifySessionToken(token, SECRET, now + 1000)).toBe(true);
  });

  it("rejects tampered tokens, wrong secrets, and expired tokens", () => {
    const now = 1_700_000_000_000;
    const token = createSessionToken(SECRET, now);
    expect(verifySessionToken(`${token}x`, SECRET, now)).toBe(false);
    expect(verifySessionToken(token, "wrong-secret", now)).toBe(false);
    expect(verifySessionToken("not-a-token", SECRET, now)).toBe(false);
    expect(verifySessionToken(undefined, SECRET, now)).toBe(false);
    expect(
      verifySessionToken(token, SECRET, now + (SESSION_TTL_SECONDS + 1) * 1000),
    ).toBe(false);
  });
});

describe("verifyPassword", () => {
  it("matches exact password and rejects empty or wrong inputs", () => {
    expect(verifyPassword("correct-horse", "correct-horse")).toBe(true);
    expect(verifyPassword("wrong", "correct-horse")).toBe(false);
    expect(verifyPassword("", "correct-horse")).toBe(false);
    expect(verifyPassword("correct-horse", "")).toBe(false);
  });
});

describe("checkLoginRateLimit", () => {
  it("blocks after exceeding limit within 60s and resets afterwards", () => {
    resetLoginRateLimitsForTests();
    const start = 10_000;
    expect(checkLoginRateLimit("1.2.3.4", 2, start)).toBeNull();
    expect(checkLoginRateLimit("1.2.3.4", 2, start + 1000)).toBeNull();
    expect(checkLoginRateLimit("1.2.3.4", 2, start + 2000)).toBeGreaterThan(0);
    expect(checkLoginRateLimit("1.2.3.4", 2, start + 61_000)).toBeNull();
  });
});
