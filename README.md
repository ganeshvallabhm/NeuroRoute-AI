# NeuroRoute AI

**Self-Optimizing AI Inference Architecture**  
*SpectoV National Hackathon 2026 — Artificial Intelligence Track (`SNH-AI-02`)*

NeuroRoute AI is an adaptive inference infrastructure platform that dynamically compiles and executes directed acyclic computational graphs (DAGs) per query—combining lightweight/advanced models, vision models, retrieval, deterministic tools, confidence estimation, bounded escalation, and historical performance optimization.

---

## Current Status

**Phase 0 (Foundation & Connectivity)** is established with:
- FastAPI backend skeleton with `/health` and `/api/v1/health` endpoints.
- Provider-independent async model adapter layer (`OpenAICompatibleAdapter`, `GeminiAdapter`, `OllamaAdapter`) and `AdapterRegistry`.
- Model configuration status and real live connectivity probing (`GET /api/v1/models/status`, `POST /api/v1/models/test-connectivity`).
- Minimal React + TypeScript + Vite + Tailwind CSS connectivity console.
- Automated `pytest` and `vitest` test suites.

See [DEVELOPMENT_STATUS.md](./DEVELOPMENT_STATUS.md) and [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md) for current progress and upcoming phases.

---

## Quick Start (Windows / PowerShell)

### 1. Configure Environment Variables

Copy `.env.example` to `.env` in the repository root and set credentials for any provider(s) you wish to test (for example `GROQ_API_KEY`, `GEMINI_API_KEY`, or a running local `OLLAMA_BASE_URL`):

```powershell
Copy-Item .env.example .env
```

> **Note**: Never commit `.env`. Leaving keys blank is safe; NeuroRoute will honestly report unconfigured slots without fabricating responses.

### 2. Backend Setup & Run

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify backend health at `http://127.0.0.1:8000/api/v1/health`.

### 3. Frontend Setup & Run

In a second terminal:

```powershell
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173` (or `http://localhost:5173`) to inspect live backend health and run model connectivity checks.

### 4. Run Automated Tests

```powershell
# Backend tests
cd backend
.\.venv\Scripts\python.exe -m pytest

# Frontend tests
cd ..\frontend
npm test
```

---

## Project Documentation

- [AGENTS.md](./AGENTS.md) — Engineering rules, invariants, security boundaries, and AI session workflow.
- [PROJECT_SPEC.md](./PROJECT_SPEC.md) — Official problem mapping and system requirements.
- [ARCHITECTURE.md](./ARCHITECTURE.md) — Component topology, adapter contracts, and boundaries.
- [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md) — Phased roadmap toward December 6, 2026 submission.
- [DEVELOPMENT_STATUS.md](./DEVELOPMENT_STATUS.md) — Live phase status, test logs, and known gaps.
- [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md) — Attributions for libraries, models, and AI tools.
