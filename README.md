# NeuroRoute AI

**Smarter routing. Less computation.**  
**Self-Optimizing AI Inference Architecture** · *SpectoV National Hackathon 2026 (`SNH-AI-02`)*

NeuroRoute AI is an adaptive inference control plane that dynamically compiles, validates, and executes Directed Acyclic Graphs (DAGs) of deterministic local tools, lexical TF-IDF document retrieval, bounded multimodal vision handlers, task-aware verifiers, and provider-independent LLMs with SQLite telemetry and matched-cohort benchmarking.

---

## Problem Statement (`SNH-AI-02`)

Conventional AI integrations send every request—whether simple arithmetic (`247 * 36`), a lookup, a document-grounded question, an image prompt, or a multi-step reasoning query—through a single static chatbot endpoint. Over-routing simple inputs to large reasoning models wastes latency, quota, and hidden thinking tokens, while under-routing strict formatting or grounded queries to tiny models causes unverified failures.

**NeuroRoute AI** replaces static routing with an observable pipeline:

`Input -> Complexity Estimator -> Model/Tool Graph Generation & Validation -> Async Execution -> Confidence Check -> Bounded Escalation / Termination`

---

## Core Features & Architecture

### Backend Control Plane (`Python 3.13`, `FastAPI`, `Pydantic v2`, `SQLAlchemy`, SQLite WAL)
- **Request Validation (`app/schemas/infer.py`)**: Enforces length, empty/whitespace-only query rejection (`HTTP 422` before routing or provider calls), attachment bounds, and execution budgets (`max_model_calls`, `max_execution_seconds`, `max_token_budget`, `max_escalations`).
- **Heuristic Complexity Estimator (`app/engine/estimator.py`)**: Transparent 8-signal rule-based analyzer (`heuristic_rules_v1`; not trained ML or reinforcement learning) scoring `0.0–1.0` across 5 bands (`trivial_lookup`, `focused_single_tool`, `standard_reasoning`, `compound_multitool`, `deep_multimodal_synthesis`), extracting symbolic math expressions cleanly without hijacking dates, phone numbers, or currency text.
- **Dynamic DAG Planner & Strict Pre-Execution Validator (`app/engine/dag.py`)**: Builds task- and preference-specific workflows (`balanced`, `speed`, `cost_efficiency`, `reliability`), verifying acyclicity via Kahn's topological sort, component allowlists, node/depth bounds, and `$node.field` contracts prior to execution.
- **Async Budgeted Executor (`app/engine/executor.py`, `budget.py`)**: Runs independent branches concurrently (`asyncio.gather`), reserves model calls atomically before outbound API requests, deduplicates retrieved chunks across synthesis/verifier nodes, and isolates per-endpoint failures.
- **Task-Aware Verification & Bounded Escalation (`verification.py`, `stopping.py`, `confidence.py`, `orchestrator.py`)**: Combines deterministic arithmetic verification, strict raw JSON syntax validation, lexical evidence overlap, and optional heuristic LLM verification. Skips redundant LLM verification when deterministic checks suffice, reuses valid synthesis outputs on verifier errors, and bounds retries/escalations (`ModelCallGuard` never retries `HTTP 429`, `401`, `403`, or `404`).

### 9 Allowlisted Computational Components & 4 Logical Slots vs 2 Configured Models
- **Local Deterministic Tools & Analyzers (`5`)**:
  1. `tool.calculator` — Safe Python `ast` math evaluator (`+ - * / // %`, bounded `**`, 14 allowlisted `math` functions; zero `eval()`/`exec()`, zero external API calls).
  2. `tool.document_ingestion` — `.pdf`/`.txt` validation and bounded `700`-char chunking (`pypdf`, no OCR).
  3. `tool.tfidf_retriever` — Pure-Python L2-normalized TF-IDF lexical retriever (`is_semantic_embedding=False`) with `document_ids` isolation and page/chunk citations.
  4. `tool.vision_handler` — Pillow PNG/JPEG header/MIME/size/pixel bounds validator driving multimodal inference while redacting raw base64 payloads from telemetry snapshots.
  5. `estimator.complexity` — Heuristic complexity and capability analyzer.
- **4 Decoupled Logical Model Slots (`lightweight`, `advanced`, `vision`, `verifier`)**:
  - Supports `GeminiAdapter`, `OpenAICompatibleAdapter` (Groq, OpenRouter, OpenAI), and `OllamaAdapter` seamlessly via `.env` (see `.env.example` for multi-provider slot placeholders).
  - Under the evaluated free-tier Gemini configuration, these **4 logical slots map onto 2 distinct Gemini models**: `gemini-3.5-flash-lite` (`lightweight` and `vision`) and `gemini-3-flash-preview` (`advanced` and `verifier`). Model Registry explicitly flags when `advanced` and `verifier` share the same underlying model family.

