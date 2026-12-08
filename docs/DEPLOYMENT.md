# ClarifyFlow — Production Deployment & Operations Guide

**Team:** Zero Dimension  
**Target Stack:** Vercel (Frontend Static SPA) + Render (FastAPI Python Web Service) + Supabase (Auth & PostgreSQL with RLS) + Google Gemini (Primary AI) + Groq (Fallback AI)

> **Account & Credential Status:** No live Vercel, Render, Supabase, Gemini, or Groq credentials are stored in this repository. All deployment configurations below map directly to the real repository layout, verified dependencies, and tested commands.

---

## 1. Architecture Overview

```text
Browser (HTTPS)
  ├──► Vercel Static SPA (frontend/dist/, React Router SPA rewrites)
  │      └── Authenticates directly with Supabase Auth via public VITE_SUPABASE_URL + VITE_SUPABASE_PUBLISHABLE_KEY
  └──► HTTPS Bearer JWT API Calls (VITE_API_BASE_URL)
         └──► Render FastAPI Web Service (backend/app/main.py:app)
                ├── Verifies Bearer JWT via Supabase /auth/v1/user (never trusts decoded claims blindly)
                ├── Enforces per-user rate limiting, security headers, body limits (256 KB), & CORS
                ├── Persists projects, sources, E1–E4 runs, clarifications, drafts & ledger via Supabase PostgREST + caller JWT (RLS)
                └── Invokes Gemini (primary) or Groq (fallback) server-side only (never exposed to browser)
```

---

## 2. Repository & Packaging Prerequisites

- **Repository Root**: `.`
- **Frontend Root**: `frontend/` (Node.js 20+, `package-lock.json`, Vite `7.3.x`, React `19.x`)
- **Backend Root**: `backend/` (Python `>=3.11`, tested on `3.13.5`, `backend/requirements.txt`, `backend/.python-version`)
- **Database Migrations**: `supabase/migrations/0001_*.sql` through `0007_*.sql`
- **Deployment Blueprints**: `frontend/vercel.json`, `render.yaml`, `backend/Dockerfile`, `.github/workflows/ci.yml`

---

## 3. Supabase Setup & Database Migrations (Apply First)

Apply migrations sequentially against your target Supabase PostgreSQL project **without** resetting existing data:

1. `supabase/migrations/0001_initial_projects_and_sources.sql` (`projects`, `project_sources`, `create_project_with_sources` RPC, RLS)
2. `supabase/migrations/0002_engine3_clarifications_and_decisions.sql` (`clarification_runs`, `clarification_questions`, `decision_records`, `clarification_responses`)
3. `supabase/migrations/0003_engine3_reconciliation.sql` (`reconciliation_runs`, `reconciliation_proposals`, `working_draft_requirements`, `draft_requirement_revisions`)
4. `supabase/migrations/0004_engine4_project_briefs.sql` (`project_briefs`, `project_brief_revisions`)
5. `supabase/migrations/0005_security_and_integrity_hardening.sql` (revokes `anon` table access, locks function `search_path`, enforces cross-project triggers & composite indexes)
6. `supabase/migrations/0006_persistent_extraction_ambiguity_workflow.sql` (`extraction_runs`, `ambiguity_runs`, `workflow_run_ledger` + RLS & source-staleness triggers)
7. `supabase/migrations/0007_audit_remediation_integrity_and_rpcs.sql` (`workflow_run_ledger` PK fix, `mark_project_analysis_stale()` fix, `clarification_questions` columns, cross-project triggers, and 4 `SECURITY INVOKER` atomic RPCs)

**Applying via Supabase CLI (linked to target project):**
```powershell
supabase db push
```
Or paste each file in strict `0001` -> `0007` order into Supabase Dashboard **SQL Editor**.

### Supabase Authentication Redirect Configuration
In Supabase Dashboard → **Authentication** → **URL Configuration**:
- **Site URL**: `https://<your-vercel-domain>`
- **Redirect URLs**:
  - `https://<your-vercel-domain>/**`
  - `https://<your-vercel-preview-pattern>.vercel.app/**` (only if preview auth testing is intended against staging)
  - Keep `http://localhost:5173/**` only in non-production development projects.

---

## 4. Backend Hosting Setup (Render or Container)

