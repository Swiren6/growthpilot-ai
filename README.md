# GrowthPilot AI

**An autonomous AI growth experimentation platform.** Four specialized AI agents work as a growth team:
they analyze campaign performance, propose testable growth hypotheses, write the creative for an experiment,
judge the results with real statistics, and store what they learned for the next round, with a human in the
loop and a hard safety boundary around every action.

> **Portfolio project.** All campaign data is synthetic and every experiment runs in simulation.
> GrowthPilot never connects to an ad account and never spends money. The UI labels synthetic data throughout.

![Overview dashboard](docs/screenshots/overview.png)

---

## The problem

Growth teams spend most of their time on the same loop: pull numbers, spot what is broken, argue about what to
try, write variants, run a test, decide whether it worked, and (too often) forget the lesson. LLMs can speed
up every step, but used naively they invent numbers, overstate expected impact, declare winners from noise,
and act without permission.

GrowthPilot shows how to put agents into that loop **safely**:

- **Code computes, models interpret.** KPIs, anomalies, funnel bottlenecks and experiment statistics are
  deterministic Python. Agents only explain numbers they are given.
- **Every claim is grounded.** Each number an agent cites is checked against the source fact sheet.
- **Uncertainty is explicit.** Impact is always a range with an uncertainty note, never a promise.
- **Statistics decide, not vibes.** A higher conversion rate alone never wins: significance *and* a
  pre-planned sample size are required.
- **Autonomy is earned.** Three autonomy levels, an allow-list, daily limits, an emergency stop and a full
  audit log.
- **The system learns.** Evaluated experiments become lessons that the strategist retrieves before its next
  proposal.

## Main features

| Area | What you can do |
|---|---|
| **Overview** | Portfolio KPIs (spend, impressions, clicks, leads, conversions, CTR, CPL, ROAS), spend vs revenue, conversion trend, channel comparison, campaign performance, and a live **growth loop** showing where the system stands |
| **Campaigns** | CSV upload with row-level validation, search, channel filter, sortable KPI table, side-by-side comparison of up to 4 campaigns, campaign detail with funnel and daily charts, delete |
| **AI Agent Center** | The four agents with status, last run and run counts; run the analyst and strategist; full execution history with input and output summaries, a timestamped log, prompt version, model and autonomy level |
| **Growth Hypotheses** | Three ranked hypotheses per run with ICE scores, expected-impact range, cost, primary KPI, evidence verified against the data, lessons considered, validation plan; approve (creates a draft experiment) or reject (stored as feedback) |
| **Experiment Hub** | Edit the variant, approve, simulate, then evaluate: lift, p-value, 95% CI chart, required sample size, power, decision and the evaluator's report |
| **Creative Studio** | Brief + configurable brand voice → 5 hooks, 3 headlines, 3 CTAs, 2 ad copies and landing page copy; everything editable, with live compliance checks and ad previews side by side |
| **Knowledge Center** | Successful approaches, failed hypotheses, inconclusive tests, insights, reviewer feedback and recommendations; relevance-ranked search; shows how often the strategist used each lesson |
| **Settings** | Autonomy level, emergency stop, level-3 limits, LLM provider status, the agent evaluation suite, and the audit log |

## Architecture

```mermaid
flowchart TB
    UI["Next.js dashboard"] --> Proxy["/api proxy (server-side)"] --> API["FastAPI"]
    API --> Analytics["Analytics engine<br/>(pandas, NumPy, SciPy)"]
    API --> Orch["AI orchestrator"]
    Orch --> Analyst["Campaign Analyst"]
    Orch --> Strategist["Growth Strategist"]
    Orch --> Creative["Creative Agent"]
    API --> Exp["Experiment management<br/>(simulation + statistics)"]
    Exp --> Evaluator["Experiment Evaluator"]
    Strategist <--> KB["Knowledge base"]
    Evaluator --> KB
    Orch & Exp --> Guard["Autonomy guard + audit log"]
    Analyst & Strategist & Creative & Evaluator --> LLM["Provider adapter<br/>Claude / OpenAI / Mock"]
    API & KB & Guard --> DB[("PostgreSQL")]
```