### Frontend Control Plane (`React 19`, `TypeScript`, `Vite`, `@xyflow/react`, `lucide-react`)
Seven responsive Dark/Light dashboard views built with a dedicated accessible Navy/Slate & Teal design system:
1. **Overview (`NeuroRoute Command`)** — Hero quick-start entry, live backend health, cumulative telemetry KPIs, dynamically scoped `5`-case matched arithmetic snapshot, activity shortcuts, and utilization bars.
2. **Inference Playground** — Prompt composer with safe `0`-call arithmetic presets (`Safe Arithmetic (247 * 36)`, `Safe Arithmetic (19 * 43)`) vs labeled LLM examples, `.pdf`/`.txt` & PNG/JPEG uploads, budget drawer, inline `@xyflow/react` workflow, `No external model required` banner, uncalibrated confidence disclosure (`is_heuristic=true`), and `Inspect DAG` navigation.
3. **Workflow Explorer** — Persisted run dropdown (`limit=100`), DAG revision switcher, interactive `@xyflow/react` zoom/pan/MiniMap, accurate post-execution node states (`completed`, `cancelled`, `skipped`, `failed`, `superseded`), and clickable `Node Inspector`.
4. **Model Registry** — `4` logical slots vs `2` distinct models, `Configured (untested)` badge honesty, shared verifier family warning, manual quota-guarded probes, `9`-component allowlist, and routing policy stats.
5. **Benchmark Lab** — `NO AUTO-RUN` safeguard, provider-free Dry Run estimator, two-step confirmation gate, historical session selector (`1de6d747...`, `32b82d7f...`, `ecffcc37...`), matched comparisons, bar charts, JSON/CSV exports, and explicit partial-stop disclosures.
6. **Execution History** — Searchable, endpoint/status-filterable SQLite audit log (`limit=100`) preserving `Unknown` when provider tokens are unreported.
7. **Architecture** — Wrapped 7-stage visual pipeline (`0` clipping), component composition matrix, `Implemented today` vs `Planned future improvements`, and explicit deployment boundaries.

---

## Repository Structure

```text
NeuroRoute-AI/
├── backend/
│   ├── app/
│   │   ├── adapters/        # Provider-independent Gemini, OpenAI-compatible & Ollama adapters
│   │   ├── api/             # FastAPI routers (health, infer, tools, complexity, docs, models, telemetry, benchmarks)
│   │   ├── benchmark/       # Datasets (smoke 6 / full 20), runner, deterministic grader & exports
│   │   ├── components/      # Registered allowlisted tool & model components
│   │   ├── core/            # Pydantic settings config (.env) & guardrails
│   │   ├── db/              # Dual isolated SQLite WAL stores (telemetry vs benchmarks)
│   │   ├── engine/          # Complexity estimator, DAG planner/validator, async executor, verifier & optimizer
│   │   ├── schemas/         # Pydantic v2 request/response DTOs
│   │   └── tools/           # AST calculator, PDF/TXT ingestion, TF-IDF retriever, Pillow vision validator
│   ├── tests/               # Pytest unit & mocked integration suites (87 tests)
│   ├── pyproject.toml
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/      # Reusable UI primitives, WorkflowCanvas (@xyflow/react), QuickStartModal
│   │   ├── lib/api.ts       # Typed REST API client
│   │   ├── pages/           # Overview, Playground, Workflow, Models, Benchmarks, History, Architecture
│   │   ├── styles/          # Dark/Light accessible Slate & Teal design-system CSS
│   │   └── test/            # Vitest + React Testing Library specs (18 tests)
│   ├── package.json
│   └── package-lock.json
├── docs/
│   ├── BENCHMARK_METHODOLOGY.md
│   ├── BENCHMARK_RUN_GUIDE.md
│   ├── PHASE2_DEMO_GUIDE.md
│   └── benchmark_evidence/  # Exported JSON/CSV/Markdown reports for all 3 historical sessions
├── scripts/
│   ├── start-dev.ps1        # Idempotent managed Windows dev launcher (ports 8000 & 5173)
│   └── stop-dev.ps1         # Stops only processes owned by start-dev.ps1
├── .env.example             # Non-secret template of all configuration variables
├── ARCHITECTURE.md
├── DEVELOPMENT_STATUS.md
├── PROJECT_SPEC.md
└── THIRD_PARTY_NOTICES.md
```

---

## Windows Setup & Environment Configuration

- **Prerequisites**: Windows 10/11 (PowerShell 5.1+, designed within ~8 GB RAM), Python `3.13.x`, Node.js `20+` (`v24.12.0` tested).

### 1. Install Dependencies
```powershell
# Backend virtual environment
python -m venv backend\.venv
.\backend\.venv\Scripts\pip.exe install -r backend\requirements.txt

# Frontend packages
npm --prefix frontend ci
```

