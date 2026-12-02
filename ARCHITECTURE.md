# ARCHITECTURE.md — NeuroRoute AI System Architecture

## 1. Architectural Overview

NeuroRoute AI is designed around an adaptive inference control plane separated cleanly from provider-specific model backends and deterministic computational tools.

```mermaid
flowchart TD
    UI["React + TypeScript Frontend (Vite)"] -->|"HTTP/JSON REST"| API["FastAPI Control Plane"]
    API --> EST["Complexity & Modality Estimator (Phase 1)"]
    EST --> DAG["Dynamic DAG Generator & Validator (Phase 1)"]
    DAG --> EXEC["Async DAG Executor (Phase 1)"]
    EXEC --> REG["Registered Tool & Adapter Registry"]
    REG --> ADAPTERS["Provider-Independent Model Adapters (Phase 0)"]
    REG --> TOOLS["TF-IDF Retriever / Safe Calculator / Vision Prep (Phase 1)"]
    EXEC --> CONF["Confidence Estimator & Verifier (Phase 2)"]
    CONF -->|"Low Confidence & Budget Left"| ESC["Bounded Escalation Loop (Phase 2)"]
    ESC --> DAG
    CONF -->|"Accepted or Budget Exhausted"| RESP["Final Response + Full Trace"]
    EXEC --> DB[("SQLite Telemetry Store (Phase 1)")]
    DB --> OPT["Historical Routing Optimizer (Phase 2)"]
    OPT --> EST
```

## 2. Repository Module Layout

```text
NeuroRoute-AI/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI entrypoint, CORS, lifespan, routers
│   │   ├── core/
│   │   │   ├── config.py           # Environment-backed Settings (no hardcoded secrets)
│   │   │   └── logging.py          # Structured application logging
│   │   ├── api/
│   │   │   ├── health.py           # Liveness & dependency status endpoints
│   │   │   └── models.py           # Model slot status & live connectivity testing
│   │   ├── adapters/
│   │   │   ├── base.py             # BaseModelAdapter ABC + canonical request/response schemas
│   │   │   ├── openai_compatible.py# Async REST adapter for Groq/OpenRouter/OpenAI/Ollama v1
│   │   │   ├── gemini.py           # Async REST adapter for Google Gemini API
│   │   │   ├── ollama.py           # Async REST adapter for native Ollama API
│   │   │   └── registry.py         # Resolves role slots (lightweight/advanced/vision/verifier)
│   │   ├── schemas/                # API request/response Pydantic contracts
│   │   └── db/                     # SQLite persistence layer (slated for Phase 1)
│   └── tests/                      # Pytest unit and integration tests
├── frontend/
│   ├── src/
│   │   ├── App.tsx                 # Phase 0 connectivity & health console
│   │   ├── lib/api.ts              # Typed REST client for FastAPI endpoints
│   │   └── test/                   # Vitest + React Testing Library suite
│   └── vite.config.ts
└── scripts/                        # Developer utility scripts
```

## 3. Provider-Independent Adapter Layer (Implemented in Phase 0)

Every LLM or multimodal backend implements `BaseModelAdapter`:

- **`is_configured() -> bool`**: Verifies required endpoint URL, model ID, and credentials (for non-local endpoints) without exposing secrets.
- **`generate(request: ModelRequest) -> ModelResponse`**: Executes an async model call via `httpx.AsyncClient` with explicit timeout enforcement, recording true wall-clock `latency_ms` and parsed token counts (`prompt_tokens`, `completion_tokens`, `total_tokens`).
- **`check_connectivity(prompt: str) -> ConnectivityResult`**: Executes a lightweight probe against the configured provider and returns an honest status (`connected`, `unconfigured`, `unreachable`, or `error`) without fabricating responses.

### Supported Model Slots
| Slot | Intended Role | Default Env Template Mapping |
| :--- | :--- | :--- |
| `lightweight` | Fast classification & low-complexity responses | `openai_compatible` (Groq `llama-3.1-8b-instant`) |
| `advanced` | Deep reasoning & escalation target | `openai_compatible` (Groq `llama-3.3-70b-versatile`) |
| `vision` | Multimodal image inspection | `gemini` (`gemini-2.5-flash`) |
| `verifier` | Task-specific verification & grounding checks | `gemini` (`gemini-2.5-flash`) |

All slots are runtime-configurable via `.env` and support `openai_compatible`, `gemini`, or `ollama`.

## 4. Security & Execution Boundaries

1. **Secret Isolation**: API keys are resolved server-side from environment variables (`Settings`). API responses return only `has_api_key: bool` and masked/empty secret state—never key values.
2. **SSRF Protection**: Connectivity tests target only server-configured slots (`lightweight`, `advanced`, `vision`, `verifier`), preventing client-supplied arbitrary URL probing.
3. **Timeout & Resource Guardrails**: HTTP calls enforce `NEUROROUTE_REQUEST_TIMEOUT_SECONDS`. Future DAG execution enforces `NEUROROUTE_MAX_GRAPH_NODES` and `NEUROROUTE_MAX_ESCALATIONS`.
4. **Future Phase Boundaries**:
   - **DAG Validation (Phase 1)**: Topological acyclicity check + registered tool/slot allowlist prior to execution.
   - **Safe Calculator (Phase 1)**: Python `ast` expression evaluator permitting only arithmetic literals, operators, and whitelisted math functions—zero `eval()`/`exec()`.
   - **Untrusted Input Handling (Phase 1+)**: File size/MIME checks on uploads and sanitized output rendering.
