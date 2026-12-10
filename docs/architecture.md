# Architecture

GrowthPilot AI is a **modular monolith**: one FastAPI service with clearly separated modules, one Next.js
frontend and one PostgreSQL database. Each module has a single responsibility and talks to the others through
plain Python interfaces, so any of them could be extracted into its own service later.

```mermaid
flowchart TB
    subgraph Browser
        UI["Next.js dashboard<br/>(8 pages, React, Tailwind, Recharts)"]
    end
    subgraph Frontend["Frontend container"]
        Proxy["/api/* route handler<br/>(server-side proxy, holds BACKEND_URL)"]
    end
    subgraph Backend["Backend container (FastAPI)"]
        API["API routers<br/>validation, errors, rate limits, logging"]
        Analytics["Analytics engine<br/>pandas / NumPy / SciPy"]
        Orch["Orchestrator"]
        Guard["Autonomy guard<br/>+ audit log"]
        subgraph Agents
            A1["Campaign Analyst"]
            A2["Growth Strategist"]
            A3["Creative Agent"]
            A4["Experiment Evaluator"]
        end
        Providers["LLM provider adapters<br/>Anthropic / OpenAI / Mock"]
        Exp["Experiment service<br/>simulation + statistics"]
        KB["Knowledge base<br/>lesson retrieval"]
        Evals["Evaluation suite"]
    end
    DB[("PostgreSQL")]
    LLM(["Claude API / OpenAI API<br/>(optional)"])

    UI --> Proxy --> API
    API --> Orch & Analytics & Exp & KB & Guard
    Orch --> A1 & A2 & A3
    Exp --> A4
    A1 --> Analytics
    A2 --> KB
    A1 & A2 & A3 & A4 --> Providers
    Providers -.->|only with API key| LLM
    Orch & Exp --> Guard
    API & Guard & KB & Exp & Agents --> DB
    Evals --> Agents & Analytics & Guard & KB
```

## Request path

1. The browser only ever calls its own origin (`/api/...`). The Next.js route handler forwards the request to
   the backend server-side, so the backend URL, and any API keys, never reach the browser. It also avoids CORS
   in production. CORS is still configured on the backend for local development.
2. FastAPI validates input with Pydantic, applies rate limits to expensive routes, and turns every error into
   the shared envelope (`app/core/errors.py`).
3. Services do the work; SQLAlchemy ORM is the only path to the database (no raw SQL built from user or LLM
   input).

## Backend modules (`backend/app`)

| Module | Responsibility |
|---|---|
| `core/` | Settings (environment variables, secrets as `SecretStr`), logging, error envelope, rate limiter |
| `database/` | Engine, session, declarative base with UUID keys, timestamps and constraint naming |
| `models/` | SQLAlchemy models (see the data model below) |
| `schemas/` | Pydantic models: API contracts (`api.py`) and agent output contracts (`agents.py`) |
| `analytics/` | `kpis.py` (KPI formulas), `engine.py` (aggregation, benchmarks, signal detection), `stats.py` (experiment statistics) |
| `agents/` | The four agents, the shared runtime (`base.py`), LLM providers (`llm/`), evidence grounding and compliance checks |
| `prompts/` | Versioned Markdown prompt templates and their loader |
| `services/` | Ingestion, prioritization, knowledge base, autonomy guard, experiment lifecycle, orchestrator |
| `api/` | HTTP routers |
| `evals/` | The agent evaluation suite and report writer |

## Data model

