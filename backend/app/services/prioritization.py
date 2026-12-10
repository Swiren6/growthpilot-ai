"""Transparent ICE prioritisation (Impact x Confidence x Ease).

* Impact (1-10):     midpoint of the expected relative-lift range, 4 points per
                     10% lift, capped at 10 (so a 25% midpoint -> 10).
* Confidence (1-10): agent confidence (0-1) x 10.
* Ease (1-10):       low cost -> 8, medium -> 5, high -> 2.
* Priority score:    (I x C x E) / 100  -> range 0.01 .. 10.

Scores are deterministic and stored with each hypothesis so the UI can show
how a rank was produced.
"""

from __future__ import annotations

EASE_BY_COST = {"low": 8.0, "medium": 5.0, "high": 2.0}


def ice_scores(expected_impact: dict, confidence: float, estimated_cost: str) -> dict[str, float]:
    low = float(expected_impact.get("relative_lift_low_pct", 0))
    high = float(expected_impact.get("relative_lift_high_pct", 0))
    mid = max(0.0, (low + high) / 2)
    impact = round(min(10.0, max(1.0, mid * 0.4)), 2)
    conf = round(min(10.0, max(1.0, float(confidence) * 10)), 2)
    ease = EASE_BY_COST.get(estimated_cost, 5.0)
    return {
        "impact_score": impact,
        "confidence_score": conf,
        "ease_score": ease,
        "priority_score": round(impact * conf * ease / 100, 3),
    }


FORMULA = "priority = (Impact x Confidence x Ease) / 100; Impact = min(10, 0.4 x midpoint lift %), " \
          "Confidence = 10 x agent confidence, Ease = {low: 8, medium: 5, high: 2}[cost]"
