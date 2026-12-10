# API reference

Interactive OpenAPI documentation is served by the backend at **http://localhost:8000/docs** (Swagger UI) and
**/redoc**. The raw schema is at `/openapi.json`. The table below is generated from that schema.

The frontend never calls the backend directly from the browser: it calls same-origin `/api/*`, and a Next.js
route handler forwards the request server-side to `BACKEND_URL`.

## Conventions

- **JSON everywhere**, except `POST /api/campaigns/upload` (multipart form, field `file`).
- **IDs** are UUIDs.
- **Pagination**: list endpoints accept `page` (from 1) and `page_size` and return
  `{"items": [...], "total": n, "page": p, "page_size": s}`.
- **Errors** always have the same envelope, with an HTTP status that matches the code:

```json
{"error": {"code": "permission_denied", "message": "Autonomy level 1 (Suggest) does not allow execution. ...",
            "details": {"action": "approve_experiment", "autonomy_level": 1, "emergency_stop": false}}}
```

| Status | `code` | When |
|---|---|---|
| 403 | `permission_denied` | The autonomy guard refused an action (level too low, emergency stop, daily limit, forbidden action) |
| 404 | `not_found` | Unknown resource |
| 409 | `conflict` | Invalid state transition (e.g. simulating an unapproved experiment) |
| 422 | `validation_error` | Invalid body, query or CSV content (row-level errors are listed in `details`) |
| 429 | `rate_limited` | Too many requests to an expensive endpoint (`details.retry_after_seconds`) |
| 502 | `agent_failure` | The LLM did not return schema-valid output after a retry (`details.run_id` points to the logged run) |
| 504 | `agent_timeout` | An agent exceeded `AGENT_TIMEOUT_SECONDS` |

Rate limiting (sliding window, per client IP and path, `RATE_LIMIT_PER_MINUTE`) applies to uploads, agent runs,
the pipeline, simulations, evaluations and the eval suite.

## Endpoints (38 operations)

| Area | Method | Path | Purpose |
|---|---|---|---|
| system | GET | /api/health | Liveness + database connectivity |
| system | GET | /api/settings/autonomy | Get Autonomy Settings |
| system | PUT | /api/settings/autonomy | Update Autonomy |
| system | POST | /api/settings/emergency-stop | Activate or release the emergency stop (halts all execution) |
| system | GET | /api/audit-logs | Execution audit log |
| system | POST | /api/evals/run | Run the agent evaluation suite (uses the mock provider unless use_configured_provider=true) |
| system | GET | /api/evals/latest | Most recent evaluation report |
| campaigns | POST | /api/campaigns/upload | Upload a campaign CSV (one row per campaign per day) |
| campaigns | GET | /api/campaigns | List campaigns with KPIs (filter, sort, paginate) |
| campaigns | GET | /api/campaigns/channels | Distinct channels |
| campaigns | GET | /api/campaigns/{campaign_id} | Campaign detail with daily KPIs |
| campaigns | DELETE | /api/campaigns/{campaign_id} | Delete a campaign and its metrics |
| analytics | GET | /api/analytics/overview | Portfolio totals, KPIs, channel comparison and daily trend |
| analytics | GET | /api/analytics/campaigns | Per-campaign KPI summaries and benchmarks |
| analytics | POST | /api/analytics/analyze | Deterministic analysis (no LLM): underperformers, anomalies, bottlenecks, trends |
| agents | GET | /api/agents | The four agents with status and last execution |
| agents | POST | /api/agents/analyze | Run the Campaign Analyst agent |
| agents | POST | /api/agents/hypothesize | Run the Growth Strategist (runs the analyst first if no analysis_run_id is given) |
| agents | POST | /api/agents/creative | Run the Creative agent |
| agents | POST | /api/agents/pipeline | Run the orchestrated growth loop according to the current autonomy level |
| agents | GET | /api/agents/runs | Agent execution history |
| agents | GET | /api/agents/runs/{run_id} | Agent run with full input, output and logs |
| hypotheses | GET | /api/hypotheses | Hypotheses ranked by ICE priority |
| hypotheses | GET | /api/hypotheses/prioritization | How priority scores are computed |
| hypotheses | GET | /api/hypotheses/{hypothesis_id} | Get Hypothesis |
| hypotheses | POST | /api/hypotheses/{hypothesis_id}/approve | Approve a hypothesis (optionally creating a draft experiment) |
| hypotheses | POST | /api/hypotheses/{hypothesis_id}/reject | Reject Hypothesis |
| experiments | POST | /api/experiments | Create a draft experiment |
| experiments | GET | /api/experiments | List Experiments |
| experiments | GET | /api/experiments/{experiment_id} | Get |
| experiments | PATCH | /api/experiments/{experiment_id}/variants/{variant_id} | Edit a variant's content (drafts only) |
| experiments | POST | /api/experiments/{experiment_id}/approve | Human approval (requires autonomy level >= 2 and no emergency stop) |
| experiments | POST | /api/experiments/{experiment_id}/cancel | Cancel |
| experiments | POST | /api/experiments/{experiment_id}/simulate | Run the experiment in simulation (approved experiments only) |
| experiments | POST | /api/experiments/{experiment_id}/evaluate | Statistical evaluation + Evaluator agent report; stores a lesson |
| knowledge | GET | /api/knowledge/lessons | List lessons (newest first) |
| knowledge | POST | /api/knowledge/lessons | Add a lesson manually |
| knowledge | GET | /api/knowledge/search | Relevance-ranked lesson search |

