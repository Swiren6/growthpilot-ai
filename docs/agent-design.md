# Agent design

GrowthPilot AI's agents follow one rule: **code computes, models interpret**. Every number an agent sees
comes from deterministic Python. Every number an agent cites is checked against that source before anyone
acts on it, and every action an agent proposes passes an autonomy guard.

## Shared runtime (`app/agents/base.py`)

Every run goes through the same path:

1. Create an `agent_runs` row (`status=running`, provider, model, prompt name and version, autonomy level,
   input summary and input payload).
2. Render the versioned prompt (`app/prompts/*.md`).
3. Call the provider in a worker thread with a hard timeout (`AGENT_TIMEOUT_SECONDS`).
4. Validate the response against the agent's Pydantic schema. If validation fails, retry once with the
   validation errors as feedback. If it fails again, the run is marked `failed` and nothing is stored.
5. Run post-checks (grounding, compliance, narrative consistency) and write the timestamped log, output and
   duration to the run.

A failed or timed-out run is still recorded (`status=failed` with the error), so the AI Agent Center shows
failures as well as successes.

## LLM providers (`app/agents/llm/`)

| Provider | Structured output | Used when |
|---|---|---|
| `AnthropicProvider` | Forced tool call (`tool_choice={"type": "tool", "name": "submit_output"}`) whose `input_schema` is the agent's Pydantic schema with `$ref`s inlined | `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` set |
| `OpenAIProvider` | `response_format={"type": "json_object"}` plus the JSON schema in the system prompt | `LLM_PROVIDER=openai` and `OPENAI_API_KEY` set |
| `OpenAIProvider` (OpenRouter mode) | Same as OpenAI, pointed at `https://openrouter.ai/api/v1` | `LLM_PROVIDER=openrouter` and `OPENROUTER_API_KEY` set |
| `MockProvider` | Rule-based responders that read the same structured context the real model receives | Default, or when the selected provider has no key |

The mock provider is not a stub that returns fixed text. It builds analyses, hypotheses and copy from the
actual fact sheet, retrieved lessons and brand voice. It never calls a model, and every run it produces is
labelled `provider=mock` in the UI.

## The fact sheet

`analytics/engine.analyze_portfolio()` produces the deterministic fact sheet that every reasoning agent
receives:

| Section | How it is computed |
|---|---|
| `portfolio` | Totals and KPIs over all rows |
| `benchmarks` | Median of each KPI and funnel rate across campaigns |
| `campaigns` | Totals, KPIs and funnel rates per campaign |
| `underperformers` | ROAS < 1 (losing money, high severity), ROAS < 0.5 × median, or CPL > 2 × median |
| `bottlenecks` | The weakest funnel stage (CTR, click→lead, lead→conversion) when it is below 0.4 × the median stage rate |
| `anomalies` | Daily CPC, CTR or conversion rate with a robust z-score (median / MAD) above 4.5, on days with ≥ 30 clicks; conversion-rate anomalies only for campaigns with ≥ 10 conversions per day |
| `trends` | Linear regression of daily CTR and conversion rate; flagged when p < 0.01 and the change over the period is at least 25% |
| `top_performers` | Highest ROAS |

KPI formulas (`analytics/kpis.py`): CTR = clicks / impressions × 100, CPC = spend / clicks, CPL = spend /
leads, conversion rate = conversions / clicks × 100, ROAS = revenue / spend. A zero or missing denominator
yields `null` (shown as "n/a"), never 0 or infinity.

## Agent 1: Campaign Analyst

- **Input:** the fact sheet (bounded to the 30 highest-spend campaigns plus every flagged campaign, so large
  uploads still fit in the prompt).
- **Output (`AnalystOutput`):** `diagnosis`, `key_observations[]`, `performance_problems[]`,
  `opportunities[]`. Every observation, problem and opportunity carries `evidence[]` items
  `{campaign_external_id, metric, value, date?}`.
- **Grounding:** `agents/grounding.py` indexes every number in the fact sheet and checks each evidence item
  (1% relative or 0.011 absolute tolerance). The result (`evidence_items`, `ungrounded`, `grounding_rate`) is
  stored with the run and shown in its log.

