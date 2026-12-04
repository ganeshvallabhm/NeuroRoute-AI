# ARCHITECTURE.md — NeuroRoute AI System Architecture

## Phase 4 Frontend Integration

- The existing Vite/React frontend remains the application shell.
- Lovable visual tokens and presentation patterns were adapted without importing its mock adapter or TanStack SSR stack.
- The frontend uses typed REST calls to FastAPI for inference, documents, model status, components, telemetry, workflows, routing policy, and feedback.
- Workflow visualization uses `@xyflow/react` with backend node/edge data and explicit empty/error states.
- Benchmark views contain no synthetic accuracy or performance claims.

## Phase 3 Reliability Corrections

- Confidence estimation is separate from reason-coded stopping decisions.
- Assurance states are exposed as `verified`, `unverified_low_risk`, `verification_failed`, `abstained`, `failed`, or `unknown`.
- DAG validation requires dependency edges, known output fields, bounded nodes/depth, and acyclic topological execution.
- Component execution enforces per-node deadlines and the remaining global budget, with terminal node status and sanitized failure telemetry.
- Verification is associated with the current candidate answer and graph revision; superseded verifier verdicts are ignored.
- Arithmetic verification uses complete numeric-value comparison, and JSON syntax checks run only for JSON format requests.
- Feedback is deduplicated by `run_id` and attributed to the latest completed synthesis model, never a verifier.
- Image base64 payloads are redacted from persisted and returned workflow metadata.

## 1. Architectural Overview

NeuroRoute AI separates the adaptive inference control plane from registered deterministic tools, provider-independent model backends, and SQLite telemetry persistence.

```mermaid
flowchart TD
    UI["React + TypeScript Frontend (Vite)"] -->|"HTTP/JSON REST"| API["FastAPI Control Plane (/api/v1)"]
    API --> EST["Heuristic Complexity Estimator (Phase 1)"]
    API --> TOOLS["Registered Tools: Calculator / Ingestion / TF-IDF / Vision (Phase 1)"]
    API --> COMP["Allowlisted Component Registry (Phase 1)"]
    COMP --> GUARD["Reliability & Free-Tier Guardrails (Phase 1)"]
    GUARD --> ADAPTERS["Provider-Independent Model Adapters (Phase 0)"]
    API --> TEL["Telemetry & Token/Cost Accounting Service (Phase 1)"]
    TEL --> DB[("SQLite WAL Telemetry & Document Store (Phase 1)")]
    EST --> DAG["Dynamic DAG Planner & Async Executor (Phase 2)"]
    DAG --> COMP
    DAG --> CONF["Confidence & Bounded Escalation Loop (Phase 2)"]
    DB --> OPT["Historical Routing Optimizer (Phase 2)"]
    OPT --> DAG
```

## 2. Implemented Module Layout (Through Phase 1)

```text
NeuroRoute-AI/
├── backend/
│   ├── app/
│   │   ├── main.py                     # FastAPI factory, SQLite init, CORS, routers
│   │   ├── core/
│   │   │   ├── config.py               # Environment-backed Settings & guardrails
│   │   │   └── logging.py              # Structured application logging
│   │   ├── db/
│   │   │   ├── database.py             # SQLite engine (WAL, foreign_keys, busy_timeout)
│   │   │   └── models.py               # InferenceRun, ComponentExecution, DocumentRecord, DocumentChunk, VerificationEscalationEvent
│   │   ├── adapters/
│   │   │   ├── base.py                 # BaseModelAdapter ABC, ErrorCategory, TokenUsage (raw + thinking tokens)
│   │   │   ├── openai_compatible.py    # Async REST adapter for OpenAI-compatible endpoints
│   │   │   ├── gemini.py               # Async REST adapter for Google Gemini API
│   │   │   ├── ollama.py               # Async REST adapter for native Ollama API
│   │   │   └── registry.py             # Slot registry (lightweight/advanced/vision/verifier)
│   │   ├── components/
│   │   │   ├── base.py                 # BaseComponent ABC, Descriptor, Timeout/Error wrapper
│   │   │   ├── registry.py             # Allowlisted ComponentRegistry
│   │   │   └── model_components.py     # ModelSlotComponent, VerifierModelComponent, registry builder
│   │   ├── tools/
│   │   │   ├── calculator.py           # Safe AST-validated deterministic calculator
│   │   │   ├── ingestion.py            # PDF/TXT parser, validator, chunker, SQLite storage
│   │   │   ├── retriever.py            # Pure-Python lexical TF-IDF cosine retriever
│   │   │   └── vision.py               # Bounded PNG/JPEG Pillow validator & vision handler
│   │   ├── engine/
│   │   │   └── estimator.py            # Explainable heuristic complexity & modality estimator
│   │   ├── services/
│   │   │   ├── reliability.py          # Concurrency semaphore, input caps, safe transient retries
│   │   │   └── telemetry.py            # Monotonic timing, thinking-token & separated cost accounting
│   │   ├── api/                        # Health, Models, Components, Tools/Vision, Documents, Complexity, Telemetry
│   │   └── schemas/                    # Typed Pydantic v2 API contracts
│   └── tests/                          # Pytest test suite (61 tests)
└── frontend/                           # React + TypeScript + Vite seven-page observability application
```

