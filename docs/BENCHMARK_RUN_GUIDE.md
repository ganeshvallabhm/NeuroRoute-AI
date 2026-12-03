# Benchmark Run Guide

## Preconditions

1. Start the backend and frontend with the commands below.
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

## Start and stop the application (Windows PowerShell)

From the repository root, open two terminals.

Backend terminal:

```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Frontend terminal:

```powershell
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173/`. To stop either development server, focus its
terminal and press **Ctrl+C**. These commands do not start a benchmark.

## Start the six-case smoke run in the website

1. Open `http://127.0.0.1:5173/`.
2. Select **Benchmark Lab** in the navigation and choose **Smoke · 6 cases**.
   The category breakdown should show one case in each of the six categories.
3. Set the logical-call budget, execution duration, per-call HTTP-attempt
   limit, case timeout, pacing, and adaptive routing preference as required.
   The HTTP-attempt control is an application request limit where the provider
   adapter supports it; external provider behavior remains best-effort.
4. Click **Run dry run**. This request does not call a model. Review estimated
   calls, maximum permitted calls, configured model slots, and unsupported
   cases. The observed local configuration estimated 16 logical calls for 18
   case/pipeline pairs and allowed at most 23; different model configuration
   can change those estimates.
5. To start a live run, click **Review benchmark start**, read the cost/quota
   warning, check the acknowledgement, then click **Start real benchmark**.
   This is the only UI action that starts inference and may send real provider
   requests. No benchmark was started during Checkpoint 3 verification.
6. Monitor the session status, progress, calls, attempts, elapsed time, and
   provider errors. Use **Cancel at safe boundary** to stop cooperatively.
   Eligible cancelled/resource-limited/recoverable sessions can be resumed;
   quota-exhausted sessions cannot. Export persisted data using **Export JSON**
   or **Export CSV** when results exist.

The UI never starts a run on page load. A dry-run estimate is not a measured
result; empty comparison charts remain empty until persisted results are
available.

## PowerShell alternative

There is no separate benchmark CLI executable. PowerShell can call the same
documented API. **The following POST starts a real smoke benchmark** and may
consume provider quota or incur cost; run it only after checking configuration
and obtaining the required approval:

```powershell
$base = "http://127.0.0.1:8000"
$payload = @{
  suite = "smoke"
  dataset_version = "1.0.0"
  max_model_calls = 23
  max_execution_seconds = 900
  case_timeout_seconds = 90
  max_provider_attempts = 2
  pacing_seconds = 1
  optimization_preference = "balanced"
} | ConvertTo-Json

$session = Invoke-RestMethod `
  -Method Post `
  -Uri "$base/api/v1/benchmarks/sessions" `
  -ContentType "application/json" `
  -Body $payload
$session.session_id

# Read progress; repeat this GET to monitor the same session.
Invoke-RestMethod -Uri "$base/api/v1/benchmarks/sessions/$($session.session_id)"
```

Run the provider-free dry-run endpoint first using the payload from the next
section. Do not repeatedly submit the start POST to check progress; use the
returned session ID.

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

In the website, select the session under **Previous benchmark sessions**, set a
sufficient model-call and execution-duration budget, then choose **Resume
session** when the button is available. If a run was cancelled, refresh or
reselect the session if necessary to load its terminal status. A quota-exhausted
session is not resumable; review provider quota/configuration and start a new
session only after a new dry run and explicit confirmation.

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

PowerShell example for an eligible cancelled/resource-limited/recoverable
session (replace the ID; this resumes the existing session and may send real
provider requests):

```powershell
$sessionId = "replace-with-session-id"
$resumePayload = @{
  max_model_calls = 40
  max_execution_seconds = 1200
} | ConvertTo-Json

Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/benchmarks/sessions/$sessionId/resume" `
  -ContentType "application/json" `
  -Body $resumePayload
```

## Exports

```http
GET /api/v1/benchmarks/sessions/{session_id}/export.json
GET /api/v1/benchmarks/sessions/{session_id}/export.csv
```

In the website, select a session with results and click **Export JSON** or
**Export CSV**. To download directly in PowerShell:

```powershell
$sessionId = "replace-with-session-id"
Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/v1/benchmarks/sessions/$sessionId/export.json" -OutFile ".\benchmark-$sessionId.json"
Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/v1/benchmarks/sessions/$sessionId/export.csv" -OutFile ".\benchmark-$sessionId.csv"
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
