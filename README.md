# ClarifyFlow

**AI-Assisted Client Requirement Discovery, Clarification, Verification & Project Brief Platform**  
**Team:** Zero Dimension (Six Members) · **Hackathon Stage:** Round 2 — The Build

---

## Overview

Freelancers and product engineering teams routinely receive fragmented client input—a short email, an informal phone call, and rough meeting notes—before writing code. Generic AI chat tools collapse that ambiguity into confident guesswork, creating scope creep, unapproved assumptions, and missed edge cases.

**ClarifyFlow** turns fragmented client inputs into structured, verifiable, versioned Project Briefs through a four-engine workflow that preserves **source provenance**, exposes **ambiguity**, tracks **decision ownership**, and keeps **client-approved deliverables** strictly separate from unapproved drafts.

---

## Core Engineering Principles

1. **Evidence-Anchored Extraction:** Every requirement candidate links directly to a quoted excerpt (`quoted_text`) and source provenance (`client_direct` vs. `freelancer_meeting_notes`).
2. **Processing Is Never Client Approval:** Completing Engine 1 or Engine 2 (`Confirmed` wording) means clarity in text—not client sign-off.
3. **No Fabricated Client Approval:** `deliverables_filter.py` restricts `confirmed_deliverables` strictly to verified `client_approved` items; unapproved specs, meeting notes, and `Developer Will Recommend` proposals remain clearly labeled **Preliminary Deliverables — Awaiting Approval**.
4. **Explicit Decision Ownership:** Engine 3 separates open gaps into `Client Will Specify`, `Developer Will Recommend`, `Decide Later`, and `Not Required` (with recorded rationale).
5. **Upstream Change & Staleness Protection:** Editing sources automatically flags downstream Engines 1–4 artifacts as stale and blocks stale brief mutations (`409 STALE_BRIEF` / stale stage errors).

---

## Four-Engine AI Pipeline

| Stage | Engine | Core Responsibility |
|---|---|---|
| **Intake** | Project & Source Intake | Capture project metadata, category, written client requests, and manually entered phone/virtual/in-person meeting notes (`MAX_SOURCES_PER_PROJECT = 25`). |
| **Engine 1** | Requirement Extraction | Extract `requirement`, `tentative`, and `exclusion` candidates anchored to verified source substrings via `EvidenceVerifier`. |
| **Engine 2** | Ambiguity & Gap Analysis | Classify extracted requirements into `Confirmed` vs. `Unclear`, run category-aware missing-decision checklists, and flag cross-source contradictions. |
| **Engine 3** | Clarification & Reconciliation | Generate prioritized clarification questions (`Blocking`, `Important`, `Preference`), assign Decision Ownership, interpret client replies, and preview Before/After draft reconciliation diffs. |
| **Engine 4** | Project Brief Generation | Assemble editable, versioned, optimistically locked (`expected_revision`) Project Briefs keeping approved deliverables, preliminary deliverables, exclusions, and open questions strictly separated. |

---

## Technology Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS (`--cf-*` design system tokens with light/dark themes and WCAG 2.2 AA navigation/focus practices)
- **Backend:** Python, FastAPI, Pydantic v2, Uvicorn ASGI
- **AI Providers:** Gemini (primary), Groq (fallback), deterministic `MockProvider` (CI/offline demo mode)
- **Database & Auth:** Supabase Auth + PostgreSQL with Row Level Security (`0001`–`0006` migrations forwarding caller JWTs over PostgREST), plus `InMemoryProjectRepository` for isolated offline testing
- **Deployment & CI:** GitHub Actions (`.github/workflows/ci.yml`), Vercel (`frontend/vercel.json`), Render (`render.yaml`), Docker (`backend/Dockerfile`)

---

## Repository Structure

