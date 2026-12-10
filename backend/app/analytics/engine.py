"""Analytics engine: aggregation, benchmarking and signal detection.

Everything here is deterministic (pandas / numpy / scipy). The output of
``analyze_portfolio`` is the "fact sheet" given to the Analyst Agent; the
evaluation framework later checks that every number the agent cites matches it.
"""

from __future__ import annotations

import uuid
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.kpis import compute_kpis, safe_divide
from app.models import Campaign, CampaignMetric

SUM_COLS = ["impressions", "clicks", "spend", "leads", "conversions", "revenue"]

# Thresholds (documented in docs/agent-design.md)
UNDERPERFORM_ROAS_RATIO = 0.5  # ROAS below half the portfolio median
UNDERPERFORM_CPL_RATIO = 2.0  # CPL above twice the portfolio median
BOTTLENECK_RATIO = 0.4  # funnel stage rate below 40% of the median stage rate
ANOMALY_Z = 4.5  # robust (median/MAD) z-score threshold
MIN_DAILY_CONVERSIONS_FOR_CVR_ANOMALY = 10
TREND_P = 0.01
TREND_MIN_CHANGE = 0.25  # >= 25% relative change across the period
MIN_DAILY_CLICKS_FOR_ANOMALY = 30


def _r(x: Any, nd: int = 2) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if np.isnan(v) or np.isinf(v):
        return None
    return round(v, nd)


def load_frame(db: Session, campaign_ids: list[uuid.UUID] | None = None) -> pd.DataFrame:
    stmt = select(
        Campaign.id.label("campaign_id"),
        Campaign.external_id,
        Campaign.name,
        Campaign.channel,
        Campaign.is_synthetic,
        CampaignMetric.date,
        CampaignMetric.impressions,
        CampaignMetric.clicks,
        CampaignMetric.spend,
        CampaignMetric.leads,
        CampaignMetric.conversions,
        CampaignMetric.revenue,
    ).join(CampaignMetric, CampaignMetric.campaign_id == Campaign.id)
    if campaign_ids:
        stmt = stmt.where(Campaign.id.in_(campaign_ids))
    rows = db.execute(stmt).mappings().all()
    df = pd.DataFrame(rows)
    if df.empty:
        cols = ["campaign_id", "external_id", "name", "channel", "is_synthetic", "date", *SUM_COLS]
        return pd.DataFrame(columns=cols)
    for c in ("spend", "revenue"):
        df[c] = df[c].astype(float)
    for c in ("impressions", "clicks", "leads", "conversions"):
        df[c] = df[c].astype(int)
    df["date"] = pd.to_datetime(df["date"])
    return df


def _totals(df: pd.DataFrame) -> dict[str, float]:
    t = {c: float(df[c].sum()) if not df.empty else 0.0 for c in SUM_COLS}
    for c in ("impressions", "clicks", "leads", "conversions"):
        t[c] = int(t[c])
    t["spend"] = round(t["spend"], 2)
    t["revenue"] = round(t["revenue"], 2)
    return t


def overview(df: pd.DataFrame) -> dict[str, Any]:
    totals = _totals(df)
    return {
        "totals": totals,
        "kpis": compute_kpis(totals),
        "campaign_count": int(df["campaign_id"].nunique()) if not df.empty else 0,
        "date_range": (
            {"start": df["date"].min().date().isoformat(), "end": df["date"].max().date().isoformat()}
            if not df.empty else None
        ),
        "includes_synthetic_data": bool(df["is_synthetic"].any()) if not df.empty else False,
    }


def campaign_summaries(df: pd.DataFrame) -> list[dict[str, Any]]:
    if df.empty:
        return []
    out = []
    for (cid, ext, name, channel), g in df.groupby(["campaign_id", "external_id", "name", "channel"], sort=False):
        t = _totals(g)
        out.append({
            "campaign_id": str(cid),
            "external_id": ext,
            "name": name,
            "channel": channel,
            "days": int(g["date"].nunique()),
            "totals": t,
            "kpis": compute_kpis(t),
            "funnel": {
                "click_to_lead_rate": safe_divide(t["leads"], t["clicks"], 100),
                "lead_to_conversion_rate": safe_divide(t["conversions"], t["leads"], 100),
            },
        })
    return sorted(out, key=lambda c: c["external_id"])