A modular monolith: one FastAPI service with separated modules (analytics, agents, services, API), one
Next.js app and PostgreSQL. More in [docs/architecture.md](docs/architecture.md) and
[docs/agent-design.md](docs/agent-design.md).

### The growth loop

1. Upload campaign data (or use the seeded synthetic dataset).
2. The analytics engine calculates KPIs, benchmarks, anomalies, bottlenecks and trends.
3. The **Campaign Analyst** writes a diagnosis grounded in those numbers.
4. Relevant **lessons** are retrieved from the knowledge base.
5. The **Growth Strategist** proposes three hypotheses, which are ranked by ICE in code.
6. A person reviews and approves one (level 2), or the orchestrator does within limits (level 3).
7. The **Creative Agent** writes the variant copy, which you can edit.
8. The experiment runs **in simulation** at a pre-planned sample size.
9. The **Experiment Evaluator** reports the statistical decision.
10. A **lesson** is stored.
11. The next strategist run retrieves it, so confidence goes down after failures and up after successes.

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS, Recharts 3, Lucide icons, IBM Plex Sans (self-hosted) |
| Backend | Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic |
| Database | PostgreSQL 16 (JSONB for agent outputs) |
| AI | Claude via the Anthropic SDK (forced tool call for structured output), optional OpenAI and OpenRouter adapters, deterministic mock provider, versioned prompt templates |
| Data | pandas, NumPy, SciPy |
| Testing | Pytest (+ coverage), Vitest + Testing Library, Playwright, a custom agent eval suite |
| Infrastructure | Docker, Docker Compose, GitHub Actions |