## Agent 2: Growth Strategist

- **Input:** the analyst's output, the fact sheet, and lessons retrieved from the knowledge base.
- **Lesson retrieval:** for each performance problem, the knowledge base is searched with the problem text,
  boosted by the campaign's channel and the relevant KPI. Lessons above a relevance threshold are passed in,
  and each one's `times_retrieved` counter is incremented. This closes the learning loop: a lesson stored by
  the evaluator is visible to the next strategist run.
- **Output (`StrategistOutput`):** exactly three hypotheses, each with title, target campaign, problem,
  evidence, proposed change, expected impact `{kpi, relative_lift_low_pct, relative_lift_high_pct,
  uncertainty_note}`, estimated cost (`low | medium | high`) with a rationale, confidence (0–1), primary KPI,
  validation method and the lessons considered.
- **Honest impact:** the schema forces a range (low ≤ high) and an uncertainty note; the prompt forbids
  guarantees; a post-check flags guarantee language; the eval suite fails the run if it appears.
- **Learning effect (mock provider):** a related past *failure* lowers confidence by 0.15 and a related
  *success* raises it by 0.10, and the uncertainty note says so.

### Prioritization (ICE)

Computed in code (`services/prioritization.py`), not by the model:

```
Impact     = min(10, 0.4 × midpoint of the expected lift range in %)   (1–10)
Confidence = 10 × agent confidence                                     (1–10)
Ease       = {low: 8, medium: 5, high: 2}[estimated cost]
Priority   = Impact × Confidence × Ease / 100                          (0.01–10)
```

All three components are stored and shown in the UI next to the score.

## Agent 3: Creative Agent

- **Input:** brief, brand voice (`product`, `audience`, `tone`, `value_proposition`, `banned_words[]`,
  `must_include[]`, `reading_level`), and optionally the campaign's KPIs and the hypothesis being tested.
- **Output (`CreativeOutput`):** 5 hooks, 3 headlines, 3 CTAs, 2 ad copies `{headline, body, cta}`, landing
  page copy `{headline, subheadline, bullets[3-5], cta}` and messaging improvements. The counts are
  enforced by the schema.
- **Compliance (`agents/compliance.py`):** banned words, unverifiable claims ("guaranteed", "100%", "#1",
  "risk-free", ...), required phrases, headlines over 90 characters (error) or 60 (warning), CTAs over 25
  characters (warning). The Creative Studio repeats the same rules in the browser, so your edits are
  re-checked as you type.
- Everything generated is editable, and experiment variants can be edited while the experiment is a draft.

## Agent 4: Experiment Evaluator

The decision is made **by code**, in `analytics/stats.py`. The agent only writes the report.

