# NeuroRoute AI

**Self-Optimizing AI Inference Architecture**  
*SpectoV National Hackathon 2026 — Artificial Intelligence Track (`SNH-AI-02`)*

NeuroRoute AI is an adaptive AI inference control plane that dynamically constructs, validates, and executes Directed Acyclic Graphs (DAGs) of deterministic tools, lexical document retrieval, bounded multimodal vision, and provider-independent LLMs with observable verification signals and SQLite telemetry.

---

## Problem Statement (`SNH-AI-02`)

Static single-model AI endpoints either waste compute and latency by routing simple arithmetic or lookups through expensive reasoning models, or sacrifice accuracy by sending complex multi-step, structured-output, or grounded queries to lightweight models without verification. **NeuroRoute AI** addresses `SNH-AI-02` by decomposing requests into a validated computational DAG (`Input -> Complexity Estimator -> Dynamic DAG Planner & Validator -> Async DAG Executor -> Verification & Stopping Policy -> Bounded Escalation`) that routes pure arithmetic locally with zero LLM calls, grounds document queries with lexical TF-IDF citations, handles vision inputs via a dedicated multimodal slot, and escalates only when deterministic checks or explicit risk criteria fail.

---

## Actual Implemented Architecture

- **Backend Control Plane (`Python 3.13`, `FastAPI`, `Pydantic v2`, `SQLAlchemy`, `SQLite` WAL mode)**:
  - **Heuristic Complexity Estimator (`app/engine/estimator.py`)**: Transparent 8-signal rule-based analyzer (`heuristic_rules_v1`; not a trained ML classifier or RL policy) assigning `complexity_score` (`0.0–1.0`), 5 bands (`trivial_lookup`, `focused_single_tool`, `standard_reasoning`, `compound_multitool`, `deep_multimodal_synthesis`), extracted arithmetic expressions, modality/grounding flags, and explicit `known_limitations`.
  - **Dynamic DAG Planner & Strict Validator (`app/engine/dag.py`)**: Composes task- and preference-specific workflows (`speed`, `cost_efficiency`, `balanced`, `reliability`), enforces Kahn's topological cycle detection, allowlisted component checks, node/depth bounds, and `$upstream.field` binding validation before execution.
  - **Async DAG Executor & Budget Controller (`app/engine/executor.py`, `budget.py`)**: Executes independent branches concurrently (`asyncio.gather`), enforces atomic model-call, token, time, and escalation reservations, deduplicates retrieved chunks across synthesis and verifier evidence, and tracks per-endpoint outages.
  - **Verification, Stopping & Provider-Aware Escalation (`verification.py`, `stopping.py`, `confidence.py`, `orchestrator.py`)**: Combines deterministic AST arithmetic checking, lexical citation overlap, strict raw JSON syntax validation, vision structural checks, and optional heuristic LLM verification. Avoids redundant `model.verifier` calls when deterministic checks satisfy low-risk requests, reuses completed syntheses if a verifier hits a transient `5xx` error, blocks wasted retries against unreachable/rate-limited `(provider, base_url)` endpoints, and falls back to independent configured providers when available.
  - **Allowlisted Computational Components (`GET /api/v1/components`)**:
    1. `tool.calculator` — Safe AST-validated arithmetic evaluator (zero `eval()`/`exec()`, zero LLM calls).
    2. `tool.document_ingestion` — `.pdf`/`.txt` validation and chunking into SQLite (`pypdf`, no OCR).
    3. `tool.tfidf_retriever` — Pure-Python L2-normalized TF-IDF lexical retriever (`is_semantic_embedding=False`) with `document_ids` isolation and page/chunk citations.
    4. `tool.vision_handler` — Pillow PNG/JPEG header/MIME/size/dimension validation driving the `vision` slot.
    5. `estimator.complexity` — Heuristic complexity & capability analyzer.
    6. `model.lightweight`, `model.advanced`, `model.vision`, `model.verifier` — Provider-independent adapters (`GeminiAdapter`, `OpenAICompatibleAdapter`, `OllamaAdapter`) guarded by `ModelCallGuard` (never retries HTTP `429`, `401/403`, or `404`).
  - **Benchmark Engine (`app/benchmark/`)**: Isolated benchmark database (`neuroroute_benchmarks.db`), zero-call dry-run estimator, sequential three-pipeline runner (`fixed_lightweight`, `fixed_advanced`, `adaptive`), deterministic offline grader, cooperative cancel/resume, and JSON/CSV exports.
- **Frontend Application (`React 19`, `TypeScript`, `Vite`, `@xyflow/react`, `lucide-react`)**:
  - Seven-page Neural Command Center UI adapted from Lovable tokens/styles: **Overview**, **Inference Playground**, **Workflow Explorer**, **Model Registry**, **Benchmark Lab**, **Execution History**, and **Architecture**.

---

## Assurance & Stopping Semantics

