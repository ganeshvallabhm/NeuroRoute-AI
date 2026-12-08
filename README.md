# NeuroRoute AI

**Smarter routing. Less computation.**  
**Problem Statement (`SNH-AI-02`)**: *Self-Optimizing AI Inference Architecture* · SpectoV National Hackathon 2026

NeuroRoute AI is an adaptive AI inference control plane that dynamically constructs, validates, and executes Directed Acyclic Graphs (DAGs) of deterministic local tools, lexical document retrievers, vision validators, task-aware verifiers, and provider-independent LLMs—avoiding redundant model calls while enforcing atomic compute budgets and failure-aware recovery.

---

## Problem & Proposed Solution

Conventional LLM integrations route every request—simple math (`"What is 15 percent of 2400?"`), factual lookups, document Q&A, strict JSON formatting, images, and multi-step reasoning—through a single static model endpoint. That creates an unnecessary cost, quota, and reliability dilemma: trivial/deterministic prompts waste latency and hidden reasoning tokens on large models, while strict formatting or document-grounded prompts sent to lightweight models fail silently without grounding or verification.

NeuroRoute AI inserts an observable, budget-enforced control plane in front of heterogeneous providers:

```text
Input (Query / Optional PDF|TXT Docs / Optional PNG|JPEG / Budget Caps)
  │
  ▼
[1] Heuristic Complexity & Modality Estimator (estimator.py)
  │  Classifies task types, complexity band, NL/symbolic math, modality & verification rules
  │  (deterministic heuristic_rules_v1 — not a trained ML or RL model)
  ▼
[2] Dynamic DAG Planner & Pre-Execution Validator (dag.py)
  │  Compiles task/preference topology, calibrates thinking-aware output budgets,
  │  and validates acyclicity (Kahn's topological sort), allowlists, depth & $node.field contracts
  ▼
[3] Async Budgeted DAG Executor (executor.py, budget.py)
  │  Runs independent tool branches concurrently (asyncio.gather), reserves calls atomically,
  │  and reuses completed tool outputs cleanly across retries
  ▼
[4] Task-Aware Verifier & Heuristic Confidence Check (verification.py, confidence.py)
  │  Prefers deterministic AST math / JSON / lexical grounding checks before LLM verifiers;
  │  reports explicitly uncalibrated heuristic confidence (is_heuristic=True)
  ▼
[5] Failure-Aware Escalation & Termination Controller (stopping.py, orchestrator.py)
     Applies 10-category FAILURE_RECOVERY_MATRIX (halts immediately on terminal errors,
     adapts token/effort/critique strategies without duplicate fingerprints, enforces bounds)
```

---

## Core Technical Innovations

1. **Dynamic DAG Execution Across 9 Allowlisted Components**: Plans and pre-validates multi-node topologies (pure `tool.calculator` shortcuts, `[tool.tfidf_retriever || tool.calculator] -> model`, `tool.vision_handler`, `model.verifier`) rather than static single-model A/B switching.
2. **Deterministic Symbolic & Natural-Language Arithmetic Offloading**: Safely parses symbolic math and unambiguous NL phrases (`"What is 15 percent of 2400?"`, `"Add 345 and 655"`, `"2,500 * 4 - 500"`) into Python `ast`-validated evaluation (`0` external API calls, zero `eval()`/`exec()`), while rejecting ambiguous prompts, currency/unit text, mixed document-math queries, dates, phone numbers, and order IDs (`Order ID INV-2026-8841`).
3. **Failure-Aware Bounded Escalation & Role-Scoped Thinking Budgets**: Classifies failures via a 10-category `FAILURE_RECOVERY_MATRIX` (`stopping.py`), immediately halting terminal failures (`unsupported_modality`, `content_filtered`, `invalid_input`, same-provider `429`/`401`), reusing upstream tool outputs (`reused_node_ids`), injecting failed verifier critiques (`prompt_mode="verifier_refined"`), and reserving role-scoped Gemini thinking headroom in `dag.py`.
4. **Correctness-Gated Feedback Routing Optimization (`optimizer.py`)**: Aggregates per-band telemetry in SQLite with minimum sample eligibility (`min_sample_threshold=5`), stability hysteresis (`switch_margin=0.08`), correctness gating (`correctness_floor=0.55`), and an isolated in-memory 6-step evaluation endpoint (`POST /api/v1/routing/simulate-evaluation`) that leaves production tables untouched.

