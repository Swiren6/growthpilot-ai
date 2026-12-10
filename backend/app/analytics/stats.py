"""Experiment statistics (deterministic, SciPy-based).

Method
------
* Two-sided two-proportion z-test (pooled SE) for H0: p_variant == p_control.
* 95% Wald confidence interval (unpooled SE) for the absolute difference.
* Required sample size per arm for the planned minimum detectable effect
  (relative MDE), alpha = 0.05, power = 0.8.
* Normal-approximation probability that the variant beats control (reported
  as a descriptive figure only — not used for the decision).

Decision rules (a higher observed rate alone is never enough):
* insufficient data  -> fewer than 100 visitors or 10 conversions in an arm
* supported          -> p < alpha, positive lift, each arm >= required n
* not_supported      -> p < alpha with negative lift, OR p >= alpha while each
                        arm >= required n (well-powered null at the planned MDE)
* inconclusive       -> anything else (e.g. significant but under-powered, or
                        not significant and under-powered)
"""

from __future__ import annotations

import math
from typing import Literal

from scipy.stats import norm

Decision = Literal["supported", "not_supported", "inconclusive"]
ALPHA = 0.05
POWER = 0.80
MIN_VISITORS = 100
MIN_CONVERSIONS = 10


def required_sample_size(baseline_rate: float, mde_relative: float, alpha: float = ALPHA,
                         power: float = POWER) -> int | None:
    """Per-arm n to detect a relative change ``mde_relative`` from ``baseline_rate``."""
    if not (0 < baseline_rate < 1) or mde_relative <= 0:
        return None
    p1 = baseline_rate
    p2 = min(0.9999, p1 * (1 + mde_relative))
    z_a, z_b = norm.ppf(1 - alpha / 2), norm.ppf(power)
    p_bar = (p1 + p2) / 2
    num = (z_a * math.sqrt(2 * p_bar * (1 - p_bar)) + z_b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
    return math.ceil(num / (p2 - p1) ** 2)


def two_proportion_test(c_conv: int, c_n: int, v_conv: int, v_n: int) -> dict:
    if c_n <= 0 or v_n <= 0:
        raise ValueError("Both arms need at least one visitor.")
    if not (0 <= c_conv <= c_n and 0 <= v_conv <= v_n):
        raise ValueError("Conversions must be between 0 and visitors.")
    pc, pv = c_conv / c_n, v_conv / v_n
    pooled = (c_conv + v_conv) / (c_n + v_n)
    se_pooled = math.sqrt(pooled * (1 - pooled) * (1 / c_n + 1 / v_n))
    z = (pv - pc) / se_pooled if se_pooled > 0 else 0.0
    p_value = 2 * norm.sf(abs(z)) if se_pooled > 0 else 1.0  # sf avoids 1-cdf underflow to 0
    se_diff = math.sqrt(pc * (1 - pc) / c_n + pv * (1 - pv) / v_n)
    zc = norm.ppf(1 - ALPHA / 2)
    diff = pv - pc
    return {
        "control_rate": pc, "variant_rate": pv, "absolute_diff": diff,
        "relative_lift": (diff / pc) if pc > 0 else None,
        "z": float(z), "p_value": p_value,
        "ci_low": diff - zc * se_diff, "ci_high": diff + zc * se_diff,
        "prob_variant_better": float(norm.cdf(diff / se_diff)) if se_diff > 0 else 0.5,
    }


def evaluate_experiment(c_conv: int, c_n: int, v_conv: int, v_n: int, mde_relative: float = 0.10,
                        alpha: float = ALPHA, planned_sample_size: int | None = None) -> dict:
    """``planned_sample_size`` is the per-arm n fixed *before* the test (pre-registered power
    analysis). When given, adequacy is judged against the plan rather than re-derived from the
    observed control rate, which would move the goalposts after the fact."""
    t = two_proportion_test(c_conv, c_n, v_conv, v_n)
    if planned_sample_size:
        req = int(planned_sample_size)
    else:
        req = required_sample_size(t["control_rate"], mde_relative, alpha) if t["control_rate"] > 0 else None
    min_n = min(c_n, v_n)
    powered = bool(req is not None and min_n >= req)
    significant = bool(t["p_value"] < alpha)

    if min(c_n, v_n) < MIN_VISITORS or min(c_conv, v_conv) < MIN_CONVERSIONS:
        decision: Decision = "inconclusive"
        reason = (f"Insufficient data: each arm needs at least {MIN_VISITORS} visitors and "
                  f"{MIN_CONVERSIONS} conversions.")
    elif significant and t["absolute_diff"] > 0 and powered:
        decision, reason = "supported", "Statistically significant positive lift with adequate sample size."
    elif significant and t["absolute_diff"] < 0:
        decision, reason = "not_supported", "The variant performed significantly worse than control."
    elif significant and not powered:
        decision = "inconclusive"
        reason = (f"Significant at p<{alpha}, but each arm has {min_n} visitors versus {req} required for the "
                  f"planned {mde_relative:.0%} MDE; the estimate is likely inflated. Extend the test.")
    elif not significant and powered:
        decision = "not_supported"
        reason = (f"No significant difference although the test was powered to detect a {mde_relative:.0%} "
                  f"relative change.")
    else:
        decision = "inconclusive"
        reason = (f"Not statistically significant and under-powered ({min_n} visitors per arm vs {req} "
                  f"required).")

    def pct(x: float | None, nd: int = 3) -> float | None:
        return None if x is None else round(x * 100, nd)

    return {
        "method": "two-sided two-proportion z-test",
        "alpha": alpha, "power_target": POWER, "mde_relative_pct": round(mde_relative * 100, 1),
        "control": {"visitors": c_n, "conversions": c_conv, "rate_pct": pct(t["control_rate"])},
        "variant": {"visitors": v_n, "conversions": v_conv, "rate_pct": pct(t["variant_rate"])},
        "absolute_diff_pct_points": pct(t["absolute_diff"]),
        "relative_lift_pct": pct(t["relative_lift"], 2),
        "ci_95_absolute_pct": [pct(t["ci_low"]), pct(t["ci_high"])],
        "z_score": round(t["z"], 3),
        "p_value": float(f"{t['p_value']:.4g}"),
        "prob_variant_better": round(t["prob_variant_better"], 4),
        "required_sample_size_per_arm": req,
        "sample_size_source": "pre-registered plan" if planned_sample_size else "computed from observed control rate",
        "adequately_powered": powered,
        "statistically_significant": significant,
        "decision": decision,
        "reason": reason,
    }
