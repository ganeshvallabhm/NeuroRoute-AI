# THIRD_PARTY_NOTICES.md — Third-Party Libraries, Models, and Tooling Disclosures

This document discloses third-party open-source packages, model providers/IDs, and AI-assisted development tools used in **NeuroRoute AI** (SpectoV National Hackathon 2026 — SNH-AI-02).

## 1. Backend Frameworks & Libraries (Python 3.13.12)

| Component | Installed Version | Purpose | License |
| :--- | :--- | :--- | :--- |
| Python | 3.13.12 | Runtime language | PSF License |
| FastAPI | 0.165.0 | Async REST API framework | MIT License |
| Uvicorn | 0.55.0 | ASGI server | BSD-3-Clause License |
| Pydantic | 2.14.4 | Schema validation | MIT License |
| pydantic-settings | 2.16.3 | Environment configuration | MIT License |
| httpx | 0.29.0 | Async HTTP client for model adapters | BSD-3-Clause License |
| python-dotenv | 1.2.4 | `.env` file loading support | BSD-3-Clause License |
| SQLAlchemy | 2.1.9 | Lightweight SQLite ORM and transaction management | MIT License |
| pypdf | 5.9.0 | Lightweight pure-Python PDF text extraction | BSD-3-Clause License |
| Pillow | 11.3.0 | PNG/JPEG format, integrity, and dimension validation | HPND License |
| python-multipart | 0.0.34 | FastAPI multipart file upload parsing | Apache-2.0 License |
| Pytest | 8.4.2 | Backend unit and integration testing | MIT License |
| pytest-asyncio | 0.26.0 | Async test support for Pytest | Apache-2.0 License |

## 2. Frontend Frameworks & Libraries (Node.js v24.12.0)

| Component | Installed Version | Purpose | License |
| :--- | :--- | :--- | :--- |
| React & React DOM | 19.3.1 | UI component library | MIT License |
| Vite | 6.4.6 | Frontend build tool and dev server | MIT License |
| `@vitejs/plugin-react` | 4.7.0 | React Fast Refresh / JSX plugin | MIT License |
| TypeScript | 5.9.3 | Static type checking | Apache-2.0 License |
| Tailwind CSS & `@tailwindcss/vite` | 4.3.5 | Utility-first CSS styling | MIT License |
| Vitest | 3.2.7 | Frontend test runner | MIT License |
| `@testing-library/react` | 16.3.3 | React UI testing utilities | MIT License |
| `@testing-library/jest-dom` | 6.9.1 | DOM assertion matchers | MIT License |
| jsdom | 26.1.0 | DOM environment for Vitest tests | MIT License |
| `@xyflow/react` | 13.0.3 | Interactive workflow graph visualization | MIT License |
| `recharts` | 3.11.3 | Prepared chart and telemetry visualization support | MIT License |
| `lucide-react` | 1.86.0 | Interface icons | ISC License |
| Lovable AI-assisted design | Exported design source | Neural Command Center visual shell and design tokens; adapted manually into the existing Vite frontend | Lovable terms of use |

## 3. Configurable External / Local Model Providers & Model IDs

NeuroRoute AI is provider-independent and bundles no proprietary model weights. Default `.env.example` templates and verified Free Tier configurations reference:
- **Google Gemini API** (`gemini-3.5-flash-lite`, `gemini-3-flash-preview`, plus compatible discovered free-tier options such as `gemini-flash-lite-latest` and `gemma-4-26b-a4b-it`) — user supplies own free-tier/paid `GEMINI_API_KEY`.
- **Groq OpenAI-Compatible API** (`llama-3.1-8b-instant`, `llama-3.3-70b-versatile`) — optional user-supplied `GROQ_API_KEY`.
- **OpenRouter / OpenAI-Compatible Endpoints** — optional user-configured endpoints.
- **Ollama** — optional open-source local model runner (`http://localhost:11434`).

## 4. AI Development Tools Disclosure

- Architecture scaffolding, code generation, documentation drafting, and automated test implementation in this workspace are AI-assisted (Google Antigravity AI coding assistant) under developer supervision and review, per SpectoV National Hackathon 2026 project rules.
- Lovable AI-assisted design tooling supplied the premium Neural Command Center visual prototype. Only compatible presentation components and styles were adapted into NeuroRoute; Lovable mock data, its TanStack routing, Lovable Cloud, authentication, and payment functionality were not imported.