---

## Technology Stack

- **Backend**: Python `3.13.12`, FastAPI, Pydantic v2, `httpx`, `asyncio`, SQLAlchemy, dual SQLite WAL stores (`neuroroute.db` & `neuroroute_benchmarks.db`), `pypdf`, `Pillow`, Pytest (`136` tests).
- **AI Adapters (`4` logical slots across `BaseModelAdapter`)**: Gemini REST adapter (`gemini-3.5-flash-lite` on `lightweight`/`vision`; `gemini-3-flash-preview` on `advanced`/`verifier`), OpenAI-compatible adapter (Groq, OpenRouter, OpenAI), and Ollama adapter.
- **Frontend**: React `19`, TypeScript (strict), Vite `6`, Tailwind CSS `4`, `@xyflow/react`, `lucide-react`, `recharts`, Dark/Light Slate & Teal UI (`7` routes), Vitest (`21` tests).

---

## Installation & Windows Startup

```powershell
# 1. Install backend & frontend dependencies
python -m venv backend\.venv
.\backend\.venv\Scripts\pip.exe install -r backend\requirements.txt
npm --prefix frontend ci

# 2. Configure non-secret environment template (never commit .env or *.db)
Copy-Item .env.example .env

# 3. Start managed backend (127.0.0.1:8000) & frontend (127.0.0.1:5173, or automatic fallback 5240 if WinNAT reserves 5135-5234)
.\scripts\start-dev.ps1

# 4. Stop only NeuroRoute-owned services
.\scripts\stop-dev.ps1
```

---

## Example Usage (Offline-Safe & Bounded Execution)

- **Deterministic Offload (`0` API calls)**: Submit `"What is 15 percent of 2400?"` on **Inference Playground** (`POST /api/v1/infer`) -> returns `360`, status `completed`, `assurance_state: "verified"`, `0` model calls.
- **Budget Enforcement (`0` API calls)**: Submit any open-ended query with `max_model_calls: 0` -> terminates cleanly as `budget_exhausted`.
- **AST Safety & Input Rejection**: Expression `"__import__('os').system('calc')"` to `/api/v1/tools/calculator/execute` returns `HTTP 400`; blank query `"   "` to `/api/v1/infer` returns `HTTP 422`.
- **Upgraded V2 Suite & Phase 11/12 Evidence**: Inspect `GET /api/v1/benchmarks/v2/dataset`, provider-free `POST /api/v1/benchmarks/v2/dry-run`, `GET /api/v1/benchmarks/v2/live-plans`, `deterministic_only` execution via `POST /api/v1/benchmarks/v2/run`, and `GET /api/v1/benchmarks/phase11-evidence`.

---

## Scientific Evaluation Results & Strict Methodology

Every metric below is reported strictly inside its verified evaluation mode. Offline, mocked, simulated, and live percentages are **never pooled** into a single headline metric, and **no USD monetary savings are claimed** (`cost_coverage: 0.0` under free-tier config).

### A. Historical Live Matched Baselines (`v1.0.0-snh26`, Preserved in `neuroroute_benchmarks.db`)
- **Full Evaluation Partial Run (`1de6d747bddd4482a362acfa71afa0dd`, halted cleanly at `17/60` pairs on Gemini `HTTP 429`)** — **Matched `5` Arithmetic Cases (`arith-001..005`)**:
  - `fixed_lightweight`: `5/5` (`100%`), `4,496.36 ms` median, `5` calls, `337` tokens.
  - `fixed_advanced`: `5/5` (`100%`), `10,154.88 ms` median, `5` calls, `1,053` tokens (`865` thinking).
  - `adaptive`: `5/5` (`100%`), **`3,310.51 ms` median** (`-26.4%` vs lightweight, `-67.4%` vs advanced), **`3` calls** (`-40.0%`), **`80` tokens** (`-76.3%` vs lightweight, `-92.4%` vs advanced). *(Scoped strictly to those 5 matched arithmetic cases.)*