def channel_comparison(df: pd.DataFrame) -> list[dict[str, Any]]:
    if df.empty:
        return []
    out = []
    for channel, g in df.groupby("channel"):
        t = _totals(g)
        out.append({"channel": channel, "campaigns": int(g["campaign_id"].nunique()), "totals": t,
                    "kpis": compute_kpis(t)})
    return sorted(out, key=lambda c: -c["totals"]["spend"])


def daily_trend(df: pd.DataFrame) -> list[dict[str, Any]]:
    if df.empty:
        return []
    daily = df.groupby("date")[SUM_COLS].sum().reset_index().sort_values("date")
    out = []
    for _, r in daily.iterrows():
        t = {c: r[c] for c in SUM_COLS}
        k = compute_kpis(t)
        out.append({"date": r["date"].date().isoformat(), "spend": _r(r["spend"]), "revenue": _r(r["revenue"]),
                    "clicks": int(r["clicks"]), "conversions": int(r["conversions"]), "leads": int(r["leads"]),
                    "ctr": k["ctr"], "conversion_rate": k["conversion_rate"], "roas": k["roas"]})
    return out


def _median(values: list[float | None]) -> float | None:
    vals = [v for v in values if v is not None]
    return round(float(np.median(vals)), 4) if vals else None


def benchmarks(summaries: list[dict[str, Any]]) -> dict[str, float | None]:
    b = {k: _median([c["kpis"][k] for c in summaries]) for k in ("ctr", "cpc", "cpl", "conversion_rate", "roas")}
    b["click_to_lead_rate"] = _median([c["funnel"]["click_to_lead_rate"] for c in summaries])
    b["lead_to_conversion_rate"] = _median([c["funnel"]["lead_to_conversion_rate"] for c in summaries])
    return b


def detect_underperformers(summaries: list[dict], bench: dict) -> list[dict]:
    out = []
    for c in summaries:
        reasons = []
        roas_v, cpl_v = c["kpis"]["roas"], c["kpis"]["cpl"]
        if roas_v is not None and roas_v < 1.0:
            reasons.append({"metric": "roas", "value": roas_v, "benchmark": 1.0,
                            "explanation": "Revenue does not cover ad spend (ROAS < 1)."})
        elif roas_v is not None and bench["roas"] and roas_v < UNDERPERFORM_ROAS_RATIO * bench["roas"]:
            reasons.append({"metric": "roas", "value": roas_v, "benchmark": bench["roas"],
                            "explanation": "ROAS is below half of the portfolio median."})
        if cpl_v is not None and bench["cpl"] and cpl_v > UNDERPERFORM_CPL_RATIO * bench["cpl"]:
            reasons.append({"metric": "cpl", "value": cpl_v, "benchmark": bench["cpl"],
                            "explanation": "Cost per lead is more than twice the portfolio median."})
        if reasons:
            severity = "high" if any(r["metric"] == "roas" and r["value"] < 1 for r in reasons) else "medium"
            out.append({"campaign_id": c["campaign_id"], "external_id": c["external_id"], "name": c["name"],
                        "channel": c["channel"], "severity": severity, "reasons": reasons,
                        "spend": c["totals"]["spend"]})
    return sorted(out, key=lambda u: (u["severity"] != "high", -u["spend"]))


STAGES = [
    ("ctr", "Impression → click (CTR)"),
    ("click_to_lead_rate", "Click → lead (landing page)"),
    ("lead_to_conversion_rate", "Lead → conversion (sales follow-up)"),
]


def detect_bottlenecks(summaries: list[dict], bench: dict) -> list[dict]:
    out = []
    for c in summaries:
        values = {"ctr": c["kpis"]["ctr"], **c["funnel"]}
        worst = None
        for key, label in STAGES:
            v, b = values.get(key), bench.get(key)
            if v is None or not b:
                continue
            ratio = v / b
            if ratio < BOTTLENECK_RATIO and (worst is None or ratio < worst["ratio_to_benchmark"]):
                worst = {"stage": key, "stage_label": label, "value": round(v, 2), "benchmark": round(b, 2),
                         "ratio_to_benchmark": round(ratio, 2)}
        if worst:
            out.append({"campaign_id": c["campaign_id"], "external_id": c["external_id"], "name": c["name"],
                        "channel": c["channel"], **worst})
    return sorted(out, key=lambda b: b["ratio_to_benchmark"])


