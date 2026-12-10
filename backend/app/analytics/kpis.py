"""Deterministic KPI calculations.

These are the single source of truth for every KPI shown in the UI or given to
an agent. LLMs never compute KPIs; they only read the values produced here.

Rules:
* A zero, negative-free-but-missing, NaN or None denominator yields ``None``
  (displayed as "n/a"), never ``0`` or ``inf``.
* Missing numerators are treated as missing (``None``), not zero.
"""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

Number = int | float | Decimal | None

KPI_NAMES = ("ctr", "cpc", "cpl", "conversion_rate", "roas")

KPI_LABELS = {
    "ctr": "CTR (%)",
    "cpc": "CPC",
    "cpl": "CPL",
    "conversion_rate": "Conversion rate (%)",
    "roas": "ROAS",
}

# Direction in which a KPI is "better" (used for benchmarking and anomaly language).
HIGHER_IS_BETTER = {"ctr": True, "cpc": False, "cpl": False, "conversion_rate": True, "roas": True}


def _num(x: Number) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return v


def safe_divide(numerator: Number, denominator: Number, scale: float = 1.0, ndigits: int = 4) -> float | None:
    n, d = _num(numerator), _num(denominator)
    if n is None or d is None or d == 0:
        return None
    return round(n / d * scale, ndigits)


def ctr(clicks: Number, impressions: Number) -> float | None:
    """CTR = clicks / impressions x 100"""
    return safe_divide(clicks, impressions, 100)


def cpc(spend: Number, clicks: Number) -> float | None:
    """CPC = spend / clicks"""
    return safe_divide(spend, clicks)


def cpl(spend: Number, leads: Number) -> float | None:
    """CPL = spend / leads"""
    return safe_divide(spend, leads)


def conversion_rate(conversions: Number, clicks: Number) -> float | None:
    """Conversion rate = conversions / clicks x 100"""
    return safe_divide(conversions, clicks, 100)


def roas(revenue: Number, spend: Number) -> float | None:
    """ROAS = revenue / spend"""
    return safe_divide(revenue, spend)


def compute_kpis(totals: dict[str, Any]) -> dict[str, float | None]:
    """Compute all KPIs from a dict of raw totals."""
    g = totals.get
    return {
        "ctr": ctr(g("clicks"), g("impressions")),
        "cpc": cpc(g("spend"), g("clicks")),
        "cpl": cpl(g("spend"), g("leads")),
        "conversion_rate": conversion_rate(g("conversions"), g("clicks")),
        "roas": roas(g("revenue"), g("spend")),
    }
