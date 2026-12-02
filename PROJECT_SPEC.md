# PROJECT_SPEC.md — NeuroRoute AI

## 1. Overview

- **Project Name**: NeuroRoute AI
- **Event**: SpectoV National Hackathon 2026
- **Track**: Artificial Intelligence
- **Problem Statement ID**: SNH-AI-02
- **Problem Title**: Self-Optimizing AI Inference Architecture
- **Participation**: Individual

Modern AI applications typically route every query—whether a trivial greeting, an arithmetic question, a document lookup, an image analysis task, or a multi-step reasoning challenge—through the same fixed model pipeline. This wastes compute, increases latency and cost on easy inputs, and still under-verifies high-stakes or multi-modal requests.

**NeuroRoute AI** is an adaptive enterprise inference platform that dynamically compiles and executes a bespoke Directed Acyclic Graph (DAG) per input, validates outputs, estimates confidence from verifiable signals, escalates automatically within strict budgets when confidence is low, and continuously improves future routing decisions using historical execution telemetry.

## 2. Core Pipeline Architecture

```text
Input (Text / Optional Image / Optional Context Docs)
  │
  ▼
[1] Complexity & Modality Estimator
  │  Classifies difficulty, modality (text/vision), retrieval need,
  │  math/tool need, and verification criticality.
  ▼
[2] Dynamic Model/Tool DAG Generator + Validator
  │  Constructs an executable DAG from registered components & model slots.
  │  Validates acyclicity, node limits, tool allowlists, and budget caps.
  ▼
[3] Asynchronous DAG Execution Engine
  │  Runs independent branches concurrently (asyncio), tracking per-node
  │  latency, token usage, cost, and real execution status.
  ▼
[4] Confidence Estimator & Task-Specific Verifier
  │  Computes grounded confidence from deterministic tool checks,
  │  retrieval grounding, and optional verifier-model review.
  ▼
[5] Bounded Escalation / Termination Controller
     Terminates with trace if confidence & budget criteria are met;
     otherwise escalates once/twice to stronger model/verifier path.
```

## 3. Functional Requirements

### 3.1 Provider-Independent Model Adapter Layer (Phase 0)
- Unified async `BaseModelAdapter` interface supporting:
  - OpenAI-compatible REST endpoints (Groq, OpenRouter, OpenAI, LM Studio, Ollama `/v1`).
  - Google Gemini REST API (`generateContent`).
  - Native Ollama REST API (`/api/chat`, `/api/tags`).
- Distinct configurable model slots: `lightweight`, `advanced`, `vision`, `verifier`.
- Real connectivity test mechanism reporting true configured/reachable/latency status without fabricating results.

### 3.2 Complexity Estimator (Phase 1)
- Lightweight, low-latency classification (rule + heuristic + optional lightweight classifier) extracting:
  - Complexity score & tier (`simple`, `moderate`, `complex`).
  - Modality requirements (`has_image` -> vision node).
  - Tool requirements (mathematical expressions -> safe calculator node; knowledge-base queries -> TF-IDF retriever node).
  - Recommended compute budget & verification requirement.

### 3.3 Dynamic DAG Generation & Validation (Phase 1)
- Generates typed DAG JSON (`nodes`, `edges`, `budget`, `routing_rationale`).
- Supports multi-node workflows (e.g., `[Retriever || Calculator] -> Synthesizer Model -> Verifier`).
- Strict pre-execution validator rejecting cycles, unknown tools, disallowed slots, or node counts above `NEUROROUTE_MAX_GRAPH_NODES`.

### 3.4 Registered Computational Components (Phase 1)
At least three genuine non-trivial components beyond a single model call:
1. **Lightweight & Advanced/Vision LLM Adapters** (real model inference).
2. **TF-IDF Document Retriever** (lightweight in-memory / scikit-learn or pure-Python TF-IDF over uploaded/indexed workspace docs).
3. **Safe Deterministic Calculator** (AST-based arithmetic & math functions with strict node allowlist—zero `eval()`).
4. **Task-Specific Verifier** (cross-checks factual grounding, math consistency, or schema/constraint compliance).

### 3.5 Confidence Estimation & Automatic Escalation (Phase 2)
- Grounded confidence calculation combining:
  - Deterministic check pass/fail (e.g., calculator verification).
  - Retrieval coverage / similarity scores when retrieval ran.
  - Verifier model score/verdict when verification ran.
  - Response structural completeness & error signals.
- Bounded escalation (`<= NEUROROUTE_MAX_ESCALATIONS`) automatically routes failed/low-confidence executions from lightweight to advanced + verifier path, recording full trace provenance.

### 3.6 Historical Performance Optimizer & Observability (Phase 2–3)
- SQLite persistence of every inference run, DAG topology, per-node timings, tokens, estimated USD cost, confidence, and escalation history.
- Historical router reads aggregated past metrics by query category/complexity to adjust initial routing thresholds and preferred model slots.
- Interactive frontend dashboard using React Flow (live/recorded DAG visualization), Recharts (cost, latency, confidence, routing distribution), and trace explorer.

### 3.7 Benchmarking & Honest Trade-off Analysis (Phase 4)
- Automated evaluation runner comparing:
  - **Baseline A**: Fixed Lightweight Pipeline (always cheap/fast model).
  - **Baseline B**: Fixed Advanced Pipeline (always large model + full path).
  - **NeuroRoute Adaptive Pipeline**: Dynamic DAG + confidence + bounded escalation.
- Reports real observed latency, token/USD cost, pass/accuracy rate on curated eval tasks, and escalation overhead—explicitly highlighting cases where fixed pipelines win or where adaptive overhead is a trade-off.

## 4. Non-Functional Requirements

- Runs smoothly on Windows with ~8 GB RAM.
- Clean startup via two commands (`uvicorn` + `vite`) or helper script.
- Full test coverage on core logic (Pytest + Vitest) and live verification.
- Zero leaked credentials; transparent third-party attribution.