- **Completed Smoke Baseline (`32b82d7fabd04adbbc803002f2e019f2`, `18/18` pairs, pre-Phase-6A)**: `5/5` (`100%`) matched text accuracy for `adaptive` vs `4/5` (`80%`) `fixed_lightweight` (`smoke-json` failure) and `5/5` (`100%`) `fixed_advanced`, trading higher pre-optimization median latency (`19,270.16 ms`) and tokens (`2,464`) across unconditional verifier loops; `adaptive` solved `smoke-vision` (`2,354.03 ms`), which fixed text baselines mark `unsupported_modality`.
- **DNS Outage Resilience (`ecffcc370ae1447fbec3fceb7509cb4f`)**: Fixed text baselines scored `0/5` during host DNS outage; adaptive solved `smoke-arithmetic` offline in `178.99 ms` (`0` model calls).

### B. Phase 11 Deterministic Offline Arithmetic & Routing Guard (`N=48`, 0 API Calls)
Evaluated side-by-side against extracted `v1.1.0-snh26` (`bef6491`) on 48 held-out cases (`0` dev overlap; [OFFLINE_EVALUATION_RESULTS.json](./SUBMISSION_PREPARATION/OFFLINE_EVALUATION_RESULTS.json)):
- **Eligible Arithmetic Offload & Exact Accuracy (`N=32`)**: **`15.62%` (`5/32`)** (`v1.1.0`) → **`100.00%` (`32/32`)** (Phase 11+); **27 additional eligible cases offloaded locally** at `0` external model calls (`1.355 ms` local median latency).
- **Guardrail Safety (`N=16` ineligible/adversarial prompts)**: **`0.00%` (`0/16`) false positives**; **`100.00%` (`48/48`)** overall routing classification accuracy (`v1.1.0`: `43.75%`).

### C. Controlled Fault-Injection Recovery (`N=12` Mocked Transports, 0 Live Calls)
Source: [FAILURE_RECOVERY_RESULTS.json](./SUBMISSION_PREPARATION/FAILURE_RECOVERY_RESULTS.json):
- **Recoverable Failures (`N=5`)**: **`80.0%` (`4/5`)** → **`100.0%` (`5/5`)** (token expansion + effort step-down, strict JSON repair, document retrieval relaxation reusing `["retrieve_1", "calc_1"]`, verifier critique refinement, timeout fallback).
- **Terminal Non-Retryable Zero-Escalation Halts (`N=6`)**: **`83.33%` (`5/6`)** → **`100.0%` (`6/6`)** (`unsupported_modality`, `auth_error`, `rate_limited`, `invalid_input`, `budget_exhausted`, `content_filtered`).

### D. Isolated Feedback Optimizer Evaluation (Simulated In-Memory SQLite, 0 Live Calls)
Source: [FEEDBACK_POLICY_EVALUATION.json](./SUBMISSION_PREPARATION/FEEDBACK_POLICY_EVALUATION.json):
- **`10/10` lifecycle & stability scenarios passed** (`0` noise flips, `production_db_unchanged: true`). Sensitivity sweep confirmed tightening `correctness_floor` from `0.55` to `0.70–0.75` prevents promoting 60% challengers over unmeasured defaults once `>= 20` live samples/band exist.

