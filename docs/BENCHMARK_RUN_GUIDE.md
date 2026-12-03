# Benchmark Run Guide

## Preconditions

1. Start the backend from the repository root using the documented Windows
   command in `README.md`.
2. Configure the lightweight, advanced, and (if vision should run) vision
   model slots in `.env`. No credentials are required for listing datasets or
   dry runs.
3. `NEUROROUTE_BENCHMARK_DATABASE_URL` defaults to
   `sqlite:///./neuroroute_benchmarks.db`. Keep it distinct from
   `NEUROROUTE_DATABASE_URL`; the benchmark store contains its own sessions,
   result records, and synthetic source documents.
4. Review the pipeline/model configuration returned by dry-run before
   explicitly starting any provider-backed benchmark. Provider requests may
   incur external cost or consume quota.

## Dataset discovery and dry run

```http
GET /api/v1/benchmarks/datasets
```

Returns suite IDs, versions, counts, and category counts without answer keys.

```http
POST /api/v1/benchmarks/dry-run
Content-Type: application/json

{
  "suite": "smoke",
  "dataset_version": "1.0.0",
  "max_model_calls": 23,
  "max_execution_seconds": 900,
  "case_timeout_seconds": 90,
  "max_provider_attempts": 2,
  "pacing_seconds": 0,
  "optimization_preference": "balanced"
}
```

Dry-run makes no provider requests. It returns the case/pipeline pair count,
per-pipeline estimates, unsupported cases, model provider/ID and configured
status where applicable, estimated logical calls, configured maximum permitted
calls, and the limits that will be enforced. Estimates are not guarantees or
measured results. With the test configuration that has a vision slot configured,
the six-case smoke suite plans 18 pairs and estimates 16 logical calls; a
request with `max_model_calls: 23` permits at most 23. If vision is
unconfigured, the adaptive vision case is unsupported and the estimate changes.

## Starting and monitoring a run

Starting is an explicit action and may make real provider requests:

```http
POST /api/v1/benchmarks/sessions
Content-Type: application/json

{
  "suite": "smoke",
  "dataset_version": "1.0.0",
  "max_model_calls": 23,
  "max_execution_seconds": 900,
  "case_timeout_seconds": 90,
  "max_provider_attempts": 2,
  "pacing_seconds": 1,
  "optimization_preference": "balanced"
}
```

The API responds `202 Accepted` with a unique `session_id`. A benchmark runs
sequentially in deterministic case and pipeline order.

```http
GET /api/v1/benchmarks/sessions/{session_id}
GET /api/v1/benchmarks/sessions/{session_id}/results
GET /api/v1/benchmarks/sessions?limit=20&offset=0
```

The session response is also the progress endpoint. It includes status,
completed/total pairs, immutable model configuration, the dry-run estimate,
the allowed call cap, and incrementally refreshed aggregates. Results are
persisted after each pair. A request to
`POST /api/v1/benchmarks/sessions/{session_id}/cancel` asks the runner to stop
at the next safe pair boundary.

## Resume

Only cancelled, resource-limited, or recoverable failed sessions may resume.
Quota-exhausted sessions cannot resume. Completed pairs are not rerun.

```http
POST /api/v1/benchmarks/sessions/{session_id}/resume
Content-Type: application/json

{
  "max_model_calls": 40,
  "max_execution_seconds": 1200
}
```

The limits are session-wide cumulative limits; a new model-call cap cannot be
lower than calls already consumed or conservatively reserved. Omitted values
keep the existing limit. A process-interrupted active pair is recorded with
unknown actual use and is not automatically repeated.

## Exports

```http
GET /api/v1/benchmarks/sessions/{session_id}/export.json
GET /api/v1/benchmarks/sessions/{session_id}/export.csv
```

Exports contain persisted results and evaluation metadata. Missing provider
metrics remain null/blank; dry-run estimates are explicitly distinguished
from measurements. The JSON export includes answers; do not treat it as a
credential store or publish it without reviewing its contents.

## Lifecycle and limits

- Invalid dataset versions and configuration fields are rejected (`422`).
- A concurrently active benchmark or disallowed lifecycle transition returns
  `409`; an unknown session returns `404`.
- The per-session logical model-call cap, execution deadline, per-pair timeout,
  maximum provider attempts, and cooperative cancellation are application
  limits. External provider quota, billing, processing after client timeout,
  and network behavior are not enforceable by NeuroRoute.
- HTTP 429 is not retried; the session stops as `quota_exhausted`.
- The API process must remain running during execution. SQLite persists
  results across process restarts, but runner coordination is single-process;
  multiple API workers are not supported or verified.
- Automated tests use mocked providers and temporary databases. Their
  measurements are not actual benchmark results. Do not start a live run until
  provider configuration, quota, and cost exposure have been reviewed.
