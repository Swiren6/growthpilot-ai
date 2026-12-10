"""Rule-based responders used by MockProvider.

Each ``build_<task>(context)`` returns a raw dict that must validate against
the agent's schema — exactly like a real model response. They only reuse
numbers present in the context, so grounding checks hold in mock mode.
"""

from __future__ import annotations

CHANNEL_LABEL = {
    "google_search": "search", "meta": "Meta", "linkedin": "LinkedIn", "tiktok": "TikTok", "email": "email",
    "display": "display", "youtube": "YouTube", "other": "other",
}


METRIC_LABEL = {"ctr": "CTR", "cpc": "CPC", "cpl": "CPL", "roas": "ROAS", "conversion_rate": "conversion rate",
                "click_to_lead_rate": "click-to-lead rate", "lead_to_conversion_rate": "lead-to-customer rate"}


def _fmt(v: float | None, kind: str = "") -> str:
    if v is None:
        return "n/a"
    if kind == "pct":
        return f"{v:.2f}%"
    if kind == "money":
        return f"${v:,.2f}"
    if kind == "x":
        return f"{v:.2f}x"
    return f"{v:,.2f}"


def _campaign(facts: dict, ext: str) -> dict | None:
    return next((c for c in facts.get("campaigns", []) if c["external_id"] == ext), None)


def _ev(ext: str | None, metric: str, value: float | None, context: str | None = None, date: str | None = None):
    return {"campaign_external_id": ext, "metric": metric, "value": value, "context": context, "date": date}


