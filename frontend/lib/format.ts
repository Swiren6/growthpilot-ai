import type { KpiKey } from "@/types";

const nf = (d: number) => new Intl.NumberFormat("en-US", { maximumFractionDigits: d, minimumFractionDigits: d });

export function money(v: number | null | undefined, compact = false): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "n/a";
  if (compact && Math.abs(v) >= 1_000) {
    return "$" + new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(v);
  }
  return "$" + nf(2).format(v);
}

export function count(v: number | null | undefined, compact = false): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "n/a";
  if (compact && Math.abs(v) >= 10_000) {
    return new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(v);
  }
  return nf(0).format(v);
}

export function pct(v: number | null | undefined, digits = 2): string {
  return v === null || v === undefined || Number.isNaN(v) ? "n/a" : `${nf(digits).format(v)}%`;
}

export function kpi(key: KpiKey | string, v: number | null | undefined): string {
  switch (key) {
    case "ctr":
    case "conversion_rate":
    case "click_to_lead_rate":
    case "lead_to_conversion_rate":
      return pct(v);
    case "cpc":
    case "cpl":
    case "spend":
    case "revenue":
      return money(v);
    case "roas":
      return v === null || v === undefined ? "n/a" : `${nf(2).format(v)}x`;
    default:
      return v === null || v === undefined ? "n/a" : nf(Number.isInteger(v) ? 0 : 2).format(v);
  }
}

export const KPI_LABEL: Record<string, string> = {
  ctr: "CTR", cpc: "CPC", cpl: "CPL", conversion_rate: "Conversion rate", roas: "ROAS",
  click_to_lead_rate: "Click → lead rate", lead_to_conversion_rate: "Lead → conversion rate",
  spend: "Spend", revenue: "Revenue", impressions: "Impressions", clicks: "Clicks", leads: "Leads",
  conversions: "Conversions",
};

export const CHANNEL_LABEL: Record<string, string> = {
  google_search: "Search", meta: "Meta", linkedin: "LinkedIn", tiktok: "TikTok", email: "Email",
  display: "Display", youtube: "YouTube", other: "Other",
};

export function metricLabel(m: string): string {
  return KPI_LABEL[m] ?? m.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

export function timeAgo(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "never";
  const s = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
}

export function shortDate(iso: string): string {
  return new Date(iso + (iso.length === 10 ? "T00:00:00" : "")).toLocaleDateString("en-US", {
    month: "short", day: "numeric",
  });
}

/** p-values: three decimals, or "< 0.001" for very small values. */
export function pValue(p: number | null | undefined): string {
  if (p === null || p === undefined || Number.isNaN(p)) return "n/a";
  return p < 0.001 ? "< 0.001" : p.toFixed(3);
}

/** Probabilities as %, clamped for display so 0.99999 never reads as a certain "100%". */
export function probability(p: number): string {
  if (p > 0.999) return "> 99.9%";
  if (p < 0.001) return "< 0.1%";
  return pct(p * 100, 1);
}