def detect_anomalies(df: pd.DataFrame, max_items: int = 15) -> list[dict]:
    if df.empty:
        return []
    out = []
    for (cid, ext, name), g in df.groupby(["campaign_id", "external_id", "name"]):
        g = g.sort_values("date")
        g = g[g["clicks"] >= MIN_DAILY_CLICKS_FOR_ANOMALY]
        if len(g) < 10:
            continue
        series = {
            "cpc": g["spend"] / g["clicks"],
            "ctr": g["clicks"] / g["impressions"].replace(0, np.nan) * 100,
            "conversion_rate": g["conversions"] / g["clicks"] * 100,
        }
        low_conv = float(g["conversions"].median()) < MIN_DAILY_CONVERSIONS_FOR_CVR_ANOMALY
        for metric, s in series.items():
            if metric == "conversion_rate" and low_conv:
                continue  # too few conversions per day for a stable daily rate
            s = s.astype(float)
            med = float(np.nanmedian(s))
            mad = float(np.nanmedian(np.abs(s - med)))
            if mad == 0 or np.isnan(mad):
                continue
            z = (s - med) / (1.4826 * mad)
            for idx in z.index[np.abs(z) > ANOMALY_Z]:
                out.append({"campaign_id": str(cid), "external_id": ext, "name": name,
                            "date": g.loc[idx, "date"].date().isoformat(), "metric": metric,
                            "value": _r(s[idx], 3), "expected": _r(med, 3), "robust_z": _r(z[idx], 1),
                            "direction": "spike" if z[idx] > 0 else "drop",
                            "spend": _r(g.loc[idx, "spend"]), "conversions": int(g.loc[idx, "conversions"])})
    out.sort(key=lambda a: -abs(a["robust_z"] or 0))
    return out[:max_items]


def detect_trends(df: pd.DataFrame) -> list[dict]:
    if df.empty:
        return []
    out = []
    for (cid, ext, name), g in df.groupby(["campaign_id", "external_id", "name"]):
        g = g.sort_values("date")
        if len(g) < 14:
            continue
        x = np.arange(len(g))
        for metric, s in {"ctr": g["clicks"] / g["impressions"].replace(0, np.nan) * 100,
                          "conversion_rate": g["conversions"] / g["clicks"].replace(0, np.nan) * 100}.items():
            s = s.astype(float).to_numpy()
            mask = ~np.isnan(s)
            if mask.sum() < 14 or np.nanmean(s) == 0:
                continue
            res = stats.linregress(x[mask], s[mask])
            rel_change = res.slope * (len(g) - 1) / np.nanmean(s)
            if res.pvalue < TREND_P and abs(rel_change) >= TREND_MIN_CHANGE:
                out.append({"campaign_id": str(cid), "external_id": ext, "name": name, "metric": metric,
                            "direction": "declining" if res.slope < 0 else "improving",
                            "relative_change_pct": _r(rel_change * 100, 1),
                            "first_7d_avg": _r(np.nanmean(s[:7]), 3), "last_7d_avg": _r(np.nanmean(s[-7:]), 3),
                            "p_value": float(f"{res.pvalue:.2e}")})
    return out


def top_performers(summaries: list[dict], n: int = 3) -> list[dict]:
    ranked = [c for c in summaries if c["kpis"]["roas"] is not None]
    ranked.sort(key=lambda c: -c["kpis"]["roas"])
    return [{"campaign_id": c["campaign_id"], "external_id": c["external_id"], "name": c["name"],
             "channel": c["channel"], "roas": c["kpis"]["roas"], "spend": c["totals"]["spend"]} for c in ranked[:n]]


def analyze_portfolio(df: pd.DataFrame) -> dict[str, Any]:
    """Build the full deterministic fact sheet used by the Analyst Agent."""
    summaries = campaign_summaries(df)
    bench = benchmarks(summaries)
    return {
        "portfolio": overview(df),
        "benchmarks": bench,
        "campaigns": summaries,
        "underperformers": detect_underperformers(summaries, bench),
        "bottlenecks": detect_bottlenecks(summaries, bench),
        "anomalies": detect_anomalies(df),
        "trends": detect_trends(df),
        "top_performers": top_performers(summaries),
    }