LangChain is intentionally not used: each agent is a prompt, a schema and one provider call, and a framework
would add dependencies without a concrete benefit (see [design decisions](docs/architecture.md#design-decisions)).

## The agents

| Agent | Reads | Returns | Guardrails |
|---|---|---|---|
| **Campaign Analyst** | Deterministic fact sheet | Diagnosis, observations, problems, opportunities, each with evidence | Every cited number is checked against the fact sheet |
| **Growth Strategist** | Analyst findings, fact sheet, retrieved lessons | Exactly 3 hypotheses: problem, evidence, change, impact *range*, cost, confidence, KPI, validation method | Schema-enforced ranges and uncertainty; guarantee language flagged; ICE computed in code |
| **Creative Agent** | Brief, brand voice, hypothesis | 5 hooks, 3 headlines, 3 CTAs, 2 ad copies, landing page copy | Banned words, unverifiable claims, required phrases, length limits |
| **Experiment Evaluator** | Results + z-test, CI and power analysis | Report, recommendation, lesson | Cannot override the statistical decision; contradictory narratives are replaced |

## Database

Tables: `campaigns`, `campaign_metrics`, `hypotheses`, `experiments`, `experiment_variants`,
`experiment_results`, `agent_runs`, `knowledge_base`, plus `audit_logs` and `autonomy_settings`. All tables
use UUID primary keys and timestamps, foreign keys, indexes and check constraints (for example
`clicks <= impressions` and a unique `(campaign_id, date)`). The schema is managed with Alembic. ER diagram:
[docs/architecture.md](docs/architecture.md#data-model).

## Getting started

### With Docker (recommended)

```bash
git clone https://github.com/<your-username>/growthpilot-ai.git
cd growthpilot-ai
cp .env.example .env          # optional: add an Anthropic, OpenAI or OpenRouter key
docker compose up --build
```

- Dashboard: http://localhost:3000
- API docs (Swagger): http://localhost:8000/docs

On start the backend waits for PostgreSQL, applies migrations and seeds the synthetic dataset (12 campaigns ×
45 days). Without an API key everything runs on the deterministic mock provider, and the header shows
"Model: mock".

Try the loop: **Overview → Run growth loop**, review on **Growth Hypotheses**, switch to **Level 2** in
**Settings**, then approve, simulate and evaluate in the **Experiment Hub**. Or run it in one command:

```bash
docker compose exec backend python scripts/demo.py
```

### Without Docker

Requirements: Python 3.12+, Node 22+, PostgreSQL 16.

```bash
# database
createdb growthpilot   # and a user growthpilot/growthpilot, or set DATABASE_URL

# backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql+psycopg://growthpilot:growthpilot@localhost:5432/growthpilot
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload --port 8000

# frontend (second terminal)
cd frontend
npm install
BACKEND_URL=http://localhost:8000 npm run dev
```

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `mock` | `mock`, `anthropic`, `openai` or `openrouter` (falls back to `mock` if the key is missing) |
| `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL` | – / `claude-sonnet-5-5` | Claude configuration |
| `OPENAI_API_KEY` / `OPENAI_MODEL` | – / `gpt-4o-mini` | Optional OpenAI configuration |
| `OPENROUTER_API_KEY` / `OPENROUTER_MODEL` | – / `anthropic/claude-sonnet-4.5` | Optional OpenRouter configuration (OpenAI-compatible API, any model it lists) |
| `DATABASE_URL` | local Postgres | SQLAlchemy URL (`postgresql+psycopg://...`) |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated allowed origins |
| `AGENT_TIMEOUT_SECONDS` | `60` | Hard timeout per agent run |
| `RATE_LIMIT_PER_MINUTE` | `30` | Per IP and path on expensive endpoints |
| `MAX_UPLOAD_MB` / `MAX_UPLOAD_ROWS` | `5` / `50000` | CSV limits |
| `DEFAULT_AUTONOMY_LEVEL` | `1` | Level for a fresh install |
| `SEED_ON_START` | `true` | Seed the synthetic data when the container starts |
| `BACKEND_URL` | `http://localhost:8000` | Frontend → backend (server-side only) |

API keys are read only by the backend (`SecretStr`), never logged, never returned by the API and never sent to
the browser. See [.env.example](.env.example).

## API

38 operations covering campaigns, analytics, agents, hypotheses, experiments, knowledge, settings, the audit
log and evals, all under `/api`. Interactive docs are at `/docs`; the full reference, error codes, CSV format
and curl examples are in [docs/api.md](docs/api.md).

## Screenshots

All screenshots are of the running application with the synthetic dataset and the mock provider.

| | |
|---|---|
| ![Hypotheses](docs/screenshots/hypotheses.png) Hypotheses with ICE scores and verified evidence | ![Experiment Hub](docs/screenshots/experiment-hub.png) Experiment evaluation with CI, power and decision |
| ![Agent run log](docs/screenshots/agent-run-logs.png) Agent run log: provider, prompt version, grounding | ![Creative Studio](docs/screenshots/creative-studio.png) Creative Studio with live compliance checks |
| ![Campaign comparison](docs/screenshots/campaigns-compare.png) Campaign table and comparison | ![Knowledge Center](docs/screenshots/knowledge-center.png) Knowledge Center |
| ![Settings](docs/screenshots/settings.png) Autonomy levels, emergency stop, evals, audit log | ![Mobile](docs/screenshots/mobile-overview.png) Responsive layout |

## Testing

| Suite | Command | What it covers |
|---|---|---|
| Backend (62 tests, 93% coverage) | `cd backend && pytest --cov=app` | KPI formulas and edge cases, statistics against SciPy references, CSV validation and injection, analytics signal detection, providers and retries, timeouts, every API endpoint, autonomy gates, the orchestrator at all three levels, and an end-to-end growth loop over HTTP that checks the next strategist run retrieves the new lesson |
| Agent evals (59 checks) | `cd backend && python -m app.evals.suite` | The 8 evaluation categories plus experiment statistics → `reports/eval_report.md` ([latest run](docs/eval-report.md)) |
| Frontend (18 tests) | `cd frontend && npm test` | Formatters, UI primitives, growth loop, CI chart, impact range, client-side compliance rules, API client error handling |
| Browser E2E (4 tests) | `cd frontend && npx playwright test` (stack running) | Every page renders; analyze → hypothesize → blocked at level 1 → level 2 → edit variant → approve → simulate → evaluate → lesson; creative compliance; upload, filter, compare, delete |
| Type checks and lint | `npm run typecheck`, `ruff check app tests scripts` | |

Backend tests run against a real PostgreSQL database (`TEST_DATABASE_URL`, default
`postgresql+psycopg://growthpilot:growthpilot@localhost:5432/growthpilot_test`).

GitHub Actions ([ci.yml](.github/workflows/ci.yml)) runs lint, the backend tests with a Postgres service, the
eval suite, frontend typecheck, tests and build, and then `docker compose up --build` with the Playwright suite
against the real stack.

## Why this demonstrates AI-native engineering

- **LLMs inside a deterministic shell.** The model never computes a KPI, never decides an experiment and never
  chooses an action. It interprets and writes, inside schemas, while code does the rest.
- **Structured outputs as contracts.** Pydantic schemas (forced tool calls on Claude) with validation
  feedback and a retry; invalid output is never stored.
- **Evals as a first-class artifact.** A reproducible suite with ground-truth data, negative cases and a
  deliberately hallucinating provider that the suite must catch.
- **Grounding over trust.** Every cited number is traced back to the data.
- **Graduated autonomy.** Suggest → approve → controlled autonomy, with deny-by-default permissions, limits,
  an emergency stop and an audit trail.
- **Provider-agnostic.** Swap Claude, OpenAI or the mock with one environment variable; the product and its
  tests work without any key.
- **Observability.** Every agent run records provider, model, prompt version, input, output, timing and a
  step log.
- **Feedback loops.** Outcomes and reviewer feedback become retrievable knowledge that changes future
  recommendations.

## Known limitations

- **Synthetic data and simulated execution only.** Results illustrate the method, not real performance.
- **No authentication or multi-tenancy.** The app is single-user; add auth before exposing it publicly.
- **The mock provider is rule-based.** It demonstrates the workflow and makes tests reproducible; the quality
  of real reasoning depends on the configured model, so run the eval suite with `--configured-provider`.
- **Lexical retrieval.** Lesson search is keyword-based with channel and KPI boosts; it can miss paraphrases.
- **The strategist may re-propose a tested idea** (with lower confidence after a failure) rather than always
  excluding it.
- **In-process rate limiting and agent timeouts.** A timed-out provider call is abandoned, not cancelled, and
  limits are per instance.
- **Single-metric, two-arm tests.** No sequential testing, multi-arm tests or guardrail metrics.

## Future improvements

- Embedding-based retrieval with pgvector, plus deduplication of already-tested hypotheses
- Authentication, roles and per-workspace data
- Background job queue (for example Arq or Celery) for long agent runs, with streaming progress
- Sequential testing and CUPED variance reduction; multi-arm and Bayesian evaluation
- Read-only connectors for real ad-platform reporting, still with simulated execution
- LLM-as-judge evals for copy quality alongside the rule-based checks, and tracking of eval scores over time
- OpenTelemetry traces and token-cost tracking per agent run

## Project structure

```
growthpilot-ai/
├── backend/
│   ├── app/
│   │   ├── agents/        # 4 agents, runtime, providers (llm/), grounding, compliance
│   │   ├── analytics/     # KPIs, analytics engine, experiment statistics
│   │   ├── api/           # FastAPI routers
│   │   ├── core/          # config, logging, errors, rate limiting
│   │   ├── database/      # engine, session, base
│   │   ├── evals/         # agent evaluation suite
│   │   ├── models/        # SQLAlchemy models
│   │   ├── prompts/       # versioned prompt templates
│   │   ├── schemas/       # API + agent output schemas
│   │   ├── services/      # ingestion, orchestrator, experiments, knowledge, autonomy, prioritization
│   │   ├── seed.py
│   │   └── main.py
│   ├── alembic/           # migrations
│   ├── data/              # synthetic CSVs + eval dataset
│   ├── scripts/           # data generators, demo walkthrough
│   └── tests/
├── frontend/
│   ├── app/               # routes + /api proxy
│   ├── components/  dashboard/  hooks/  lib/  types/
│   ├── tests/             # Vitest
│   └── e2e/               # Playwright
├── infrastructure/docker/ # Dockerfiles + entrypoint
├── docs/                  # architecture, API, agent design, eval report, screenshots
├── .github/workflows/ci.yml
├── docker-compose.yml
├── Makefile
└── .env.example
```

## License

MIT. A portfolio and educational project; the campaign data is fictional.