# ---------------------------------------------------------------- Analyst ----
def build_analyst(ctx: dict) -> dict:
    f = ctx["facts"]
    p = f["portfolio"]
    k, t, b = p["kpis"], p["totals"], f["benchmarks"]
    under, bottl, anom, trends, top = (f["underperformers"], f["bottlenecks"], f["anomalies"], f["trends"],
                                       f["top_performers"])
    diagnosis = (
        f"Across {p['campaign_count']} campaigns the portfolio spent {_fmt(t['spend'], 'money')} and generated "
        f"{_fmt(t['revenue'], 'money')} in revenue (ROAS {_fmt(k['roas'], 'x')}). "
        f"{len(under)} campaign(s) underperform on efficiency, {len(bottl)} show a funnel bottleneck, "
        f"and {len(anom)} daily anomaly signal(s) were detected. "
        + (f"Returns are concentrated in {top[0]['name']} (ROAS {_fmt(top[0]['roas'], 'x')})." if top else "")
    )
    observations = [{
        "statement": f"Portfolio ROAS is {_fmt(k['roas'], 'x')} with an average CTR of {_fmt(k['ctr'], 'pct')} "
                     f"and a conversion rate of {_fmt(k['conversion_rate'], 'pct')}.",
        "evidence": [_ev("PORTFOLIO", "roas", k["roas"]), _ev("PORTFOLIO", "ctr", k["ctr"]),
                     _ev("PORTFOLIO", "conversion_rate", k["conversion_rate"])],
    }]
    for tp in top[:2]:
        observations.append({
            "statement": f"{tp['name']} ({CHANNEL_LABEL.get(tp['channel'], tp['channel'])}) returns "
                         f"{_fmt(tp['roas'], 'x')} on {_fmt(tp['spend'], 'money')} of spend, versus a campaign "
                         f"median ROAS of {_fmt(b['roas'], 'x')}.",
            "evidence": [_ev(tp["external_id"], "roas", tp["roas"]), _ev(tp["external_id"], "spend", tp["spend"]),
                         _ev("BENCHMARK", "roas", b["roas"])],
        })
    for tr in trends[:2]:
        observations.append({
            "statement": f"{tr['name']} shows a {tr['direction']} {tr['metric'].replace('_', ' ')} trend "
                         f"({tr['relative_change_pct']}% over the period; first-week avg {tr['first_7d_avg']}, "
                         f"last-week avg {tr['last_7d_avg']}).",
            "evidence": [_ev(tr["external_id"], f"{tr['metric']}_relative_change_pct", tr["relative_change_pct"])],
        })

    problems = []
    for u in under:
        r0 = u["reasons"][0]
        problems.append({
            "campaign_external_id": u["external_id"],
            "title": f"{u['name']}: weak {r0['metric'].upper()}",
            "description": " ".join(r["explanation"] for r in u["reasons"])
            + f" It spent {_fmt(u['spend'], 'money')} in the period.",
            "severity": u["severity"],
            "evidence": [_ev(u["external_id"], r["metric"], r["value"]) for r in u["reasons"]]
            + [_ev(u["external_id"], "spend", u["spend"])],
        })
    for bt in bottl:
        problems.append({
            "campaign_external_id": bt["external_id"],
            "title": f"{bt['name']}: bottleneck at {bt['stage_label']}",
            "description": f"The {bt['stage_label'].lower()} rate is {bt['value']}% vs a median of "
                           f"{bt['benchmark']}% ({bt['ratio_to_benchmark']}x the benchmark).",
            "severity": "high" if bt["ratio_to_benchmark"] < 0.25 else "medium",
            "evidence": [_ev(bt["external_id"], bt["stage"], bt["value"]),
                         _ev("BENCHMARK", bt["stage"], bt["benchmark"])],
        })
    by_campaign: dict[str, list[dict]] = {}
    for a in anom:
        by_campaign.setdefault(a["external_id"], []).append(a)
    for ext, items in by_campaign.items():
        a0 = items[0]
        problems.append({
            "campaign_external_id": ext,
            "title": f"{a0['name']}: {len(items)} anomalous day(s) in {a0['metric'].upper()}",
            "description": f"Daily {a0['metric']} reached {a0['value']} on {a0['date']} against a typical "
                           f"{a0['expected']} (robust z = {a0['robust_z']}), with {a0['conversions']} conversions "
                           f"that day. Check bidding rules and tracking.",
            "severity": "high" if abs(a0["robust_z"]) > 10 else "medium",
            "evidence": [_ev(ext, a["metric"], a["value"], date=a["date"]) for a in items[:4]],
        })
    problems = problems[:10]

    opportunities = []
    if top:
        opportunities.append({
            "title": "Shift budget toward proven high-ROAS campaigns",
            "description": "Test incremental budget on the top-ROAS campaigns while watching for diminishing "
                           "returns; scale gradually and confirm with a holdout before committing.",
            "campaign_external_ids": [x["external_id"] for x in top[:2]],
            "evidence": [_ev(x["external_id"], "roas", x["roas"]) for x in top[:2]],
        })
    for bt in bottl[:2]:
        opportunities.append({
            "title": f"Fix the {bt['stage_label'].split('(')[-1].rstrip(')')} stage of {bt['name']}",
            "description": "Bringing this stage closer to the portfolio median is the largest lever for this "
                           "campaign because upstream traffic already exists.",
            "campaign_external_ids": [bt["external_id"]],
            "evidence": [_ev(bt["external_id"], bt["stage"], bt["value"])],
        })
    if not opportunities:
        opportunities.append({"title": "Collect more data", "description": "Not enough signal yet.",
                              "campaign_external_ids": [], "evidence": [_ev("PORTFOLIO", "spend", t["spend"])]})
    return {"diagnosis": diagnosis, "key_observations": observations[:8], "performance_problems": problems,
            "opportunities": opportunities[:8]}