### Option A: Render Web Service (Recommended via `render.yaml`)
- **Root Directory**: `backend`
- **Runtime**: Python (`backend/.python-version` = `3.13`)
- **Build Command**: `pip install --upgrade pip && pip install -r requirements.txt`
- **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers`
- **Health Check Path**: `/api/health/ready`

### Option B: Container (`backend/Dockerfile`)
```powershell
docker build -t clarifyflow-backend ./backend
docker run -p 8000:8000 --env-file ./backend/.env clarifyflow-backend
```

---

## 5. Frontend Hosting Setup (Vercel)

Using `frontend/vercel.json`:
- **Framework Preset**: Vite
- **Root Directory**: `frontend`
- **Install Command**: `npm ci`
- **Build Command**: `npm run build`
- **Output Directory**: `dist`
- **SPA Client Routing**: Rewrites `/(.*)` to `/index.html` while preserving built files in `/assets/*` with immutable cache headers and defensive security headers (`X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`).

---

## 6. Environment Variable Inventory

### Backend (`backend/.env` / Render Dashboard — Server-Side Secrets)
| Variable | Production Value | Secret? | Notes |
| :--- | :--- | :--- | :--- |
| `ENVIRONMENT` | `production` | No | Enforces fail-secure boot & disables `/docs` |
| `STORAGE_BACKEND` | `supabase` | No | Startup fails if set to `memory` in prod |
| `ENABLE_API_DOCS` | `false` | No | Keeps `/docs`, `/redoc`, `/openapi.json` off |
| `CORS_ORIGINS` | `https://<your-frontend-domain>` | No | Exact comma-separated HTTPS origins (wildcard `*` rejected) |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` | No | Must use `https://` in prod/staging |
| `SUPABASE_PUBLISHABLE_KEY` | `<supabase-publishable-key>` | Semi-public | Used with caller's `Bearer` JWT for PostgREST RLS |
| `AI_PRIMARY_PROVIDER` | `gemini` | No | Startup fails if `mock` in prod/staging |
| `AI_FALLBACK_PROVIDER` | `groq` | No | Optional fallback on retryable primary outage |
| `AI_ENABLE_FALLBACK` | `true` | No | Controlled fallback for transient primary errors |
| `AI_MOCK_MODE` | `false` | No | Startup fails if `true` in prod/staging |
| `GEMINI_API_KEY` | `<server-secret>` | **YES** | Server-only; never expose in frontend or logs |
| `GROQ_API_KEY` | `<server-secret>` | **YES** | Server-only fallback provider credential |
| `MAX_REQUEST_BODY_BYTES` | `262144` | No | Rejects >256 KB payloads with JSON `413` |
| `RATE_LIMIT_ENABLED` | `true` | No | Sliding-window per-user throttling (`429` + `Retry-After`) |

### Frontend (`frontend/.env.local` / Vercel Build Env — Public Only)
| Variable | Value | Secret? | Notes |
| :--- | :--- | :--- | :--- |
| `VITE_API_BASE_URL` | `https://<your-render-backend-domain>` | No | Trailing slash stripped automatically |
| `VITE_SUPABASE_URL` | `https://<project-ref>.supabase.co` | No | Public Supabase auth URL |
| `VITE_SUPABASE_PUBLISHABLE_KEY` | `<supabase-publishable-key>` | No | Public Supabase anon/publishable key only |

> **CRITICAL:** Never add `GEMINI_API_KEY`, `GROQ_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, or `DATABASE_URL` as `VITE_*` variables.

---

## 7. CORS & Production Fail-Secure Behavior

- FastAPI rejects startup in `production` or `staging` if:
  - `STORAGE_BACKEND=memory`
  - `AI_MOCK_MODE=true` or `AI_PRIMARY_PROVIDER=mock`
  - `CORS_ORIGINS` is empty or contains `*`
  - `SUPABASE_URL` does not start with `https://`
- Allowed CORS headers are restricted to `Authorization`, `Content-Type`, `Accept`, `X-Request-Id`.
- HTTP responses include `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Cache-Control: no-store` on `/api/*`, and `Strict-Transport-Security` in `production`/`staging`.

---

## 8. Preflight, CI/CD, & Local Verification Commands

```powershell
# Backend lint, full suite, & preflight check
cd backend
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\pytest.exe -q
.\.venv\Scripts\python.exe scripts\preflight_check.py
# Before deploying live with real backend/.env:
# .\.venv\Scripts\python.exe scripts\preflight_check.py --strict-env

# Frontend typecheck, lint, tests, & production build
cd frontend
npm run typecheck
npm run lint
npm run test
npm run build
```

Automated GitHub Actions CI is defined in `.github/workflows/ci.yml` targeting `push` / `pull_request` on `main`.

---

## 9. Hosting Limitations, Cold Starts, & Operations

- **Cold starts / idle spin-down**: Free-tier Render web services sleep after ~15 minutes of inactivity and may take 30–60s on first wake. Frontend AI request timeouts are set to 50–55s (`frontend/src/api/projects.ts`).
- **Single-instance rate limit & in-flight locks**: Keep Render web concurrency to a single worker unless paired with shared gateway rate limiting; workflow history (`workflow_run_ledger`) and E1–E4 runs survive container restarts in PostgreSQL, while in-flight coalescing futures reset safely on restart without deadlocking projects.
- **No-secret health probes**: Configure Render health checks on `GET /api/health/ready`. Never point automated liveness probes at `/api/health/ai` or inference routes.

---

## 10. Troubleshooting & Rollback Plan

### Common Errors
- **Browser CORS error**: Confirm Render `CORS_ORIGINS` matches Vercel exact origin (`https://...` without trailing slash).
- **401 Unauthorized after login**: Verify Vercel `VITE_SUPABASE_URL` and Render `SUPABASE_URL` point to the identical Supabase project and migrations `0001`–`0007` are applied.
- **503 Database unavailable / RLS errors**: Verify `supabase_url` uses HTTPS and all 7 SQL migrations ran cleanly.
- **Vite client-route 404 on refresh**: Verify Vercel Root Directory is `frontend/` so `frontend/vercel.json` rewrites are active.

### Rollback Procedure
1. **Frontend (Vercel)**: Promote the previous known-good deployment cleanly in Vercel Deployments UI (`Instant Rollback`).
2. **Backend (Render)**: Trigger manual redeploy of the prior verified Git commit SHA / release in Render Dashboard.
3. **Database (Supabase)**: Migrations `0001`–`0007` are strictly additive. Never run destructive `DROP TABLE` / `supabase db reset` on production; fix forward via a new migration if schema adjustment is required after restoring application code.
