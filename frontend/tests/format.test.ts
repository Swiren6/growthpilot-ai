import { describe, expect, it } from "vitest";
import { count, kpi, metricLabel, money, pct, timeAgo } from "@/lib/format";

describe("formatters", () => {
  it("formats money, counts and percentages", () => {
    expect(money(1234.5)).toBe("$1,234.50");
    expect(money(337340, true)).toBe("$337.3K");
    expect(count(27806650, true)).toBe("27.8M");
    expect(pct(1.18071)).toBe("1.18%");
  });
  it("shows n/a for missing values instead of 0 or NaN", () => {
    expect(money(null)).toBe("n/a");
    expect(pct(undefined)).toBe("n/a");
    expect(kpi("roas", null)).toBe("n/a");
    expect(count(Number.NaN)).toBe("n/a");
  });
  it("formats each KPI in its own unit", () => {
    expect(kpi("roas", 4.3232)).toBe("4.32x");
    expect(kpi("ctr", 2.5)).toBe("2.50%");
    expect(kpi("cpl", 9.67)).toBe("$9.67");
  });
  it("labels metrics and relative time", () => {
    expect(metricLabel("conversion_rate")).toBe("Conversion rate");
    expect(metricLabel("ctr_relative_change_pct")).toBe("Ctr relative change pct");
    expect(timeAgo(new Date(Date.now() - 120_000).toISOString())).toBe("2m ago");
    expect(timeAgo(null)).toBe("never");
  });
});

import { probability, pValue } from "@/lib/format";
describe("statistics formatting", () => {
  it("never shows long p-values or a certain 100%", () => {
    expect(pValue(8.129e-6)).toBe("< 0.001");
    expect(pValue(0.0412)).toBe("0.041");
    expect(probability(0.99999)).toBe("> 99.9%");
    expect(probability(0.924)).toBe("92.40%".replace("92.40", "92.4"));
  });
});