# ------------------------------------------------------------- Strategist ----
TEMPLATES = {
    "click_to_lead_rate": dict(
        title="Rebuild the {name} landing page around one conversion goal",
        change="Create a focused landing page variant: message-match the ad promise in the headline, cut the form "
               "to the essential fields, add social proof above the fold, and remove competing links.",
        kpi="conversion_rate", low=8, high=30, cost="medium", conf=0.6,
        cost_rationale="Requires design and copy work on one page; no media spend change.",
        validation="A/B test current page (control) vs. new page (variant) with a 50/50 traffic split; "
                   "run until the pre-computed sample size per arm is reached; two-proportion z-test at alpha 0.05."),
    "lead_to_conversion_rate": dict(
        title="Add a fast-follow nurture sequence for {name} leads",
        change="Contact new leads within one hour and add a 3-step email nurture that addresses the top "
               "objections before the sales call.",
        kpi="conversion_rate", low=5, high=25, cost="low", conf=0.5,
        cost_rationale="Uses existing CRM automation; mostly copywriting effort.",
        validation="Randomly assign new leads to current follow-up (control) or the new sequence (variant); compare "
                   "lead-to-customer conversion with a two-proportion z-test once the sample size is reached."),
    "ctr": dict(
        title="Refresh creatives for {name} to counter ad fatigue",
        change="Introduce a new creative set (new hook, visual and headline) and rotate it in evenly against the "
               "current best ad; cap frequency for the audience.",
        kpi="ctr", low=10, high=35, cost="low", conf=0.65,
        cost_rationale="New creative assets only; budget unchanged.",
        validation="Split impressions evenly between current and new creative; compare CTR with a two-proportion "
                   "z-test once each arm reaches the required impressions."),
    "roas": dict(
        title="Tighten targeting on {name} to restore profitability",
        change="Exclude the lowest-converting segments/keywords and move that budget to the best-performing ad "
               "groups inside the same campaign.",
        kpi="conversion_rate", low=10, high=40, cost="low", conf=0.55,
        cost_rationale="Configuration change only, executed in simulation.",
        validation="Simulated split: current targeting vs. tightened targeting at equal budget; compare conversion "
                   "rate per click with a two-proportion z-test."),
    "cpl": dict(
        title="Pre-qualify {name} leads to lower wasted spend",
        change="Add one qualifying question to the lead form and tighten the audience to decision-maker titles.",
        kpi="conversion_rate", low=5, high=20, cost="low", conf=0.5,
        cost_rationale="Form and audience settings change only.",
        validation="A/B test the current form vs. the qualified form; compare the share of clicks that become "
                   "customers using a two-proportion z-test."),
    "cpc": dict(
        title="Add bid caps and spike alerts on {name}",
        change="Set a maximum CPC cap near the campaign's typical CPC and an automated alert when daily CPC exceeds "
               "2x the median.",
        kpi="conversion_rate", low=3, high=15, cost="low", conf=0.7,
        cost_rationale="Rule configuration only.",
        validation="Compare conversion rate per click over matched periods with and without caps (simulated A/B)."),
}


def _candidates(f: dict) -> list[tuple[str, dict, list[dict]]]:
    """(signal_key, campaign_summary, evidence) ordered by severity."""
    out: list[tuple[str, dict, list[dict]]] = []
    b = f["benchmarks"]
    for bt in f["bottlenecks"]:
        c = _campaign(f, bt["external_id"])
        if c:
            out.append((bt["stage"], c, [_ev(c["external_id"], bt["stage"], bt["value"]),
                                         _ev("BENCHMARK", bt["stage"], bt["benchmark"])]))
    for tr in f["trends"]:
        if tr["direction"] == "declining" and tr["metric"] == "ctr":
            c = _campaign(f, tr["external_id"])
            if c:
                out.append(("ctr", c, [_ev(c["external_id"], "ctr_relative_change_pct", tr["relative_change_pct"]),
                                       _ev(c["external_id"], "ctr", c["kpis"]["ctr"])]))
    for u in f["underperformers"]:
        c = _campaign(f, u["external_id"])
        if c:
            m = u["reasons"][0]["metric"]
            out.append((m, c, [_ev(c["external_id"], m, c["kpis"][m]), _ev("BENCHMARK", m, b[m])]))
    seen = set()
    for a in f["anomalies"]:
        if a["metric"] == "cpc" and a["external_id"] not in seen:
            seen.add(a["external_id"])
            c = _campaign(f, a["external_id"])
            if c:
                out.append(("cpc", c, [_ev(c["external_id"], "cpc", a["value"], date=a["date"]),
                                       _ev(c["external_id"], "cpc", c["kpis"]["cpc"])]))
    return out