- `verified`: an independent deterministic check (such as `tool.calculator`) verified the answer.
- `unverified` (`unverified_low_risk`): a response was returned cleanly, without independent ground-truth proof (`heuristic_confidence` remains explicitly uncalibrated).
- `abstained` (`insufficient_evidence`): required document or image evidence was absent, preventing fabricated claims.
- `verification_failed` / `failed`: required checks or provider calls failed (`rate_limited`, `unreachable`, `auth_error`, `timeout`, etc.).

---

## Prerequisites & Environment Setup

- **OS**: Windows (PowerShell 5.1+ / local dev; tested within ~8 GB RAM target)
- **Python**: `3.13.x` with `backend/.venv` initialized
- **Node.js**: `20+` (`v24.12.0` used during verification)

1. Copy `.env.example` to `.env` in the repository root and configure only the provider credentials you intend to use (leaving keys blank is safe; unconfigured slots are reported honestly):

```powershell
Copy-Item .env.example .env
```

2. Key environment variables (all documented in [`.env.example`](./.env.example); never commit `.env` or `*.db` files):
   - `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `OLLAMA_BASE_URL`
   - Slot overrides: `NEUROROUTE_{LIGHTWEIGHT,ADVANCED,VISION,VERIFIER}_{PROVIDER,MODEL_ID,BASE_URL,API_KEY_ENV}`
   - Guardrails & telemetry: `NEUROROUTE_REQUEST_TIMEOUT_SECONDS`, `NEUROROUTE_MAX_ESCALATIONS`, `NEUROROUTE_MAX_GRAPH_NODES`, `NEUROROUTE_MAX_TRANSIENT_RETRIES`, `NEUROROUTE_BILLING_MODE` (`free_tier` / `paid` / `unknown`), `NEUROROUTE_MODEL_PRICING_JSON`
   - Frontend: `VITE_API_BASE_URL=http://127.0.0.1:8000`

---

## Startup, Shutdown & Demo Instructions

### Managed Startup & Stop (Windows PowerShell)

```powershell
.\scripts\start-dev.ps1
```

Stop managed windows started by the launcher:

```powershell
.\scripts\stop-dev.ps1
```

### Manual Startup

```powershell
# Terminal 1 — Backend (http://127.0.0.1:8000)
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

# Terminal 2 — Frontend (http://127.0.0.1:5173/)
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
```

### Demo Flow

1. Open `http://127.0.0.1:5173/` and confirm the sidebar displays **Live backend connected · 4/4 slots**.
2. In **Inference Playground**, run `"Calculate 247 * 36."` -> returns `8892` via `tool.calculator` with **`0` model calls** and assurance **`verified`**.
3. Open **Workflow Explorer** to inspect the DAG nodes/edges and confidence signal breakdown.
4. Open **Benchmark Lab** to inspect historical sessions, run a provider-free **Dry run**, or review JSON/CSV exports. See [docs/PHASE2_DEMO_GUIDE.md](./docs/PHASE2_DEMO_GUIDE.md) and [docs/BENCHMARK_RUN_GUIDE.md](./docs/BENCHMARK_RUN_GUIDE.md).

---

## Automated Tests & Production Build

```powershell
# Backend test suite (86 tests passing, mocked providers & isolated DBs)
cd backend
.\.venv\Scripts\python.exe -m pytest -v

# Frontend checks & production build (12 Vitest tests, tsc -b, vite build)
cd ..\frontend
npm run typecheck
npm test
npm run build
```

---

## Benchmark Methodology & Recorded Results

Evaluations compare three sequential pipelines (`fixed_lightweight` -> `fixed_advanced` -> `adaptive`) using isolated benchmark storage (`neuroroute_benchmarks.db`), zero routing feedback contamination (`0` rows in `routing_feedback_stats`), and deterministic offline grading (details in [docs/BENCHMARK_METHODOLOGY.md](./docs/BENCHMARK_METHODOLOGY.md)).

### Preserved Empirical Sessions

1. **Phase 5B Provider-Outage Resilience Run** ([`ecffcc370ae1447fbec3fceb7509cb4f`](./docs/benchmark_evidence/ecffcc370ae1447fbec3fceb7509cb4f/BENCHMARK_REPORT.md)):
   - `18/18` pairs recorded during host DNS resolution failure (`ConnectError`). All `15` external Gemini calls failed cleanly, while `adaptive` completed `smoke-arithmetic` offline via AST `tool.calculator` in `178.99 ms` with `0` model calls.