## 3. Database Schema (SQLite + SQLAlchemy)

| Table | Purpose | Key Fields |
| :--- | :--- | :--- |
| `inference_runs` | Top-level API/workflow execution summary | `id`, `endpoint`, `status`, `complexity_tier`, `complexity_score`, `total_latency_ms`, `total_prompt_tokens`, `total_completion_tokens`, `total_thinking_tokens`, `total_tokens`, `actual_billed_cost_usd`, `estimated_equivalent_cost_usd`, `cost_status` |
| `component_executions` | Per-component telemetry linked to `inference_runs` | `id`, `run_id`, `component_id`, `component_category`, `provider`, `model_id`, `latency_ms`, `input_tokens`, `output_tokens`, `thinking_tokens`, `provider_total_tokens`, `raw_usage_json`, `cost_status`, `status`, `error_category` |
| `documents` | Uploaded TXT/PDF document metadata | `id`, `original_filename`, `safe_filename`, `content_type`, `file_size_bytes`, `sha256_hash`, `page_count`, `chunk_count`, `character_count` |
| `document_chunks` | Overlapping text chunks with page citations | `id`, `document_id`, `chunk_index`, `page_number`, `content`, `char_start`, `char_end`, `token_count` |
| `verification_escalation_events` | Verification passes & Phase 2 escalation trail | `id`, `run_id`, `event_type`, `stage`, `passed`, `confidence_score`, `from_component_id`, `to_component_id`, `reason` |

SQLite connections enforce `PRAGMA foreign_keys=ON`, `PRAGMA busy_timeout=5000`, and `PRAGMA journal_mode=WAL` (on file-backed DBs).

## 4. Registered Computational Components (Allowlisted)

1. `tool.calculator` (`deterministic_tool`): AST-validated arithmetic evaluator (`+`, `-`, `*`, `/`, `//`, `%`, bounded `**`, safe math functions/constants) with zero `eval()`/`exec()`.
2. `tool.document_ingestion` (`retrieval`): Validates `.pdf`/`.txt` uploads, extracts pages via `pypdf`/UTF-8 (no OCR), chunks, and stores in SQLite.
3. `tool.tfidf_retriever` (`retrieval`): Pure-Python lexical TF-IDF cosine similarity ranker (`is_semantic_embedding=False`) with `document_ids` isolation and page citations.
4. `tool.vision_handler` (`vision`): Pillow PNG/JPEG header, MIME, byte-size, and dimension validator driving the `vision` slot.
5. `estimator.complexity` (`estimator`): Deterministic rule-based heuristic analyzer (`heuristic_rules_v1`) scoring 8 signals across 5 complexity bands (`trivial_lookup`, `focused_single_tool`, `standard_reasoning`, `compound_multitool`, `deep_multimodal_synthesis`) and identifying compound capabilities.
6. `model.lightweight`, `model.advanced`, `model.vision` (`model`) & `model.verifier` (`verifier`): Guarded model slot components supporting separate verification passes.

## 5. Telemetry, Reliability & Security Boundaries

- **Token & Cost Honesty**: Preserves raw provider usage (`raw_usage_json`), tracks `thinking_tokens` separately, never assumes `total_tokens == input + output`, distinguishes confirmed zero-call deterministic usage (`0` tokens) and `not_applicable` unsupported cases from `unknown` provider-missing telemetry, and separates `actual_billed_cost_usd` (`0.0` assumption on free tier) from `estimated_equivalent_cost_usd` (`None` / `"unknown"` when pricing is not configured).
- **Free-Tier Protection**: `ModelCallGuard` enforces `asyncio.Semaphore`, prompt length limits, and bounded transient retries (`5xx`/timeout only) while **never retrying HTTP 429 quota exhaustion or 401/403/404 errors**.
- **Phase 2–6A Adaptive Orchestration & Efficiency**: `engine/dag.py` (`WorkflowPlanner`, `allocate_output_budget`, `select_reasoning_effort`, `validate_workflow_graph`), `engine/executor.py` (`AsyncDAGExecutor` with post-retrieval skip checks and chunk deduplication), `engine/budget.py` (`BudgetController`), `engine/verification.py` (strict raw JSON syntax, deterministic arithmetic, lexical citation grounding), `engine/stopping.py` (`requires_model_verifier`, `can_reuse_existing_synthesis`, `should_correct`), `engine/orchestrator.py` (`AdaptiveInferenceOrchestrator` with provider-endpoint outage blocking and verifier-only retry on completed syntheses), and `engine/optimizer.py` (`RoutingOptimizer`). Optional `GeminiAdapter` `thinkingConfig.thinkingLevel` is emitted strictly for `gemini-3*` non-lite reasoning models.