def build_strategist(ctx: dict) -> dict:
    f = ctx["facts"]
    lessons = ctx.get("lessons", [])
    chosen, used_campaigns, used_types = [], set(), set()
    for key, c, evidence in _candidates(f):
        if c["external_id"] in used_campaigns or (key in used_types and len(_candidates(f)) > 3):
            continue
        used_campaigns.add(c["external_id"])
        used_types.add(key)
        chosen.append((key, c, evidence))
        if len(chosen) == 3:
            break
    # Fallback so that exactly three hypotheses are always produced.
    for c in sorted(f["campaigns"], key=lambda x: x["kpis"]["roas"] or 0):
        if len(chosen) >= 3:
            break
        if c["external_id"] not in used_campaigns:
            used_campaigns.add(c["external_id"])
            chosen.append(("ctr", c, [_ev(c["external_id"], "ctr", c["kpis"]["ctr"])]))

    hyps = []
    for key, c, evidence in chosen:
        tpl = TEMPLATES[key]
        conf, considered, adj_note = tpl["conf"], [], ""
        for les in lessons:
            if les.get("channel") in (c["channel"], None) and les.get("kpi") in (tpl["kpi"], None):
                considered.append(les["title"])
                if les.get("lesson_type") == "failure":
                    conf -= 0.15
                    adj_note = f" A previous related test failed ('{les['title']}'), so confidence was lowered."
                elif les.get("lesson_type") == "success":
                    conf += 0.1
                    adj_note = f" A previous related test succeeded ('{les['title']}'), raising confidence."
        conf = round(min(0.9, max(0.1, conf)), 2)
        hyps.append({
            "title": tpl["title"].format(name=c["name"]),
            "target_campaign_external_id": c["external_id"],
            "problem": f"{c['name']} has a weak {METRIC_LABEL.get(key, key)} compared with the rest of the "
                       f"portfolio, which limits the return on its ${c['totals']['spend']:,.2f} of spend.",
            "evidence": evidence,
            "proposed_change": tpl["change"],
            "expected_impact": {
                "kpi": tpl["kpi"], "relative_lift_low_pct": tpl["low"], "relative_lift_high_pct": tpl["high"],
                "uncertainty_note": "Directional estimate from typical outcomes of similar changes, not a forecast. "
                                    "The true effect may be zero or negative; only the experiment can confirm it."
                                    + adj_note,
            },
            "estimated_cost": tpl["cost"],
            "cost_rationale": tpl["cost_rationale"],
            "confidence": conf,
            "primary_kpi": tpl["kpi"],
            "validation_method": tpl["validation"],
            "lessons_considered": considered[:10],
        })
    return {"hypotheses": hyps}


# --------------------------------------------------------------- Creative ----
def _clean(text: str, banned: list[str]) -> str:
    for w in banned:
        if w and w.lower() in text.lower():
            import re

            text = re.sub(re.escape(w), "", text, flags=re.IGNORECASE)
    return " ".join(text.split())


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _fit(s: str, n: int) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0]