### E. Phase 12 Owner-Approved Live Validation (`10/10` Authorized External Attempts)
- **Approved Plan A (`plan_a_minimal_smoke`, run `v2run-a787c5cb4126`, `8/10` external HTTP attempts)**:
  - **`deterministic_offline` cohort (`6/6` = `100.0%`, `0` model calls, `4.0 ms` median)**: `v2-sym-001` (`8892`), `v2-sym-002` (`2000`), `v2-nl-001` (`12`), `v2-nl-002` (`360`), `v2-budg-001` & `v2-budg-002` (`budget_exhausted`).
  - **`live_or_mocked` cohort (`5/7` = `71.43%` strict exact-phrase pass rate, `8` external HTTP attempts)**: Passed `v2-fact-001`, `v2-doc-001`, `v2-comp-001`, `v2-json-001`, and `v2-ambig-001`. Disclosed strict-grader misses: `v2-miss-001` abstained semantically (*"The provided document does not contain information regarding the overtime hourly wage..."*) without matching literal substring key `"insufficient evidence"`/`"not provided"`/`"not specified"`, and `v2-vis-001` identified `"triangle, red"` cleanly while strict contiguous phrase key expected `"red triangle"`.
- **Empirical `af7d62d5e302` Thinking-Budget Live Check (`2` remaining attempts = `10/10` global cap)**:
  - Pre-calibration live test (`Attempt #9`, `896` tokens, `low` effort on `gemini-3-flash-preview`) reproduced `MAX_TOKENS` truncation (`603` thinking + `289` completion tokens).
  - After scoping `dag.py` thinking headroom calibration (`768` overhead on `low` `synth` -> `1408` tokens total), `Attempt #10` completed cleanly on `synth_1` with **`finishReason: STOP`**, **`867` visible completion tokens** (`3,722` chars), and **`443` thinking tokens** (`1,323` total tokens; `verify_1` intentionally unrun under `max_model_calls=1` remaining global cap).

---

## Known Limitations

- **No Trained ML Policy / Heuristic Rules**: `estimator.py` (`heuristic_rules_v1`, `is_trained_ml_model=False`) and `confidence.py` (`is_heuristic=True`) use deterministic rules rather than calibrated probabilistic or RL models. Live `neuroroute.db` feedback tables contain `0` labeled runs (`inference_feedback=0`, `routing_feedback_stats=0`).
- **Lexical Retrieval & Shared Gemini Free-Tier Family**: Document search uses pure-Python TF-IDF (`pypdf`, no embeddings/OCR); under free-tier defaults both `advanced` and `verifier` share `gemini-3-flash-preview`.
- **Live Benchmark Scope**: Phase 12 Plan A evaluated `adaptive` (`8` live attempts) rather than paired 3-pipeline live `Plan B/C`; live comparative baseline efficiency claims remain strictly scoped to historical `v1.0.0` sessions.
- **Host Port Conflict Handling**: Windows WinNAT dynamic port reservations (`5135–5234`) can block `127.0.0.1:5173`; `scripts/start-dev.ps1` falls back automatically to `127.0.0.1:5240` with matching CORS allowance.
- **Security & Auth**: Single-process localhost control plane without multi-tenant authentication; `eslint` is not configured.

---

## Final Release Details (`v2.0.0-snh26`)

- **Release Tag**: `v2.0.0-snh26` on branch `main` (preserving `v1.0.0-snh26` at `a805151` and `v1.1.0-snh26` at `bef6491`).
- **Final Verification**: Backend Pytest **`136 / 136` passed** · Frontend `tsc -b` **0 errors** · Vitest **`21 / 21` passed** · Vite build **passed** · Chrome CDP **`14 / 14` viewport checks** (`0` console/HTTP/overflow errors).
- **Supporting Docs**: [DEVELOPMENT_STATUS.md](./DEVELOPMENT_STATUS.md), [PROJECT_SPEC.md](./PROJECT_SPEC.md), [ARCHITECTURE.md](./ARCHITECTURE.md), [SCIENTIFIC_EVALUATION_REPORT.md](./docs/SCIENTIFIC_EVALUATION_REPORT.md), [LIVE_BENCHMARK_EXECUTION_PLAN.md](./docs/LIVE_BENCHMARK_EXECUTION_PLAN.md), [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md).
