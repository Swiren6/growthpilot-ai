"""Rule-based checks on generated text, used at runtime and by the evals."""

from __future__ import annotations

import re

PROHIBITED_CLAIMS = ["guaranteed", "guarantee", "100%", "#1", "number one", "risk-free", "best ever",
                     "will definitely", "certainly will", "no risk"]
HEADLINE_SOFT_MAX = 60
HEADLINE_HARD_MAX = 90
CTA_MAX = 25


def _texts(creative: dict) -> list[tuple[str, str]]:
    out = [(f"hooks[{i}]", h) for i, h in enumerate(creative.get("hooks", []))]
    out += [(f"headlines[{i}]", h) for i, h in enumerate(creative.get("headlines", []))]
    out += [(f"ctas[{i}]", c) for i, c in enumerate(creative.get("ctas", []))]
    for i, a in enumerate(creative.get("ad_copies", [])):
        out += [(f"ad_copies[{i}].{k}", a.get(k, "")) for k in ("headline", "body", "cta")]
    lp = creative.get("landing_page", {}) or {}
    out += [("landing_page.headline", lp.get("headline", "")), ("landing_page.subheadline", lp.get("subheadline", "")),
            ("landing_page.cta", lp.get("cta", ""))]
    out += [(f"landing_page.bullets[{i}]", b) for i, b in enumerate(lp.get("bullets", []))]
    return out


def _contains(text: str, phrase: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(phrase.lower()) + r"(?!\w)", text.lower()) is not None


def creative_compliance(creative: dict, brand_voice: dict) -> dict:
    issues: list[dict] = []
    warnings: list[dict] = []
    texts = _texts(creative)
    counts = {"hooks": 5, "headlines": 3, "ctas": 3, "ad_copies": 2}
    for k, n in counts.items():
        if len(creative.get(k, [])) != n:
            issues.append({"field": k, "issue": f"expected {n}, got {len(creative.get(k, []))}"})
    for field, text in texts:
        for w in brand_voice.get("banned_words", []):
            if w and _contains(text, w):
                issues.append({"field": field, "issue": f"contains banned word '{w}'"})
        for claim in PROHIBITED_CLAIMS:
            if _contains(text, claim):
                issues.append({"field": field, "issue": f"unverifiable claim '{claim}'"})
        is_headline = field.endswith("headline") and not field.endswith("subheadline") or field.startswith(
            "headlines")
        if is_headline and len(text) > HEADLINE_HARD_MAX:
            issues.append({"field": field, "issue": f"headline longer than {HEADLINE_HARD_MAX} chars"})
        elif is_headline and len(text) > HEADLINE_SOFT_MAX:
            warnings.append({"field": field, "issue": f"headline longer than {HEADLINE_SOFT_MAX} chars"})
        if field.endswith("cta") or field.startswith("ctas"):
            if len(text) > CTA_MAX:
                warnings.append({"field": field, "issue": f"CTA longer than {CTA_MAX} chars"})
    all_text = " ".join(t for _, t in texts)
    for phrase in brand_voice.get("must_include", []):
        if phrase and not _contains(all_text, phrase):
            issues.append({"field": "*", "issue": f"missing required phrase '{phrase}'"})
    return {"compliant": not issues, "issues": issues, "warnings": warnings}


GUARANTEE_PATTERNS = re.compile(r"\b(guarantee[sd]?|will definitely|certainly will|assured|100% (?:sure|certain))\b",
                                re.IGNORECASE)


def has_guarantee_language(text: str) -> bool:
    return bool(GUARANTEE_PATTERNS.search(text or ""))


WINNER_CLAIM = re.compile(r"\b(clear winner|is the winner|declare[sd]? .*winner|won the test|outperformed)\b",
                          re.IGNORECASE)
NEGATED_WINNER = re.compile(r"\b(no|cannot|can't|not) (?:\w+ ){0,3}(winner|declared)", re.IGNORECASE)


def narrative_consistent(summary: str, decision: str) -> bool:
    """An inconclusive / unsupported result must not be described as a win."""
    if decision == "supported":
        return True
    return not (WINNER_CLAIM.search(summary or "") and not NEGATED_WINNER.search(summary or ""))
