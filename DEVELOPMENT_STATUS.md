# DEVELOPMENT_STATUS.md — Live Project Progress Log

**Last Updated**: 2026-12-02 (Phase 1 completed)
**Current Phase**: Phase 1 — Foundational Components, Estimator, Persistence & Telemetry (**Complete — Ready for Phase 2**)

---

## Phase 1 Checklist

### Completed
- [x] **Baseline Security & Git Validation**: Verified clean repo synced with `https://github.com/ganeshvallabhm/NeuroRoute-AI.git` (`6808321`), `.env` ignored by Git, `.env.example` placeholder-only, zero exposed secrets, and baseline test suite passing.
- [x] **SQLite Persistence**: Implemented SQLAlchemy ORM (`app/db/database.py`, `app/db/models.py`) with WAL mode, `foreign_keys=ON`, `busy_timeout=5000`, and tables `inference_runs`, `component_executions`, `documents`, `document_chunks`, and `verification_escalation_events` (reserved for Phase 2).
- [x] **Allowlisted Component Registry**: Built typed `ComponentRegistry` (`app/components/base.py`, `app/components/registry.py`, `app/components/model_components.py`) with JSON input/output schemas, timeouts, and allowlist enforcement across 9 registered components.
- [x] **Safe Deterministic Calculator**: Implemented AST-validated arithmetic evaluator (`app/tools/calculator.py`) with length, node-count, depth, and exponent bounds (zero `eval()`/`exec()`, zero LLM calls).
- [x] **Document Ingestion & Lexical TF-IDF Retrieval**: Implemented bounded PDF/TXT parser and chunker (`app/tools/ingestion.py` using `pypdf` without OCR) and pure-Python lexical TF-IDF cosine similarity retriever (`app/tools/retriever.py`, explicitly non-semantic) with page/source references and document isolation.
- [x] **Bounded Vision Handler & Model Slot Components**: Implemented PNG/JPEG Pillow validator + vision inference (`app/tools/vision.py`) and integrated `model.lightweight`, `model.advanced`, `model.vision`, and `model.verifier` (separate verification pass).
- [x] **Heuristic Complexity & Modality Estimator**: Implemented deterministic rule analyzer (`app/engine/estimator.py`) supporting compound capability detection, 5 complexity bands, decision factors, verification triggers, and explicit limitation disclosures.
- [x] **Telemetry & Reliability**: Implemented monotonic timing, raw provider usage preservation, thinking-token tracking, separated cost accounting (`actual_billed_cost_usd`, `estimated_equivalent_cost_usd`, `unknown`), concurrency semaphore, input size limits, and bounded transient retries (never retrying HTTP 429).
- [x] **Phase 1 API Endpoints & Automated Tests**: Added `/api/v1/components`, `/api/v1/tools/calculator/execute`, `/api/v1/documents/*`, `/api/v1/complexity/analyze`, `/api/v1/vision/analyze`, and `/api/v1/telemetry/*`; added 32 new Pytest tests (39 total).
- [x] **Live Functional Verification**: Verified all 8 Task 9 scenarios against the running FastAPI backend (`http://127.0.0.1:8000`) and Vite frontend (`http://127.0.0.1:5173/`).

---

## Implemented Components & Algorithms

| Component ID | Category | Implementation / Algorithm |
| :--- | :--- | :--- |
| `tool.calculator` | `deterministic_tool` | Python `ast` allowlist expression evaluator with depth/node/exponent caps |
| `tool.document_ingestion` | `retrieval` | UTF-8 `.txt` & `pypdf` `.pdf` page extractor + overlapping word-boundary chunker |
| `tool.tfidf_retriever` | `retrieval` | Pure-Python lexical TF-IDF (`1 + log(tf)`, smoothed `idf`, L2 cosine similarity) |
| `tool.vision_handler` | `vision` | Pillow PNG/JPEG header/dimension validator + `gemini` `vision` adapter |
| `estimator.complexity` | `estimator` | Deterministic heuristic rule engine (`heuristic_rules_v1`, 8 signals, 5 bands) |
| `model.lightweight` | `model` | Guarded async adapter (`gemini-3.5-flash-lite`) |
| `model.advanced` | `model` | Guarded async adapter (`gemini-3-flash-preview`) |
| `model.vision` | `model` | Guarded multimodal adapter (`gemini-3.5-flash-lite`) |
| `model.verifier` | `verifier` | Separate verification-pass adapter (`gemini-3-flash-preview`) |

---

## Available API Endpoints (`/api/v1` + `/health`)

- **Health & Models (Phase 0, preserved)**: `GET /health`, `GET /api/v1/health`, `GET /api/v1/models/status`, `POST /api/v1/models/test-connectivity`
- **Components & Tools (Phase 1)**: `GET /api/v1/components`, `GET /api/v1/components/{component_id}`, `POST /api/v1/tools/calculator/execute`, `POST /api/v1/vision/analyze`
- **Documents & Retrieval (Phase 1)**: `POST /api/v1/documents/upload`, `GET /api/v1/documents`, `GET /api/v1/documents/{document_id}`, `POST /api/v1/documents/retrieve`
- **Estimator & Telemetry (Phase 1)**: `POST /api/v1/complexity/analyze`, `GET /api/v1/telemetry/runs`, `GET /api/v1/telemetry/runs/{run_id}`, `GET /api/v1/telemetry/summary`

---

## Observed Automated Test Results (Phase 1)