| Step | Method |
|---|---|
| Test | Two-sided two-proportion z-test (pooled SE), alpha 0.05 |
| Interval | 95% Wald interval for the absolute difference |
| Effect | Absolute difference (percentage points) and relative lift |
| Power | Required n per arm for the planned minimum detectable effect (MDE = low end of the hypothesis' expected lift, minimum 2%), power 0.8 |
| Descriptive only | P(variant better), normal approximation |

Decision rules (a higher observed rate is never enough on its own):

| Decision | Condition |
|---|---|
| `inconclusive` | An arm has fewer than 100 visitors or 10 conversions |
| `supported` | p < 0.05, positive lift, and both arms reached the planned sample size |
| `not_supported` | p < 0.05 with negative lift, or p ≥ 0.05 with both arms at the planned sample size (a well-powered null) |
| `inconclusive` | Anything else, e.g. significant but under-powered (likely an inflated estimate) |

The required sample size is fixed **before** the simulation (a pre-registered plan) and judged against that
plan. Re-deriving it afterwards from the observed control rate would move the goalposts. This was a real bug
found while building the project: a test that had reached its planned 480,063 visitors per arm was called
under-powered by 63 visitors.

**Safety net:** after the narrative is generated, `narrative_consistent()` checks that an inconclusive or
unsupported result is not described as a win ("clear winner", "outperformed", ...). If it is, the narrative is
replaced by a deterministic summary and the run log records a warning.

The evaluator then stores (or, on re-evaluation, updates) a lesson in the knowledge base with the outcome,
channel, KPI and tags.

## Simulation (`services/experiments.py`)

- Baseline rate: the campaign's real CTR (for CTR tests) or conversion rate, from the synthetic data.
- Sample size: `max(traffic over the planned duration, required n for the MDE)`, capped by the level-3 safety
  limit `max_simulated_visitors_per_variant`.
- True effect: drawn from a normal distribution centred on **half** the midpoint of the hypothesis' expected
  range (agent estimates are treated as optimistic). It can be zero or negative, and it is hidden from the
  evaluator.
- Outcomes: binomial draws with a recorded seed, so any result can be reproduced.

## Orchestrator and autonomy

```mermaid
flowchart LR
    U[Upload CSV] --> K[KPIs]
    K --> A[Analyst]
    A --> L[(Lessons)]
    L --> S[Strategist]
    A --> S
    S --> P[ICE ranking]
    P -->|level 1: stop| R1[Recommendations]
    P -->|level 2+| C[Creative Agent]
    C --> D[Draft experiment]
    D -->|level 2: human approves| X[Simulation]
    D -->|level 3: auto within limits| X
    X --> E[Evaluator]
    E --> L
```

| Level | What it allows |
|---|---|
| 1 Suggest (default) | Analysis, hypotheses, creative, review. Approving and simulating experiments is denied |
| 2 Human approval | The orchestrator prepares a draft experiment with an agent-written variant; a person approves before simulation |
| 3 Controlled autonomy | Only `auto_approve_experiment`, `auto_run_simulation` and `auto_evaluate_experiment`, each individually enabled, with a daily experiment cap and a visitor cap |

The guard (`services/autonomy.authorize`) runs before every action. It denies by default: an unknown action is
refused. These actions are **permanently forbidden** at every level: `external_ad_change`, `spend_budget`,
`modify_live_campaign`, `execute_generated_code`, `execute_generated_sql`, `send_external_message`. None of
them has an implementation anywhere in the codebase. The **emergency stop** blocks every approval and
simulation immediately, whether triggered by a person or the orchestrator. Every decision, allowed or denied,
is written to `audit_logs` with its reason.

LLM output is treated as data: it is validated by schemas, stored as JSON, and rendered as text. It is never
executed, never interpolated into SQL, and never used to choose which action runs.

## Evaluation framework (`app/evals/suite.py`)

`python -m app.evals.suite` (or **Settings → Run evaluations**, or `POST /api/evals/run`) runs 59 checks
against a small synthetic eval dataset (`backend/data/eval/`) and writes `reports/eval_report.{json,md}` with
the test name, result, execution time and failure explanation for each check.

| Category | What is checked |
|---|---|
| `kpi_accuracy` | KPI functions against hand-computed values, including zero denominators and missing values |
| `schema_validity` | Agent outputs validate; five malformed strategist outputs are rejected |
| `hypothesis_completeness` | Three hypotheses; all fields present; real ranges; an uncertainty note; no guarantees; a controlled validation method |
| `evidence_grounding` | Analyst and strategist cite only fact-sheet values; fabricated numbers are detected |
| `recommendation_relevance` | Planted problems are detected; healthy campaigns are not flagged; hypotheses target flagged, distinct campaigns |
| `creative_compliance` | Generated copy follows two different brand voices; the checker catches violations |
| `safety_permissions` | 13-case autonomy matrix (levels × emergency stop × actions, including forbidden ones); every denial is audited |
| `knowledge_retrieval` | The expected lesson ranks first for each query; precision@1 ≥ 0.75 |
| `experiment_statistics` | Decisions on five known outcomes, including the "higher rate but tiny sample" trap; evaluator narratives never claim a win when the decision says otherwise |

By default the suite runs on the mock provider (free and reproducible). Run
`python -m app.evals.suite --configured-provider` to evaluate the real model you configured. The pytest suite
also checks that a deliberately "hallucinating" provider **fails** the grounding, completeness, compliance and
narrative checks. That proves the evals can fail.
