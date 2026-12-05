# ClarifyFlow

**ClarifyFlow** is an AI-assisted requirements discovery, clarification, verification, and project brief generation platform built by **Team Zero Dimension**.

It helps freelancers and small development teams convert informal client requests (messages, emails, call notes, and meeting discussions) into structured, evidence-backed, editable project briefs while strictly separating client-confirmed facts from freelancer notes and AI proposals.

---

## Architecture Overview (Prompt 1 Foundation)

```text
ClarifyFlow/
├── backend/                  # Python + FastAPI backend (independently deployable)
│   ├── app/
│   │   ├── api/              # Versioned /api router and health endpoint
│   │   ├── core/             # Pydantic settings, structured logging, error handlers
│   │   ├── db/               # Repository abstraction (future Supabase PostgreSQL)
│   │   ├── engines/          # 4 isolated AI engine boundaries
│   │   ├── orchestration/    # AnalysisPipeline boundary coordinating Engines 1–4
│   │   ├── providers/        # AIProvider abstraction (Gemini, Groq, Mock)
│   │   ├── schemas/          # Shared Pydantic data contracts
│   │   └── main.py           # FastAPI app factory & CORS setup
│   ├── tests/                # Pytest test suite
│   ├── .env.example
│   ├── pyproject.toml
│   └── requirements.txt
└── frontend/                 # React + TypeScript + Vite + Tailwind CSS
    ├── src/
    │   ├── api/              # Fetch API client & health endpoint client
    │   ├── config/           # Public VITE_* environment config
    │   ├── features/         # Feature modules (currently connectivity check)
    │   ├── shared/           # Shared layout shell & reusable UI primitives
    │   ├── styles/           # Design tokens & Tailwind CSS setup
    │   ├── types/            # Shared TypeScript API contracts
    │   └── tests/            # Vitest + Testing Library suite
    ├── .env.example
    └── package.json
```

### Four AI Engine Boundaries (`backend/app/engines/`)

1. **Engine 1 — Requirement Extraction** (`extraction.py`)
2. **Engine 2 — Ambiguity Detection** (`ambiguity.py`)
3. **Engine 3 — Clarification Intelligence** (`clarification.py`)
4. **Engine 4 — Project Brief Generation** (`brief.py`)

In Prompt 1, these modules define typed input/output contracts and provider-agnostic interfaces (`AIProvider`). Real AI processing and database persistence are intentionally deferred to subsequent prompts.

---

## Local Development Setup

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env   # Optional for Prompt 1; safe defaults are built in
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

- Health endpoint: `http://localhost:8000/api/health`
- OpenAPI docs: `http://localhost:8000/docs`

Run backend checks:

```powershell
cd backend
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\pytest.exe -v
```

### 2. Frontend (React + Vite)

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local   # Optional; defaults to http://localhost:8000
npm run dev
```

- Frontend URL: `http://localhost:5173`

Run frontend checks:

```powershell
cd frontend
npm run typecheck
npm run lint
npm run test
npm run build
```

---

## Environment Configuration & Security

- **Backend (`backend/.env.example`)**: `APP_NAME`, `APP_VERSION`, `ENVIRONMENT`, `LOG_LEVEL`, `STORAGE_BACKEND` (`memory` for local dev/tests or `supabase` for persistent PostgreSQL), `CORS_ORIGINS`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`, `AI_PROVIDER`, `GEMINI_API_KEY`, `GROQ_API_KEY`.
- **Frontend (`frontend/.env.example`)**: `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`. Never expose `SUPABASE_SERVICE_ROLE_KEY`, database passwords, or AI keys in `VITE_*` variables.
- **Database Migrations (`supabase/migrations/`)**: Run `0001_initial_projects_and_sources.sql` against your Supabase development project before enabling `STORAGE_BACKEND=supabase` (see [supabase/README.md](supabase/README.md)).