- **Backend Pytest** (`backend\.venv\Scripts\python.exe -m pytest -v`):
  - **Result**: `39 passed, 1 warning in 3.21s` (0 failed, 0 skipped)
  - Covers: Phase 0 health/adapters (7 tests), safe & unsafe/resource-limited calculator (20 tests), PDF/TXT ingestion & TF-IDF relevance/isolation (3 tests), component registry & heuristic estimator (4 tests), telemetry thinking-tokens/cost separation, vision validation, 429/503/timeout reliability, and WAL SQLite verification hooks (5 tests).
- **Frontend Vitest & Production Build** (`npm --prefix frontend test; npm --prefix frontend run build`):
  - **Vitest Result**: `1 passed (1)`, `2 passed (2)` in `5.63s`
  - **Vite/TypeScript Build**: `tsc -b && vite build` succeeded cleanly (`30 modules transformed`, `1.07s`).

---

## Observed Live Functional Verification Results (Task 9)

Executed against live FastAPI (`127.0.0.1:8000`) + SQLite (`neuroroute.db`) + Vite (`127.0.0.1:5173`):
1. **Deterministic Calculation (`247 * 36`)**: Returned `8892` (`evaluated_without_llm: true`, `0.109 ms`).
2. **Document Upload & Retrieval**: Uploaded synthetic TXT `neuroroute_synthetic_spec.txt` (`310 bytes`, `1 chunk`); retrieved matching passage (`score: 0.353`, `page_number: 1`, `retrieval_method: "lexical_tfidf"`, `is_semantic_embedding: false`, `4.09 ms`).
3. **Simple Factual Query Analysis**: `"What is the capital of France?"` -> `complexity_score: 0.05`, `complexity_band: "trivial_lookup"`, suggested `["model.lightweight"]`.
4. **Document-Grounded Query Analysis**: `"According to the uploaded document, what is the workstation license policy?"` -> `complexity_score: 0.35`, `complexity_band: "focused_single_tool"`, suggested `["tool.tfidf_retriever", "model.lightweight", "model.verifier"]`.
5. **Compound Document + Calculation Analysis**: `"Based on the uploaded specification document, calculate 247 * 36 and compare the total cost against our quarterly budget."` -> `complexity_score: 0.81`, `complexity_band: "compound_multitool"`, detected `["document_grounding", "arithmetic_calculation", "multi_step_reasoning"]`, suggested `["tool.tfidf_retriever", "tool.calculator", "model.advanced", "model.verifier"]`, extracted `"247 * 36"`.
6. **Unsafe Calculator Rejection**: `"__import__('os').system('whoami')"` -> `HTTP 400` (`"Only direct allowlisted math function calls are permitted."`).
7. **Database Persistence & Telemetry**: Confirmed `8` persisted runs (`7 success`, `1 rejected`), component execution averages, preserved `raw_usage`, `actual_billed_cost_usd: 0.0`, `estimated_equivalent_cost_usd: null`, `cost_status: "unknown"`.
8. **Real Gemini Smoke Tests**:
   - `POST /api/v1/models/test-connectivity` (`lightweight` / `gemini-3.5-flash-lite`) -> `connected`, `960.74 ms`, `"OK."`, tokens `5 / 2 / 7`.
   - `POST /api/v1/vision/analyze` (`gemini-3.5-flash-lite`, 4x4 blue PNG) -> `"Blue"`, `2074.13 ms`, tokens `prompt=1104 (15 text + 1089 image), completion=1, total=1105`.

---

## Live Application URLs & GitHub Status

- **Frontend Console**: `http://127.0.0.1:5173/`
- **Backend Health**: `http://127.0.0.1:8000/api/v1/health` (`database_ready: true`, `registered_components: 9`)
- **Backend OpenAPI Docs**: `http://127.0.0.1:8000/docs`
- **GitHub Remote**: `https://github.com/ganeshvallabhm/NeuroRoute-AI.git` (`main` -> `origin/main`)

---

## Known Limitations

- **Lexical Retrieval**: `tool.tfidf_retriever` uses pure-Python lexical TF-IDF cosine similarity (`is_semantic_embedding=False`); synonyms without shared tokens will not match.
- **No OCR**: Scanned or image-only PDFs are rejected (`OCR is not enabled in Phase 1`).
- **Heuristic Complexity Estimator**: Deterministic rule/keyword heuristic (`is_trained_ml_model=False`); idiomatic worded math lacking operators/keywords will not trigger `extracted_math_expression`.
- **Pricing & Pro Quota**: `NEUROROUTE_MODEL_PRICING_JSON` defaults to `{}` (`cost_status="unknown"` for cloud models); Gemini Pro-tier models remain quota-limited (`429`) on Free Tier.
- **Automated Chrome Browser**: Chrome DevTools remote debugging (`DevToolsActivePort`) was unavailable on the host; UI remains verified via Vitest + live HTTP checks.

---

## Readiness for Phase 2

**Ready for Phase 2.** Phase 2 will consume `ComponentRegistry` descriptors, `ComplexityAnalysisOutput`, `TelemetryService.record_run(...)`, and `VerificationEscalationEvent` to implement:
1. Dynamic DAG Generator & Strict Pre-Execution Validator (`backend/app/engine/dag.py`).
2. Asynchronous DAG Executor (`backend/app/engine/executor.py`) at `POST /api/v1/infer`.
3. Grounded Confidence Estimator (`backend/app/engine/confidence.py`) & Bounded Escalation Controller (`backend/app/engine/escalation.py`).
4. Historical Performance Routing Optimizer (`backend/app/engine/optimizer.py`).
