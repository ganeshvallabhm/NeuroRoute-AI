# Upgraded Evaluation Methodology (`neuroroute-upgraded-v2`)

This methodology supplements—without altering—the frozen `v1.0.0` `smoke` (6-case) and `full` (20-case) datasets and the three historical live benchmark evidence sessions archived in `docs/benchmark_evidence/`.

---

## 1. Design Principles

1. **Preservation of Historical Evidence (`v1.0.0`)**:
   - `backend/benchmarks/v1/smoke.json`, `full.json`, `GET /api/v1/benchmarks/datasets`, and `neuroroute_benchmarks.db` remain unmodified so historical benchmark numbers stay 100% reproducible.
2. **Broader Real-World Failure & Offload Coverage (`upgraded_v2`)**:
   - Stored separately at `backend/benchmarks/v2/upgraded_v2.json` with self-contained document/image assets under `backend/benchmarks/v2/assets/`.
   - Covers **22 objectively gradable cases** across **11 distinct categories** (`>= 2` cases per category):
     1. `deterministic_symbolic_math` (e.g. `247 * 36`, `(125 + 375) * 4`)
     2. `deterministic_nl_arithmetic` (e.g. `Divide 144 by 12`, `What is 15 percent of 2400?`)
     3. `simple_factual_qa` (clean factual knowledge lookups)
     4. `document_grounded_qa` (citations + text answers verified against local docs)
     5. `missing_evidence_abstention` (honest `Insufficient evidence` abstention when local docs omit requested facts)
     6. `compound_multitool_reasoning` (retrieval + calculation + required phrase verification)
     7. `strict_json_output` (exact raw JSON parsing without markdown code fences)
     8. `truncation_recovery_budget` (multi-point technical comparison tested under bounded output & `MAX_TOKENS` recovery)
     9. `vision_image_analysis` (`red_triangle.png`, `blue_circle.png`)
     10. `error_budget_exhaustion` (`max_model_calls = 0` bounded termination verification)
     11. `ambiguous_prompt_rejection` (`What is the difference between 10 and 25?`, `$50 per seat, 3 seats: total cost?` — verifies deterministic offload refuses ambiguous/unit-rate prompts cleanly)
3. **Zero Silent Failures & Provider-Free Dry Run**:
   - `GET /api/v1/benchmarks/v2/dataset` returns metadata without answer keys.
   - `POST /api/v1/benchmarks/v2/dry-run` computes exact call budgets for `fixed_lightweight`, `fixed_advanced`, and `adaptive` pipelines with **zero external provider API calls** (`no_provider_requests_made: true`).

---

## 2. All 11 Reported Evaluation Metrics (`UpgradedBenchmarkMetrics`)

| Metric | Definition & Honest Accounting Rule |
| --- | --- |
| `overall_pass_rate` | Fraction of cases meeting objective category grading (`0.0`–`1.0`); failed/incomplete executions never score as passing except intended `budget_exhausted` tests |
| `category_accuracy` | Exact pass rate broken down by each of the 11 categories |
| `model_calls` & `model_calls_saved_vs_advanced` | Actual logical model calls made vs `fixed_advanced` call baseline (explicitly `None` if unmeasured) |
| `deterministic_offload_rate` | Fraction of offload-eligible cases (`symbolic` + `nl_arithmetic`) executed via `tool.calculator` with `0` LLM calls |
| `false_offload_rate` | Fraction of non-offload/ambiguous cases falsely routed solely to deterministic shortcut |
| `false_negative_offload_rate` | Fraction of legitimate deterministic arithmetic cases that failed to offload |
| `truncation_occurrence_rate` | Fraction of cases that experienced `MAX_TOKENS` / `LENGTH` truncation during initial or intermediate execution |
| `truncation_recovery_success_rate` | Fraction of truncated runs that successfully recovered within `max_escalations` bounds |
| `mean_latency_ms` / `median_latency_ms` / `p95_latency_ms` | Measured latency distribution over available timing observations |
| `prompt_tokens` / `completion_tokens` / `thinking_tokens` / `total_tokens` | Exact provider-reported token sums (`None` when provider omits usage; never fabricated) |
| `cost_coverage`, `unsupported_count`, `outage_count` | Honest priced-call coverage fraction and explicit counts of skipped unsupported modalities vs endpoint outages |

---

## 3. Honest Trade-Offs

- **Where Adaptive Wins**: Offloads both symbolic and unambiguous NL arithmetic (`0` LLM calls, instant local latency), abstains rather than hallucinating on missing document evidence, supports vision inputs omitted by text-only fixed baselines, recovers from `MAX_TOKENS` thinking-budget starvation via `adapt_budget_for_truncation()`, and preserves partial budget bounds cleanly.
- **Where Fixed Pipelines Win / Adaptive Trade-Offs**: When truncation occurs initially on reasoning prompts, bounded recovery requires a second escalated model call (`2` calls vs `1` on a pre-overprovisioned fixed model). Multi-stage retrieval + verifier workflows on `reliability` also incur higher median latency on complex tasks than a single unverified pass.