## Examples

```bash
# Upload a CSV
curl -F "file=@backend/data/sample_upload.csv" http://localhost:8000/api/campaigns/upload

# Run the analyst, then the strategist on that analysis
RUN=$(curl -s -X POST http://localhost:8000/api/agents/analyze -H 'content-type: application/json' -d '{}' | jq -r .run.id)
curl -s -X POST http://localhost:8000/api/agents/hypothesize -H 'content-type: application/json' \
     -d "{\"analysis_run_id\": \"$RUN\"}" | jq '.output.hypotheses[].title'

# Approve the top hypothesis (creates a draft experiment)
HID=$(curl -s http://localhost:8000/api/hypotheses | jq -r '.items[0].id')
EID=$(curl -s -X POST http://localhost:8000/api/hypotheses/$HID/approve | jq -r .experiment_id)

# Execution requires autonomy level 2 (human approval)
curl -s -X PUT http://localhost:8000/api/settings/autonomy -H 'content-type: application/json' -d '{"level": 2}'
curl -s -X POST http://localhost:8000/api/experiments/$EID/approve
curl -s -X POST http://localhost:8000/api/experiments/$EID/simulate -H 'content-type: application/json' -d '{"seed": 42}'
curl -s -X POST http://localhost:8000/api/experiments/$EID/evaluate | jq .evaluation.stats.decision

# Search the knowledge base
curl -s "http://localhost:8000/api/knowledge/search?q=landing+page&channel=youtube" | jq '.results[].title'
```

`backend/scripts/demo.py` runs the whole loop in one command.

## CSV upload format

One row per campaign per day. Header names are case-insensitive.

| Column | Required | Notes |
|---|---|---|
| `campaign_name` | yes* | *or `campaign_id`; text is stripped of spreadsheet-formula prefixes |
| `campaign_id` | no | External ID such as `CMP-001`; derived from the name if missing |
| `channel` | no | `google_search`, `meta`, `linkedin`, `tiktok`, `email`, `display`, `youtube` (aliases such as `facebook` are mapped), otherwise `other` |
| `objective` | no | Free text, default `conversions` |
| `date` | yes | Any unambiguous date format, e.g. `2026-11-30` |
| `impressions`, `clicks`, `leads`, `conversions` | yes | Non-negative integers; `clicks <= impressions` |
| `spend`, `revenue` | yes | Non-negative numbers; `$` and thousands separators are accepted |

Missing numeric cells are treated as 0 and reported as a warning. Invalid rows are rejected with their line
number; valid rows are still imported. Re-uploading the same campaign and date updates the existing row.
