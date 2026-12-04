# NeuroRoute Benchmark Methodology

## Purpose and status

The benchmark subsystem compares three sequential pipelines against the same
versioned, synthetic evaluation cases:

1. `fixed_lightweight`: one configured lightweight adapter call for text cases.
2. `fixed_advanced`: one configured advanced adapter call for text cases.
3. `adaptive`: the actual NeuroRoute adaptive inference orchestrator.

The checked-in `neuroroute-evaluation` full suite contains 20 cases and the
`neuroroute-smoke` suite contains six cases. Both are version `1.0.0`. The
corpus and images are original local test assets. The smoke suite has one case
for each category: arithmetic, factual, document, compound, JSON, and vision.

No live comparative benchmark has been run as part of Checkpoint 2. Automated
pipeline tests use mocked provider transports; their outputs and timings are
test evidence only and must not be reported as benchmark measurements.

## Pipeline fairness and execution order

- Every suite case is presented to all three pipelines in manifest order, with
  pipeline order `fixed_lightweight`, `fixed_advanced`, then `adaptive`.
- The fixed text pipelines receive the case query and full text of every
  referenced synthetic document in their prompt. NeuroRoute receives the same
  document collection through its isolated lexical retrieval store.
- Fixed pipelines do not receive a separate verifier or escalation pass.
  Adaptive inference uses the existing planner, retrieval, deterministic
  components, verification, and bounded escalation as configured by NeuroRoute.
  No routing rules are changed to optimize benchmark outcomes.
- The configured provider and model ID for each model slot are recorded in the
  session. The fixed pipelines use their named slots; adaptive results record
  the model slots that actually completed.
- The fixed text pipelines do not support vision. Their vision results are
  explicitly `unsupported`. Adaptive vision is also marked unsupported if its
  configured vision slot is unavailable; no substitute model is selected.
- Source ingestion and all case/pipeline results use the benchmark-specific
  SQLite store, separate from application documents and inference history.
- Preferences are frozen in the session configuration. The benchmark runtime
  has an isolated optimizer and does not create user feedback or alter
  production routing feedback.

## Grading

The offline grader is deterministic and does not ask a model to judge answers:

- Arithmetic: a numeric value in the answer is normalized for commas and
  compared as a decimal to the expected value.
- Factual and vision: one of the case's accepted phrases must match as a
  normalized word sequence.
- Document: an accepted answer must match, and each required evidence phrase
  must exist in the referenced local source text.
- Compound: the expected numeric value and each required answer phrase must
  match, and the required evidence phrases must exist in the source text.
- JSON: the answer must parse as JSON and equal the expected structure.
- Any non-completed execution or missing answer fails grading.

Document evidence checks validate the evaluation corpus and accepted answer;
they do not score citation formatting or independently prove that a model
consulted a particular passage.

## Measurements and aggregation

- Per-pair latency is measured with a monotonic clock around pipeline execution.
  Adaptive latency includes the actual orchestrator call, including planning,
  retrieval, verification, and escalation. Session duration also includes
  benchmark setup, pacing, and resumed execution time.
- Logical model calls are distinct from HTTP attempts. HTTP attempts are
  reported from the adapter guard where known; interrupted calls remain
  unknown. Provider-side billing or processing outside the client cannot be
  independently verified.
- Token counts and cost values come from adapter/provider usage and the
  configured cost resolver. Missing provider usage remains `null` and preserves
  `total_tokens = null` at the aggregate level. Completed zero-call
  deterministic executions contribute `0` confirmed provider tokens
  (`zero_call_token_cases`), while unsupported baseline modalities are accounted
  separately as `not_applicable_token_cases`. Failed model calls and unknown-cost
  calls never count as priced calls in cost coverage; deterministic zero-call
  cases are marked `not_applicable`, and configured `free_tier` billing
  assumptions are explicitly distinguished from independently verified or priced
  billing. Cost coverage is the priced-call fraction when logical call counts
  are known, and is `null` when the fraction cannot be established.
- Provider-aware failure handling separates DNS/network outages
  (`unreachable`), authentication errors (`auth_error`), and rate limits
  (`rate_limited`) on a `(provider, base_url)` endpoint from single-model
  server/transient failures (`500`/`502`/`503`/`504`/`timeout`/`404`). Adaptive
  escalation blocks wasted retries against the same failing provider endpoint
  while permitting fallback to an already configured independent healthy
  provider when policy and budget allow, and preserves deterministic tools
  offline.
- A session status of `completed` means all scheduled pairs finished and were
  persisted, not that provider model calls succeeded. Direct three-pipeline
  comparisons use only cases supported across all three pipelines; adaptive
  vision execution is reported separately when fixed baselines are
  `unsupported`. Failed-request latencies are never mixed into completed-case
  median or P95 latency statistics.
- Per-pipeline accuracy is correct graded cases divided by all persisted cases;
  unsupported and failed cases cannot score correct. Completion rate counts
  completed cases. Median and nearest-rank P95 latency use completed cases with
  measured latency. Metric coverage counts are included in aggregates.
- The dry-run estimate is a planning estimate scaled by optimization
  preference (`speed`, `cost_efficiency`, `balanced`, `reliability`), not a
  measured result. Fixed pipelines estimate one logical call per configured
  text case. Adaptive estimates initial calls by category and preference;
  verification and escalation may increase actual calls. This estimate makes no
  provider request.

## Dataset overlap and held-out evaluation discipline

Five of the six `neuroroute-smoke` (`v1.0.0`) prompts (`smoke-arithmetic`,
`smoke-factual`, `smoke-document`, `smoke-compound`, `smoke-vision`) appear
verbatim in `neuroroute-evaluation` (`v1.0.0`, matching `arith-001`, `fact-001`,
`doc-001`, `comp-001`, `vision-001`, and sharing the `vision-002` prompt with a
different image `blue_circle.png`), while `json-001` shares the `smoke-json`
target structure with revised phrasing. The remaining 13 full-suite cases
(`arith-002..005`, `fact-002..004`, `doc-002..004`, `comp-002..003`, `json-002`)
plus the `blue_circle.png` image in `vision-002` constitute the genuinely unseen
held-out cohort and should be reported alongside full 20-case aggregates in any
subsequent evaluation.

## Resource and recovery rules

The runner is sequential and persists each case/pipeline result immediately.
Configuration limits include logical model calls (1–500), total execution
duration, per-pair timeout, provider attempts (1–4), and pacing. The application
enforces its logical-call reservations, async timeouts, retry count, and
sequential execution. Provider-side quota, latency, billing, and work after a
client timeout are best-effort observations and cannot be guaranteed by this
application.

HTTP 429 is not retried. A quota-exhausted session is terminal and cannot be
resumed automatically. Cancellation is cooperative and takes effect at a
case/pipeline boundary; an in-flight call may continue until its configured
timeout. Resume skips every persisted case/pipeline pair. If a process ends
with a pair active, its result is persisted as interrupted with unknown actual
calls and its reserved call budget is conservatively counted; that pair is not
silently reissued.

Session exclusion and background execution are designed for a single API
process. Multi-worker coordination is not provided or verified.