2. **Phase 5C Pre-Optimization Smoke Baseline** ([`32b82d7fabd04adbbc803002f2e019f2`](./docs/benchmark_evidence/32b82d7fabd04adbbc803002f2e019f2/BENCHMARK_REPORT.md), `neuroroute-smoke` `v1.0.0`, `N=6` cases / `18` pairs, `195,715.95 ms`):
   - **Matched `5` text cases**: `fixed_lightweight` `4/5` (`80.0%`, `2,723.54 ms` median, `5` calls, `447` tokens); `fixed_advanced` `5/5` (`100.0%`, `9,856.45 ms` median, `5` calls, `1,357` tokens); `adaptive` `5/5` (`100.0%`, `19,270.16 ms` median, `10` calls / `4` escalations, `2,464` reported tokens — recovering `smoke-json` via escalation and solving `smoke-arithmetic` in `27.72 ms` with `0` calls, while revealing excessive verifier/escalation latency on `smoke-document`, `smoke-compound`, and `smoke-json`).
   - **Overall `6` cases (with `smoke-vision`)**: `adaptive` `6/6` (`100.0%`, `10,812.10 ms` median); fixed pipelines rejected vision as `unsupported_modality` (`4/6` lightweight, `5/6` advanced).
3. **Phase 6B Post-Optimization Full Evaluation (Partial Due to Quota Stop)** ([`1de6d747bddd4482a362acfa71afa0dd`](./docs/benchmark_evidence/1de6d747bddd4482a362acfa71afa0dd/BENCHMARK_REPORT.md), `neuroroute-evaluation` `v1.0.0`, `balanced` preference):
   - Stopped cleanly at **`17/60` pairs (`125,085.38 ms`, `quota_exhausted`)** without retrying HTTP `429` when Gemini free-tier quota was hit on `fact-001` `fixed_advanced`.
   - **Cohort B Matched Workload (`N=5`: `arith-001..005`, `15` pairs)**: all three pipelines scored `5/5` (`100.0%`); `adaptive` achieved **`3,310.51 ms` median** (vs `4,496.36 ms` lightweight / `10,154.88 ms` advanced), **`3` calls** (vs `5` fixed), **`80` total tokens** (`-76.3%` vs `337` lightweight, `-92.4%` vs `1,053` advanced, with `2` zero-call AST calculator runs: `25.87 ms` and `11.11 ms`, `zero_call_token_cases=2`), and `0` escalations.
   - **Cohort C Untested Subset Reached (`N=4`: `arith-002..005`)**: `4/4` (`100%`) across all pipelines; `adaptive` `3` calls, `80` tokens (vs `223` lightweight, `641` advanced), `3,812.54 ms` median (`+118.82 ms` vs `3,693.72 ms` lightweight because worded phrases like `"Divide 144 by 12."` fell back to `model.lightweight`).
   - **Cost Coverage**: `0.0` across all live sessions under `NEUROROUTE_BILLING_MODE=free_tier` with empty USD rate card `{}`; no dollar savings or unmeasured post-quota gains are claimed.

---

## Known Limitations

- **Rule-Based Complexity & Extraction**: Heuristic rules (`estimator.py`), not trained ML classifiers or RL policies; worded arithmetic without symbolic operators falls back to `model.lightweight`.
- **Lexical Retrieval Only**: `tool.tfidf_retriever` uses pure-Python TF-IDF cosine similarity (no dense vector embeddings or OCR).
- **Confidence & Verifier Independence**: Confidence scores are explicitly uncalibrated heuristics; `model.verifier` shares the underlying family with `model.advanced` when pointed at the same model.
- **Unpriced Free-Tier Billing**: Without configured per-token USD rates, equivalent dollar costs remain `unknown` (`cost_coverage: 0.0`).
- **Pending Live Coverage & Visual Check**: Full `20`-case execution halted at `17/60` on Gemini free-tier HTTP `429`, and Chrome remote debugging (`DevToolsActivePort`) was unavailable for headless visual QA; manual browser inspection in `http://127.0.0.1:5173/` should precede merging `feature/lovable-ui-integration` into `main`.

---

## AI-Assisted Development & Third-Party Disclosures

See [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md) for complete package versions, model disclosures, and AI-assisted development notes (Google Antigravity coding assistant and adapted Lovable Neural Command Center UI styling; no mock frontend adapter or external SaaS backend is used).

---

## Project Documentation Index

- [AGENTS.md](./AGENTS.md) — Engineering rules, security constraints, and session checklists.
- [PROJECT_SPEC.md](./PROJECT_SPEC.md) — Official problem mapping and requirements.
- [ARCHITECTURE.md](./ARCHITECTURE.md) — Component topology, SQLite schema, adapters, and adaptive engine.
- [DEVELOPMENT_STATUS.md](./DEVELOPMENT_STATUS.md) — Phase-by-phase build, test, and benchmark log.
- [docs/BENCHMARK_METHODOLOGY.md](./docs/BENCHMARK_METHODOLOGY.md) — Pipeline fairness, grading, token/cost rules, and dataset overlap notes.
- [docs/BENCHMARK_RUN_GUIDE.md](./docs/BENCHMARK_RUN_GUIDE.md) — Operator runbook and benchmark REST APIs.
- [docs/PHASE2_DEMO_GUIDE.md](./docs/PHASE2_DEMO_GUIDE.md) — Interactive demo scenarios.
- [docs/CLEANUP_REPORT.md](./docs/CLEANUP_REPORT.md) — Phase 4C repository cleanup log.