```mermaid
erDiagram
    campaigns ||--o{ campaign_metrics : "has daily"
    campaigns ||--o{ hypotheses : "targeted by"
    agent_runs ||--o{ hypotheses : "produced"
    hypotheses ||--o{ experiments : "tested by"
    campaigns ||--o{ experiments : "runs on"
    experiments ||--|{ experiment_variants : "has"
    experiments ||--o{ experiment_results : "has"
    experiment_variants ||--o{ experiment_results : "measured in"
    experiments ||--o{ knowledge_base : "teaches"
    hypotheses ||--o{ knowledge_base : "feedback on"

    campaigns { uuid id PK  string external_id UK  string channel  bool is_synthetic }
    campaign_metrics { uuid id PK  uuid campaign_id FK  date date  int impressions  int clicks  numeric spend  int leads  int conversions  numeric revenue }
    hypotheses { uuid id PK  jsonb evidence  jsonb expected_impact  float confidence  float priority_score  string status }
    experiments { uuid id PK  string status  jsonb simulation_config  jsonb evaluation }
    experiment_variants { uuid id PK  bool is_control  jsonb content }
    experiment_results { uuid id PK  int visitors  int conversions  int simulation_seed }
    agent_runs { uuid id PK  string agent_name  string provider  string prompt_version  jsonb input  jsonb output  jsonb logs }
    knowledge_base { uuid id PK  string lesson_type  jsonb tags  string channel  string kpi  int times_retrieved }
    audit_logs { uuid id PK  string actor  string action  string outcome  jsonb details }
    autonomy_settings { uuid id PK  int level  bool emergency_stop  jsonb allowed_auto_actions  jsonb brand_voice }
```

Every table has a UUID primary key and `created_at` / `updated_at`. Integrity is enforced in the database as
well as in code: a unique `(campaign_id, date)`, non-negative counters and money, `clicks <= impressions`,
`conversions <= visitors`, `0 <= confidence <= 1`, and foreign keys with `CASCADE` or `SET NULL` as
appropriate. Agent outputs, evidence, evaluations and settings are stored as JSONB. The schema is created by
the Alembic migration `0001_initial_schema`.

Beyond the eight required tables there are two more: `audit_logs` records every allowed, denied and executed
action, and `autonomy_settings` holds the single row of autonomy configuration. No `users` table exists,
because authentication is out of scope (see the README's limitations).

## Frontend (`frontend/`)

| Folder | Contents |
|---|---|
| `app/` | App Router routes (thin wrappers) and the `/api/[...path]` proxy |
| `dashboard/` | One feature module per page (overview, campaigns, agents, hypotheses, experiments, creative, knowledge, settings) |
| `components/` | Shell (navigation, autonomy indicator), UI primitives, chart wrappers |
| `hooks/` | `useApi` (loading / error / reload) and `useAction` (mutations with pending and error state) |
| `lib/` | Typed API client, formatters |
| `types/` | TypeScript types mirroring the API |

Design tokens live in `tailwind.config.ts`. Violet (`agent`) is reserved for content written by an AI agent,
and blue (`signal`) marks measured data and primary actions, so you can always tell which is which.

## Deployment

`docker compose up --build` starts three containers:

| Service | Image | Notes |
|---|---|---|
| `db` | `postgres:16-alpine` | Named volume `pgdata`, `pg_isready` health check |
| `backend` | `python:3.12-slim` | Entrypoint waits for the DB, runs `alembic upgrade head`, seeds the synthetic data (idempotent), starts Uvicorn as a non-root user; health check on `/api/health` |
| `frontend` | `node:22-alpine` | Next.js standalone build as a non-root user; starts after the backend is healthy |

## Design decisions

| Decision | Why |
|---|---|
| Modular monolith instead of microservices | One deployable unit is simpler to run and to review; module boundaries keep it splittable |
| KPIs and statistics in deterministic Python, never in the LLM | Reproducible, testable and correct; the LLM only interprets numbers it is given |
| Structured output via a forced tool call (Claude) or a JSON response format (OpenAI), validated by Pydantic, with one retry carrying the validation errors | Invalid output is never stored or acted on |
| Mock provider that builds responses from the same structured context | The whole product works and is testable without an API key, and is labelled `mock` everywhere |
| No LangChain | Each agent is a prompt, a schema and a provider call; a framework would add dependencies without a concrete benefit here. The provider interface is small enough to swap in later |
| Lexical (BM25-style) lesson retrieval instead of embeddings | Deterministic, no extra model or extension, easy to evaluate; pgvector is listed as a future improvement |
| In-memory rate limiter | Enough for a single instance; Redis would be needed for horizontal scaling |
| Server-side proxy in Next.js | Keeps the backend URL and secrets off the client and avoids CORS |
| Experiment sample size fixed before simulation | Judging power against a pre-registered plan (instead of re-deriving it from observed data) avoids moving the goalposts |