### 2. Configure Placeholder Environment File
Copy [`.env.example`](./.env.example) to `.env` (never commit `.env` or runtime `*.db` files):

```powershell
Copy-Item .env.example .env
```

Fill in only the keys for providers you plan to use (placeholder names documented in `.env.example`):
- `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `OLLAMA_BASE_URL`
- Logical slot overrides: `NEUROROUTE_{LIGHTWEIGHT,ADVANCED,VISION,VERIFIER}_{PROVIDER,MODEL_ID,BASE_URL,API_KEY_ENV}`
- Bounds & billing config: `NEUROROUTE_REQUEST_TIMEOUT_SECONDS`, `NEUROROUTE_MAX_ESCALATIONS`, `NEUROROUTE_MAX_GRAPH_NODES`, `NEUROROUTE_MAX_TRANSIENT_RETRIES`, `NEUROROUTE_BILLING_MODE`, `NEUROROUTE_MODEL_PRICING_JSON`
- Frontend: `VITE_API_BASE_URL=http://127.0.0.1:8000`

### 3. Start & Stop Managed Servers
```powershell
# Start exactly one managed backend (127.0.0.1:8000) and one frontend (127.0.0.1:5173)
.\scripts\start-dev.ps1

# Stop only NeuroRoute processes started by start-dev.ps1
.\scripts\stop-dev.ps1
```

Manual startup option:
```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173
```

---

## Example Requests & Quick Offline Demo

1. Open `http://127.0.0.1:5173/` and confirm `Live backend connected · 4/4 slots` in the sidebar footer.
2. **Deterministic Offload (`0` model calls)**: Send `"Calculate 247 * 36"` via UI or API (`POST /api/v1/infer`) -> returns `8892`, status `completed`, assurance `verified`, latency ~`4 ms`, `0` model calls, `0` provider tokens.
3. **Budget Enforcement (`0` model calls)**: Send `"Explain cloud computing with three examples."` with `max_model_calls=0` -> terminates cleanly as `budget_exhausted` (`0` external calls).
4. **AST Security & Input Validation (`HTTP 400` / `HTTP 422`)**: Sending `{"expression": "__import__('os').system('calc')"}` to `/api/v1/tools/calculator/execute` returns HTTP `400`; sending blank/whitespace-only `"   "` to `/api/v1/infer` returns HTTP `422`.
5. **Workflow Explorer & Benchmark Lab**: Inspect persisted runs `37e11b792679`, `6be6f7ed47dc`, and `af7d62d5e302` (`Revision 0..2`), run a provider-free benchmark **Dry run**, and inspect exported JSON/CSV evidence across the 3 persisted benchmark sessions.

---

## Automated Tests & Verification Commands

```powershell
# Backend test suite (87 tests passing, mocked providers & isolated SQLite DBs)
cd backend
.\.venv\Scripts\python.exe -m pytest -v

# Frontend TypeScript check, Vitest suite (18 tests passing), and Vite build
cd ..\frontend
npm run typecheck
npm test
npm run build
```

*(Note: ESLint is not configured in `frontend/package.json`.)*

---

## Benchmark Methodology & Actual Measured Evidence

Evaluations compare three sequential pipelines (`fixed_lightweight` -> `fixed_advanced` -> `adaptive`) using isolated benchmark storage (`neuroroute_benchmarks.db`), zero human feedback rows in routing stats (`0` rows), deterministic offline grading (no LLM judge), and strict matched-case denominators ([docs/BENCHMARK_METHODOLOGY.md](./docs/BENCHMARK_METHODOLOGY.md)).

### Preserved Historical Sessions

1. **Full Evaluation Partial Run — Session [`1de6d747bddd4482a362acfa71afa0dd`](./docs/benchmark_evidence/1de6d747bddd4482a362acfa71afa0dd/BENCHMARK_REPORT.md)** (`neuroroute-evaluation v1.0.0`, `balanced` mode):
   - Halted cleanly at **`17/60` pairs (`quota_exhausted`, `125,085.38 ms`)** without retrying or fabricating the unexecuted `43` pairs when Gemini free-tier quota returned `HTTP 429` on `fact-001`.
   - **Matched `5` Arithmetic Cases ONLY (`arith-001..005`, `15` pairs)**:

     | Pipeline | Correctness | Median Latency | Model Calls | Provider-Reported Tokens |
     | :--- | :---: | :---: | :---: | :---: |
     | Fixed Lightweight (`gemini-3.5-flash-lite`) | `5/5` (`100%`) | `4,496.36 ms` | `5` | `337` |
     | Fixed Advanced (`gemini-3-flash-preview`) | `5/5` (`100%`) | `10,154.88 ms` | `5` | `1,053` (`865` thinking) |
     | **NeuroRoute Adaptive** | **`5/5` (`100%`)** | **`3,310.51 ms`** | **`3`** (`2` AST zero-call) | **`80`** |

   - **Verified Reductions (Exclusively scoped to these 5 matched arithmetic cases; NOT universal suite averages)**:
     - **`40%` fewer model calls** vs both fixed baselines (`3` vs `5`).
     - **`76.3%` fewer tokens vs lightweight** (`80` vs `337`) and **`92.4%` fewer tokens vs advanced** (`80` vs `1,053`).
     - **`26.4%` lower median latency vs lightweight** and **`67.4%` lower median latency vs advanced**.
   - **Unseen 4-Case Arithmetic Subset (`arith-002..005`)**: All `3` scored `4/4`; adaptive used `80` tokens (`-64.1%` vs lightweight, `-87.5%` vs advanced) and `3,812.54 ms` median (`+118.82 ms` vs lightweight `3,693.72 ms`) because worded arithmetic without operator symbols fell back cleanly to `model.lightweight`.

