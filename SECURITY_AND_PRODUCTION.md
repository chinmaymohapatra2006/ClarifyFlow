# ClarifyFlow — Security Threat Model, Production Readiness, & Configuration Guide

**Team:** Zero Dimension  
**Scope:** Prompt 18 Security Hardening, Reliability, Performance, and Pre-Deployment Verification

---

## 1. Security Threat Model

### Assets Protected
- User accounts and Supabase Auth Bearer JWT sessions.
- Private project records (`projects`), written client requests, and freelancer call/meeting notes (`project_sources`).
- Engine 1–3 intermediate artifacts (requirements, evidence links, ambiguity assessments, clarification questions, responses, decision ownership, reconciliation proposals, working drafts).
- Engine 4 versioned `ProjectBrief` documents and revision history.
- Server-only secrets (`GEMINI_API_KEY`, `GROQ_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`).

### Threats & Implemented Controls

| Threat Vector | Implemented Control | Location |
| :--- | :--- | :--- |
| Unauthenticated API access in persistent mode | `get_current_user` requires Bearer JWT verified via Supabase Auth `/auth/v1/user` (never trusting unverified JWT claims); memory mode rejected in `production`/`staging` and on `/api/projects` listing unless dev/test. | `backend/app/core/auth.py`, `backend/app/core/config.py` |
| Cross-user IDOR (`User A` accessing `User B` projects/sources/clarifications/briefs) | Every repository/store call scopes by verified `owner_id` (memory stores key by `(owner_id, project_id)`), and Supabase adapters pass caller JWTs so PostgreSQL RLS enforces `owner_id = auth.uid()`. Unauthorized project lookups return uniform `404` rather than leaking existence. | `backend/app/db/memory.py`, `supabase_repo.py`, `clarification_store.py`, `reconciliation_store.py`, `brief_store.py`, `supabase/migrations/0001..0005` |
| Cross-project child-record linking / RLS tampering | Migrations enable & force RLS on all 12 PostgreSQL tables, revoke `anon` grants, set `search_path = pg_catalog, public`, and add cross-project triggers (`enforce_clarification_same_project`, `enforce_brief_revision_same_project`, `enforce_reconciliation_same_project`). | `supabase/migrations/0005_security_and_integrity_hardening.sql` |
| Client-side leftover project session after logout / 401 / account switch | `AuthContext` clears `clarifyflow_active_project_v1` from `sessionStorage` on `signOut` and HTTP `401`; `ActiveProjectContext` clears active project summary on logout or user-ID switch. | `frontend/src/features/auth/AuthContext.tsx`, `frontend/src/features/project-intake/ActiveProjectContext.tsx` |
| AI prompt injection & fabricated client approval | `sanitize_source_text` strips ASCII control chars and neutralizes case-insensitive `<untrusted_client_source>` delimiters; `PromptTemplate.build_request` wraps source inputs in `<untrusted_client_source>` tags; schema validators & DB check constraints forbid AI/draft entities from claiming `approval_state='approved'`. | `backend/app/prompts/base.py`, `backend/app/schemas/*.py`, `backend/app/engines/brief_wording.py` |
| AI quota exhaustion & endpoint abuse | `SlidingWindowRateLimiter` (LRU-bounded per verified `user_id`) throttles AI (`20 req/60s`), write (`60 req/60s`), and read (`180 req/60s`) endpoints with HTTP `429` + `Retry-After`. `AIProviderManager` adds `max_input_chars`, `max_input_messages`, bounded concurrency semaphore, and single-flight coalescing. | `backend/app/core/rate_limit.py`, `backend/app/api/router.py`, `backend/app/providers/manager.py` |
| Oversized payloads, path manipulation, clickjacking, MIME sniffing | `SecurityHardeningMiddleware` enforces `MAX_REQUEST_BODY_BYTES` (default 256 KB, `413` JSON), validates `/api/projects/...` segments (`^[A-Za-z0-9_-]{1,64}$`), sanitizes `X-Request-Id`, sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store` on `/api/*`, and HSTS in `production`/`staging`. | `backend/app/core/security.py`, `backend/app/main.py` |
| Secret leakage in frontend / logs / error JSON | `VITE_*` contains only public API URL, Supabase URL, and Supabase publishable key; `/api/health` and `/api/health/ready` never expose keys; OpenAPI `/docs`/`/redoc` disabled automatically in `production`; production build sets `sourcemap: false` and gates `/dev/components` behind `DEV || MODE === "test"`. | `frontend/src/config/env.ts`, `frontend/vite.config.ts`, `frontend/src/App.tsx`, `backend/app/api/routes/health.py` |

### Documented Architectural Boundaries & Residual Limitations
- **Persistence scope in Supabase mode**: Projects (`projects`), Sources (`project_sources`), Engine 1 (`extraction_runs`), Engine 2 (`ambiguity_runs`), Engine 3 (`clarification_*`, `decision_records`, `reconciliation_*`, `working_draft_requirements`, `draft_requirement_revisions`), Engine 4 (`project_briefs`, `project_brief_revisions`), and workflow execution history (`workflow_run_ledger`) persist in Supabase PostgreSQL under Row Level Security across migrations `0001` through `0006`. Only short-lived in-flight coalescing futures and active single-process lock coordination remain per-instance so backend restarts never leave phantom locks.
- **Rate limiter scope**: `SlidingWindowRateLimiter` protects a single backend process. Multi-replica deployments should add ingress/edge rate limiting.
- **In-flight workflow cancellation**: Interrupting a running workflow request triggers non-yielding `release_aborted_operation_sync` so project workflow locks do not stay stuck in `409 CONCURRENT_WORKFLOW_OPERATION`.

---

## 2. Release-Blocker Policy (Production)

Release MUST be blocked if any of the following fail:
1. `ENVIRONMENT=production` starts with `STORAGE_BACKEND=memory`, `AI_MOCK_MODE=true`, `AI_PRIMARY_PROVIDER=mock`, wildcard `CORS_ORIGINS`, or non-HTTPS `SUPABASE_URL`.
2. Unauthenticated requests to `/api/projects/**` succeed in `supabase` mode or leak private records across users.
3. Any schema/validator permits AI output or draft reconciliation to set `approval_state='approved'`.
4. Secret scan detects `GEMINI_API_KEY`, `GROQ_API_KEY`, or `SUPABASE_SERVICE_ROLE_KEY` in `frontend/dist/` or committed files.
5. Backend `pytest`, `ruff`, frontend `tsc`, `eslint`, `vitest`, or `vite build` fail.

---

## 3. Environment Variables Reference

### Backend (`backend/.env`)
- `ENVIRONMENT`: `development` | `staging` | `production` | `test`
- `STORAGE_BACKEND`: `memory` (dev/test only) | `supabase` (required in staging/production)
- `CORS_ORIGINS`: Comma-separated exact HTTPS origins in production (no `*`)
- `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_TIMEOUT_SECONDS`
- `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`: Migration/admin only — never needed for user-scoped runtime CRUD and never exposed to clients
- `AI_PRIMARY_PROVIDER` (`gemini`), `AI_FALLBACK_PROVIDER` (`groq`), `AI_ENABLE_FALLBACK`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `GROQ_API_KEY`, `GROQ_MODEL`, `AI_MOCK_MODE` (`false` in staging/production)
- `ENABLE_API_DOCS` (defaults to `false` in `production`), `MAX_REQUEST_BODY_BYTES` (`262144`)
- `RATE_LIMIT_ENABLED` (`true`), `AI_RATE_LIMIT_MAX_REQUESTS` (`20`), `AI_RATE_LIMIT_WINDOW_SECONDS` (`60`), `WRITE_RATE_LIMIT_MAX_REQUESTS` (`60`), `WRITE_RATE_LIMIT_WINDOW_SECONDS` (`60`), `READ_RATE_LIMIT_MAX_REQUESTS` (`180`), `READ_RATE_LIMIT_WINDOW_SECONDS` (`60`)

### Frontend (`frontend/.env.local` / Build Env)
- `VITE_API_BASE_URL`: Public backend API base URL (HTTPS in production)
- `VITE_SUPABASE_URL`: Public Supabase project URL
- `VITE_SUPABASE_PUBLISHABLE_KEY`: Public Supabase anon/publishable key only
