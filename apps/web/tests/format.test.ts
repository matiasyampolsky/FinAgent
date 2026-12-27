import { describe, expect, it } from "vitest";

import { formatAgorot, formatMonthLabel, shiftMonth } from "@/lib/format";

describe("formatAgorot", () => {
  it("formats zero, small values, exact shekels, large sums, and negatives using integer math", () => {
    expect(formatAgorot(0)).toBe("0.00 ILS");
    expect(formatAgorot(5)).toBe("0.05 ILS");
    expect(formatAgorot(99)).toBe("0.99 ILS");
    expect(formatAgorot(100)).toBe("1.00 ILS");
    expect(formatAgorot(123456)).toBe("1,234.56 ILS");
    expect(formatAgorot(1960000)).toBe("19,600.00 ILS");
    expect(formatAgorot(-505)).toBe("-5.05 ILS");
    expect(formatAgorot(-1234567)).toBe("-12,345.67 ILS");
  });
});

describe("formatMonthLabel", () => {
  it("renders human-readable English month names", () => {
    expect(formatMonthLabel("2026-12")).toBe("December 2026");
    expect(formatMonthLabel("2025-01")).toBe("January 2025");
    expect(formatMonthLabel("invalid")).toBe("invalid");
  });
});

describe("shiftMonth", () => {
  it("handles year rollovers and clamps to 2025-01..2026-12", () => {
    expect(shiftMonth("2026-12", -1)).toBe("2026-11");
    expect(shiftMonth("2026-01", -1)).toBe("2025-12");
    expect(shiftMonth("2025-12", 1)).toBe("2026-01");
    expect(shiftMonth("2025-01", -1)).toBe("2025-01");
    expect(shiftMonth("2026-12", 1)).toBe("2026-12");
  });
});
