"""Generate the fictional campaign dataset in ``backend/data/``.

SYNTHETIC DATA — every campaign, number and outcome here is invented for
demonstration purposes and does not describe any real business.

The generator is seeded and deterministic. Funnel values are internally
consistent by construction: conversions <= leads <= clicks <= impressions,
spend is derived from clicks x CPC, and revenue from conversions x order value.

Several campaigns carry deliberately planted patterns (fatigue, a landing-page
bottleneck, a spend anomaly, ...) so the Analyst Agent has real signals to find.
Run:  python scripts/generate_synthetic_data.py
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np

SEED = 42
DAYS = 45
END_DATE = date(2026, 11, 30)
DATA_DIR = Path(__file__).resolve().parents[1] / "data"


@dataclass
class Profile:
    external_id: str
    name: str
    channel: str
    objective: str
    impressions: int  # mean daily impressions
    ctr: float  # click-through rate (fraction)
    cpc: float  # cost per click
    lead_rate: float  # leads / clicks
    close_rate: float  # conversions / leads
    aov: float  # average order value
    pattern: str = "steady"
    note: str = ""


PROFILES: list[Profile] = [
    Profile("CMP-001", "Search - Brand Terms", "google_search", "conversions", 9000, 0.085, 0.65, 0.22, 0.40, 140,
            note="Strong performer: high CTR and ROAS."),
    Profile("CMP-002", "Search - Generic Keywords", "google_search", "conversions", 26000, 0.032, 1.90, 0.12, 0.28,
            130),
    Profile("CMP-003", "Meta - Prospecting Video", "meta", "conversions", 120000, 0.0065, 0.85, 0.10, 0.25, 110,
            note="High reach, weak CTR."),
    Profile("CMP-004", "Meta - Retargeting Carousel", "meta", "conversions", 30000, 0.018, 0.70, 0.20, 0.42, 125,
            note="Efficient retargeting."),
    Profile("CMP-005", "LinkedIn - B2B Lead Gen", "linkedin", "leads", 18000, 0.0055, 7.80, 0.16, 0.30, 900,
            note="Expensive clicks, valuable leads."),
    Profile("CMP-006", "TikTok - Awareness Push", "tiktok", "conversions", 150000, 0.011, 0.45, 0.025, 0.12, 60,
            note="Underperformer: very low conversion rate and ROAS."),
    Profile("CMP-007", "Display - Remarketing Banners", "display", "conversions", 90000, 0.0045, 0.55, 0.11, 0.30, 95,
            pattern="fatigue", note="Creative fatigue: CTR decays over time."),
    Profile("CMP-008", "Email - Weekly Newsletter", "email", "conversions", 14000, 0.045, 0.05, 0.15, 0.35, 85,
            note="Tiny spend, high ROAS."),
    Profile("CMP-009", "YouTube - Product Demo", "youtube", "leads", 60000, 0.012, 0.40, 0.025, 0.30, 120,
            note="Funnel bottleneck: healthy CTR, very poor click-to-lead rate (landing page)."),
    Profile("CMP-010", "Meta - Lookalike Audiences", "meta", "conversions", 70000, 0.010, 0.95, 0.11, 0.26, 105,
            pattern="spend_spike", note="Anomaly: several days of spend spikes without conversions."),
    Profile("CMP-011", "Search - Competitor Terms", "google_search", "conversions", 11000, 0.024, 3.60, 0.09, 0.22, 130,
            note="Costly clicks, low ROAS."),
    Profile("CMP-012", "LinkedIn - Webinar Signups", "linkedin", "leads", 22000, 0.0070, 5.90, 0.30, 0.05, 700,
            note="Funnel bottleneck: many leads, very low lead-to-customer rate."),
]


def _weekday_factor(d: date, channel: str) -> float:
    weekend = d.weekday() >= 5
    if channel in ("linkedin", "google_search"):
        return 0.65 if weekend else 1.08
    if channel in ("tiktok", "meta", "youtube"):
        return 1.15 if weekend else 0.95
    if channel == "email":
        return 2.2 if d.weekday() == 1 else 0.8  # newsletter goes out on Tuesdays
    return 1.0


def generate_rows(seed: int = SEED, days: int = DAYS, profiles: list[Profile] | None = None) -> list[dict]:
    rng = np.random.default_rng(seed)
    start = END_DATE - timedelta(days=days - 1)
    spike_days = set(rng.choice(np.arange(10, days), size=4, replace=False).tolist())
    rows: list[dict] = []
    for p in profiles or PROFILES:
        for i in range(days):
            d = start + timedelta(days=i)
            impr = int(max(0, rng.normal(p.impressions, p.impressions * 0.08)) * _weekday_factor(d, p.channel))
            ctr = p.ctr * rng.normal(1.0, 0.06)
            if p.pattern == "fatigue":
                ctr *= max(0.35, 1.0 - 0.016 * i)  # ~1.6%/day decay
            ctr = float(np.clip(ctr, 0.0005, 0.5))
            clicks = int(rng.binomial(impr, ctr))
            cpc = p.cpc * rng.normal(1.0, 0.07)
            lead_rate, close_rate = p.lead_rate, p.close_rate
            if p.pattern == "spend_spike" and i in spike_days:
                cpc *= 3.2  # bidding misconfiguration: overspend
                lead_rate *= 0.15
                close_rate = 0.0
            spend = round(max(0.0, clicks * cpc), 2)
            leads = int(rng.binomial(clicks, float(np.clip(lead_rate * rng.normal(1, 0.08), 0, 1))))
            conversions = int(rng.binomial(leads, float(np.clip(close_rate * rng.normal(1, 0.1), 0, 1))))
            revenue = round(float(conversions * p.aov * rng.lognormal(0, 0.12)), 2) if conversions else 0.0
            rows.append(
                {
                    "campaign_id": p.external_id,
                    "campaign_name": p.name,
                    "channel": p.channel,
                    "objective": p.objective,
                    "date": d.isoformat(),
                    "impressions": impr,
                    "clicks": clicks,
                    "spend": f"{spend:.2f}",
                    "leads": leads,
                    "conversions": conversions,
                    "revenue": f"{revenue:.2f}",
                }
            )
    return rows


FIELDS = ["campaign_id", "campaign_name", "channel", "objective", "date", "impressions", "clicks", "spend",
          "leads", "conversions", "revenue"]


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    rows = generate_rows()
    write_csv(DATA_DIR / "synthetic_campaigns.csv", rows)
    # A small separate file that is convenient for demoing the upload flow.
    rng = np.random.default_rng(7)
    upload_rows = []
    start = END_DATE - timedelta(days=29)
    for ext, name, ch, impr0, ctr, cpc, lr, cr, aov in [
        ("UPL-101", "Pinterest - Seasonal Pins", "other", 40000, 0.009, 0.60, 0.08, 0.30, 75),
        ("UPL-102", "Bing - Search Generic", "google_search", 8000, 0.030, 1.20, 0.12, 0.25, 120),
    ]:
        for i in range(30):
            d = start + timedelta(days=i)
            impressions = int(rng.normal(impr0, impr0 * 0.08))
            clicks = int(rng.binomial(impressions, ctr))
            leads = int(rng.binomial(clicks, lr))
            conv = int(rng.binomial(leads, cr))
            upload_rows.append({
                "campaign_id": ext, "campaign_name": name, "channel": ch, "objective": "conversions",
                "date": d.isoformat(), "impressions": impressions, "clicks": clicks,
                "spend": f"{clicks * cpc * rng.normal(1, 0.05):.2f}", "leads": leads, "conversions": conv,
                "revenue": f"{conv * aov * rng.lognormal(0, 0.1):.2f}" if conv else "0.00",
            })
    write_csv(DATA_DIR / "sample_upload.csv", upload_rows)
    with (DATA_DIR / "campaign_profiles.md").open("w") as f:
        f.write("# Synthetic campaign profiles (fictional)\n\n")
        f.write("Generated by `scripts/generate_synthetic_data.py` (seed 42). Planted patterns:\n\n")
        f.write("| ID | Name | Channel | Pattern / note |\n|---|---|---|---|\n")
        for p in PROFILES:
            f.write(f"| {p.external_id} | {p.name} | {p.channel} | {p.note or p.pattern} |\n")
    print(f"Wrote {len(rows)} rows for {len(PROFILES)} campaigns over {DAYS} days, plus sample_upload.csv")


if __name__ == "__main__":
    main()