```text
ClarifyFlow/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI router & health/project endpoints
│   │   ├── core/           # Fail-secure settings, JWT auth, ASGI security, rate limiting
│   │   ├── db/             # In-memory & Supabase PostgREST caller-JWT stores
│   │   ├── engines/        # Engines 1–4 core domain modules & reconciliation
│   │   ├── orchestration/  # Single-flight workflow ledger & pipeline helpers
│   │   ├── prompts/        # Delimited untrusted-source prompt templates
│   │   ├── providers/      # Gemini, Groq & Mock providers + JSON schema repair
│   │   ├── schemas/        # Strict Pydantic contracts & editable allow-lists
│   │   └── services/       # Workflow orchestration, verification & filtering services
│   ├── fixtures/           # Deterministic test & smoke fixtures
│   ├── scripts/            # Deployment preflight check script (`preflight_check.py`)
│   └── tests/              # Automated backend & E2E demo test suite
├── frontend/
│   └── src/
│       ├── api/            # Typed fetch client with timeout/session cleanup
│       ├── config/         # Categories, env flags & navigation config
│       ├── features/       # Auth, Intake, Extraction, Ambiguity, Clarifications, Briefs, Workflow
│       ├── pages/          # Route-level pages & gated component showcase
│       ├── shared/         # Reusable accessible UI kit & AppShell layout
│       ├── styles/         # Light/dark `--cf-*` CSS variables
│       └── tests/          # Vitest + Testing Library unit & integration suites
├── supabase/
│   └── migrations/         # SQL schema, RLS policies & hardening migrations (0001–0006)
├── docs/                   # Architecture, API, Database, AI Engines, Demo & QA documentation
├── SECURITY_AND_PRODUCTION.md
└── render.yaml
```

---

## Quick Local Setup (Windows PowerShell)

### 1. Configure Environment Templates
Copy example files if overriding defaults (never commit real `.env` files):
```powershell
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env.local
```
For offline local demos without Supabase or live LLM keys, set in `backend\.env`:
```env
ENVIRONMENT=development
STORAGE_BACKEND=memory
AI_PRIMARY_PROVIDER=mock
AI_MOCK_MODE=true
```

### 2. Run Backend (`http://127.0.0.1:8000`)
```powershell
cd backend
.\.venv\Scripts\python.exe scripts\preflight_check.py
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

### 3. Run Frontend (`http://127.0.0.1:5173`)
```powershell
cd frontend
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

---

## Verification & Testing Commands

```powershell
# Backend lint, preflight & full test suite
cd backend
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\python.exe scripts\preflight_check.py
.\.venv\Scripts\pytest.exe -v

# Frontend typecheck, lint, unit/integration suite & production bundle
cd ..\frontend
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run test
npm.cmd run build
```

---

## Documentation Index

| Document | Description |
|---|---|
| [Architecture Guide](docs/architecture.md) | System overview, layered frontend/backend architecture & trust boundaries |
| [AI Engines Reference](docs/AI_ENGINES.md) | Engines 1–4 orchestration, verification rules & provider management |
| [API Reference](docs/API.md) | FastAPI route catalog, Pydantic payloads & error codes |
| [Database & RLS Schema](docs/DATABASE.md) | PostgreSQL tables, caller-JWT PostgREST stores & migrations `0001`–`0006` |
| [Deployment Guide](docs/DEPLOYMENT.md) | Render + Vercel + Supabase cloud deployment & CI/CD setup |
| [Security & Production Guide](SECURITY_AND_PRODUCTION.md) | ASGI security headers, payload caps, rate limits, auth & RLS hardening |
| [Frontend UI/UX Checklist](frontend/UI_UX_QUALITY_CHECKLIST.md) | Design tokens, accessibility (WCAG 2.2 AA) & responsive checks |
| [Live Demo Script](docs/DEMO_SCRIPT.md) | 4-minute hackathon stage script (`Clothing E-commerce Website`) |
| [Extended Technical Walkthrough](docs/DEMO_EXTENDED.md) | 12-stage deep-dive walkthrough including staleness & isolation |
| [Demo Operator Runbook](docs/DEMO_RUNBOOK.md) | Pre-demo verification, copy-paste inputs & fallback recovery steps |
| [Team Handoff Guide](docs/TEAM_HANDOFF.md) | Role-based 6-member ownership map & test commands |
| [Judge Q&A Preparation](docs/JUDGE_QA.md) | 21 prepared answers aligned strictly with verified system capabilities |
| [Known Limitations](docs/KNOWN_LIMITATIONS.md) | Honest separation between verified local state, credential blockers & MVP boundaries |
| [Test & Verification Report](docs/TEST_REPORT.md) | Complete observed test counts, timings, bundle audit & verification log |

---

## Honest Verification Scope Notice

All frontend unit/integration tests, backend API/security/store tests, and the official **Clothing E-commerce Website** end-to-end suite pass locally using `InMemoryProjectRepository`, `httpx.MockTransport` Supabase contract mocks, and deterministic `MockProvider`. **Live Gemini/Groq network inference, live Supabase cloud execution, and live public Vercel/Render URLs** require runtime cloud credentials/accounts not configured in this build workspace and have not yet been executed against external cloud endpoints.