2. **Completed Smoke Baseline — Session [`32b82d7fabd04adbbc803002f2e019f2`](./docs/benchmark_evidence/32b82d7fabd04adbbc803002f2e019f2/BENCHMARK_REPORT.md)** (`neuroroute-smoke v1.0.0`, `18/18` pairs, `195,715.95 ms`):
   - **Matched `5` text cases**: `adaptive` `5/5` (`100%`, `19,270.16 ms` median, `10` calls / `4` escalations, `2,464` tokens — recovered `smoke-json` syntax fences where lightweight scored `4/5`) vs `fixed_advanced` `5/5` (`9,856.45 ms`, `1,357` tokens). High pre-optimization verifier/escalation latency on `smoke-document` (`52,561.16 ms`) exposed latency/token trade-offs that directly drove Phase 6A task-aware stopping and synthesis reuse.
   - **Overall `6` cases including `smoke-vision`**: `adaptive` `6/6` (`100%`, `smoke-vision` `2,354.03 ms`), whereas fixed text baselines were benchmark-scoped as text-only pipelines (`unsupported_modality`, `4/6` lightweight, `5/6` advanced).

3. **Provider-Outage Smoke Resilience Run — Session [`ecffcc370ae1447fbec3fceb7509cb4f`](./docs/benchmark_evidence/ecffcc370ae1447fbec3fceb7509cb4f/BENCHMARK_REPORT.md)** (`18/18` pairs):
   - During a host DNS outage (`ConnectError`), fixed baselines failed all `5` text queries, whereas adaptive solved `smoke-arithmetic` offline via AST `tool.calculator` in `178.99 ms` with `0` model calls.

---

## Known Limitations & Future Improvements

- **Partial Full Benchmark & Quota Ceiling**: Full 20-case evaluation stopped at `17/60` pairs on Gemini free-tier `HTTP 429`; monetary USD savings are never claimed (`cost_coverage: 0.0` under free-tier config).
- **Gemini 3 Reasoning Truncation (`af7d62d5e302`)**: On open-ended reasoning (`maxOutputTokens = 512`, `thinkingLevel = "medium"`), Gemini 3 counts internal thinking tokens against `maxOutputTokens` (`465–488` thinking tokens leaving `21–44` visible tokens -> `finish_reason=MAX_TOKENS`), and re-escalating reused the same token budget. *Future fix*: increase `max_tokens` or step `thinkingLevel` down on `truncated_response` retry.
- **Worded Arithmetic Fallback**: Symbolic operator queries use `tool.calculator` (`0` LLM calls); natural-language math phrasing without operators currently routes to `model.lightweight`.
- **Heuristic Complexity, Confidence & Untested Live Feedback Optimization**: Complexity (`heuristic_rules_v1`) and confidence (`is_heuristic=True`) are transparent deterministic rules—not calibrated probabilities or trained RL policies. Live SQLite tables hold `0` human feedback rows (`min_sample_threshold = 5`).
- **Lexical Retrieval & Shared Verifier Slot**: Document search uses pure-Python TF-IDF (`pypdf`, no embeddings/OCR); `advanced` and `verifier` both map to `gemini-3-flash-preview` under default `.env` config; single-process control plane without public auth; `eslint` is not configured.
- **Fixed Baseline Modality Scope**: Fixed baselines in the benchmark harness test text-only prompts cleanly and mark image cases `unsupported_modality`.

---

## Disclosures & Additional Docs

See [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md), [PROJECT_SPEC.md](./PROJECT_SPEC.md), [ARCHITECTURE.md](./ARCHITECTURE.md), [DEVELOPMENT_STATUS.md](./DEVELOPMENT_STATUS.md), and [AGENTS.md](./AGENTS.md).
