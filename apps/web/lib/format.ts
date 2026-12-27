export const MIN_MONTH = "2025-01";
export const MAX_MONTH = "2026-12";
export const DEFAULT_MONTH = "2026-12";

const MONTH_NAMES = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
] as const;

/**
 * Format integer agorot strictly with integer arithmetic (never floating point).
 * Example: 123456 -> "1,234.56 ILS", -505 -> "-5.05 ILS".
 */
export function formatAgorot(cents: number, currency = "ILS"): string {
  const safe = Math.trunc(cents);
  const negative = safe < 0;
  const abs = Math.abs(safe);
  const whole = Math.floor(abs / 100);
  const frac = String(abs % 100).padStart(2, "0");
  const wholeStr = whole.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const sign = negative ? "-" : "";
  return `${sign}${wholeStr}.${frac} ${currency}`;
}

export function formatMonthLabel(month: string): string {
  const match = /^(\d{4})-(\d{2})$/.exec(month);
  if (!match) return month;
  const year = match[1];
  const monthIdx = Number.parseInt(match[2] ?? "0", 10) - 1;
  const name = MONTH_NAMES[monthIdx];
  if (!name || !year) return month;
  return `${name} ${year}`;
}

export function shiftMonth(month: string, delta: number): string {
  const match = /^(\d{4})-(\d{2})$/.exec(month);
  if (!match) return DEFAULT_MONTH;
  const year = Number.parseInt(match[1] ?? "2026", 10);
  const m = Number.parseInt(match[2] ?? "12", 10);
  const total = year * 12 + (m - 1) + delta;
  const minTotal = 2025 * 12;
  const maxTotal = 2026 * 12 + 11;
  const clamped = Math.min(maxTotal, Math.max(minTotal, total));
  const outYear = Math.floor(clamped / 12);
  const outMonth = (clamped % 12) + 1;
  return `${String(outYear).padStart(4, "0")}-${String(outMonth).padStart(2, "0")}`;
}