def build_creative(ctx: dict) -> dict:
    v = ctx["brand_voice"]
    product, audience, value = v["product"], v["audience"], v["value_proposition"].rstrip(".")
    hyp = ctx.get("hypothesis") or {}
    angle = hyp.get("title", "")
    banned = v.get("banned_words", [])
    must = [m for m in v.get("must_include", []) if m]
    hooks = [
        f"What if you could {value}?",
        f"{_cap(audience)}: there is an easier way.",
        f"Meet {product}.",
        "Less busywork. Better results.",
        f"Why {audience} choose {product}",
    ]
    headlines = [
        _fit(_cap(value), 60),
        _fit(f"{product} for {audience}", 60),
        _fit(f"See how {product} works for you", 60),
    ]
    ctas = ["Start free trial", "See how it works", "Get a demo"]
    extra = "".join(f" {_cap(m)}." for m in must)
    ad_copies = [
        {"headline": headlines[0],
         "body": _fit(f"{product} helps {audience} {value}.{extra}", 390), "cta": ctas[0]},
        {"headline": headlines[1],
         "body": _fit(f"Spend less time on busywork and more on what matters. {product} is built for {audience}."
                      + (f" Focus of this test: {angle}." if angle else "") + extra, 390),
         "cta": ctas[1]},
    ]
    landing = {
        "headline": headlines[2],
        "subheadline": _fit(f"{product} is made for {audience} who want to {value}.{extra}", 200),
        "bullets": [f"Set up in minutes, built for {audience}"[:120], f"Designed to help you {value}"[:120],
                    "Clear pricing and no long-term lock-in"],
        "cta": ctas[2],
    }
    improvements = [
        f"Lead with the outcome ({value}) before listing features.",
        "Match the landing page headline to the ad hook to reduce drop-off.",
        f"Keep the tone {v['tone']} and avoid unverifiable superlatives.",
    ]
    if angle:
        improvements.append(f"Align the variant with the hypothesis under test: {angle}.")
    return {
        "hooks": [_clean(h, banned) for h in hooks],
        "headlines": [_clean(h, banned) for h in headlines],
        "ctas": ctas,
        "ad_copies": [{**a, "headline": _clean(a["headline"], banned), "body": _clean(a["body"], banned)}
                      for a in ad_copies],
        "landing_page": {**landing, "subheadline": _clean(landing["subheadline"], banned),
                         "bullets": [_clean(b, banned) for b in landing["bullets"]]},
        "messaging_improvements": improvements,
    }


# -------------------------------------------------------------- Evaluator ----
def build_evaluator(ctx: dict) -> dict:
    s = ctx["stats"]
    e = ctx["experiment"]
    decision = s["decision"]
    lift = s["relative_lift_pct"]
    ci = s["ci_95_absolute_pct"]
    p_txt = "p < 0.001" if s["p_value"] < 0.001 else f"p = {s['p_value']:.3f}"
    base = (f"Control converted at {s['control']['rate_pct']}% (n={s['control']['visitors']:,}) and the variant at "
            f"{s['variant']['rate_pct']}% (n={s['variant']['visitors']:,}), a relative lift of {lift}% "
            f"(95% CI for the absolute difference: {ci[0]} to {ci[1]} points; {p_txt}).")
    if decision == "supported":
        summary = base + " The difference is statistically significant and the test reached its planned sample " \
                         "size, so the result supports the hypothesis."
        rec = "Roll out the variant in a controlled way and keep monitoring the primary KPI."
        title = f"Worked: {e['hypothesis_title']}"[:150]
    elif decision == "not_supported":
        summary = base + " " + s["reason"] + " The result does not support the hypothesis."
        rec = "Keep the control. Record why the idea did not work before trying a different approach."
        title = f"Did not work: {e['hypothesis_title']}"[:150]
    else:
        summary = base + " " + s["reason"] + " No winner can be declared."
        rec = "Do not roll out. Extend the test to the required sample size or test a bolder change."
        title = f"Inconclusive: {e['hypothesis_title']}"[:150]
    lesson = (f"Experiment '{e['name']}' on {e.get('channel') or 'the campaign'} tested: {e['hypothesis_title']}. "
              f"Outcome: {decision.replace('_', ' ')}; relative lift {lift}% with {p_txt} "
              f"(simulated data). {rec}")
    return {"summary": summary, "recommendation": rec, "lesson_title": title, "lesson_content": lesson,
            "tags": [t for t in [e.get("channel"), e.get("primary_kpi"), decision] if t]}
