"use client";

import { useState, type FormEvent } from "react";

import { DemoBanner } from "@/components/DemoBanner";
import type { ApiErrorEnvelope } from "@/lib/types";

interface LoginScreenProps {
  onSuccess?: () => void;
  mfaEnabled?: boolean;
}

export function LoginScreen({ onSuccess, mfaEnabled = false }: LoginScreenProps) {
  const [password, setPassword] = useState("");
  const [totpCode, setTotpCode] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!password.trim()) {
      setError("Please enter your password.");
      return;
    }
    if (mfaEnabled && !totpCode.trim()) {
      setError("Please enter your 6-digit authenticator code.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const response = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          password,
          ...(mfaEnabled ? { totp_code: totpCode.trim() } : {}),
        }),
      });
      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as ApiErrorEnvelope | null;
        setError(body?.error?.message ?? "Sign in failed. Please try again.");
        return;
      }
      if (onSuccess) {
        onSuccess();
      } else {
        window.location.reload();
      }
    } catch {
      setError("Network error. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="flex min-h-screen flex-col items-center justify-center bg-slate-50 px-4 py-12">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
        <div className="mb-6 flex flex-col items-center gap-3 text-center">
          <div
            className="flex h-12 w-12 items-center justify-center rounded-xl bg-teal-700 text-lg font-bold text-white shadow-sm"
            aria-hidden="true"
          >
            FA
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">FinAgent</h1>
          <p className="text-sm text-slate-600">
            Private personal-finance Q&amp;A powered by verified database tools.
          </p>
          <DemoBanner />
        </div>

        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          <div>
            <label
              htmlFor="owner-password"
              className="mb-1.5 block text-sm font-medium text-slate-700"
            >
              Owner password
            </label>
            <input
              id="owner-password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={submitting}
              placeholder="Enter password"
              className="w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-600 disabled:bg-slate-100"
            />
          </div>

          {mfaEnabled && (
            <div>
              <label
                htmlFor="totp-code"
                className="mb-1.5 block text-sm font-medium text-slate-700"
              >
                Authenticator code (2FA)
              </label>
              <input
                id="totp-code"
                name="totp_code"
                type="text"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                required
                value={totpCode}
                onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, ""))}
                disabled={submitting}
                placeholder="123456"
                className="w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 font-mono text-sm tracking-widest text-slate-900 placeholder:text-slate-400 focus:border-teal-600 disabled:bg-slate-100"
              />
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-800"
            >
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-teal-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {submitting ? "Signing in..." : "Sign in"}
          </button>
        </form>

        <p className="mt-6 text-center text-xs text-slate-500">
          Sessions are stored server-side in PostgreSQL with revocable HttpOnly cookies. No secrets
          are exposed to the browser.
        </p>
      </div>
    </main>
  );
}
