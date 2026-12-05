# ClarifyFlow — System Architecture

**Project:** ClarifyFlow  
**Team:** Zero Dimension (Six Members)

---

## 1. High-Level Overview

ClarifyFlow is a full-stack requirements discovery, ambiguity analysis, clarification intelligence, and project brief generation platform built around four isolated AI engines coordinated by a centralized workflow orchestrator.

Why **four isolated engines** instead of a single monolithic prompt:
- **Evidence grounding**: Engine 1 extracts statements anchored directly to exact source substrings before any downstream ambiguity analysis occurs.
- **Explicit uncertainty modeling**: Engine 2 classifies clarity (`confirmed` / `unclear`), identifies category-relevant `missing_decisions`, and preserves contradictions separately instead of smoothing conflicts into fake consensus.
- **Human-owned clarification**: Engine 3 turns unresolved issues into prioritized questions, records **Decision Ownership** (`client_decides`, `developer_proposes`, `decision_deferred`, `not_required`), preserves answer provenance, and runs safe draft reconciliation proposals reviewed by humans.
- **Approval-safe brief compilation**: Engine 4 compiles a deterministic, evidence-linked, versioned `ProjectBrief` that strictly separates formally approved deliverables from preliminary scope, exclusions, tentative ideas, and open decisions—optionally enhancing narrative overview text without changing scope facts.

```mermaid
flowchart LR
  UI["React 19 + TypeScript SPA\n(Vite + Tailwind v4)"] -->|"HTTPS + Bearer JWT"| API["FastAPI Backend\n(Security + RateLimit Middleware)"]
  API -->|"RLS Caller-JWT PostgREST"| DB["Supabase PostgreSQL\n(Migrations 0001-0006)"]
  UI <-->|"Auth Session"| AUTH["Supabase Auth"]
  API --> WF["WorkflowService\n(Central Orchestrator)"]
  WF --> E1["Engine 1\nExtraction"]
  E1 -->|"Verified Quotes"| E2["Engine 2\nAmbiguity"]
  E2 -->|"Unresolved Issues"| E3["Engine 3\nClarification & Reconcile"]
  E3 -->|"Decisions & Drafts"| E4["Engine 4\nProject Brief"]
  E1 & E2 & E3 & E4 --> PM["AIProviderManager"]
  PM --> GEM["GeminiProvider (Primary)"]
  PM -.->|"Retryable Outage Fallback"| GROQ["GroqProvider"]
  PM -.->|"Dev/Test Only"| MOCK["MockProvider"]
```

---

## 2. Frontend Architecture (`frontend/src/`)

- **Framework & Styling**: React 19, TypeScript 5.7 (`tsc -b --noEmit`), Vite 7, Tailwind CSS v4, custom CSS design tokens (`styles/tokens.css`, light/dark theme in `ThemeContext.tsx`).
- **Routing (`App.tsx`)**: React Router v7 routes for `/` (`OverviewPage`), `/projects` (`ProjectsPage`), `/projects/new` (`NewProjectPage`), `/requirements` (`RequirementsPage`), `/ambiguity` (`AmbiguityPage`), `/clarifications` (`ClarificationsPage`), `/brief` (`BriefPage`), and `/dev/components` (excluded from production bundles via `import.meta.env.DEV || import.meta.env.MODE === "test"`).
- **Auth & Session Safety**: `AuthContext.tsx` manages Supabase sessions via public `VITE_SUPABASE_URL` & `VITE_SUPABASE_PUBLISHABLE_KEY`, attaches Bearer JWT tokens via `api/client.ts`, handles HTTP `401` expiry cleanup, and dispatches session cleanup to `ActiveProjectContext.tsx` so cached active-project summaries are purged on sign-out, expiry, or user switch.
- **Feature Modules (`frontend/src/features/`)**: `project-intake/`, `extraction/` (with interactive `EvidenceViewer.tsx`), `ambiguity/`, `clarifications/` (including `ReconciliationPanel.tsx` and clipboard formatter), `briefs/` (quality card, modular sections, version compare, Markdown/Plain clipboard export), and `workflow/` (`WorkflowProgressBar.tsx`).

---

## 3. Backend Architecture (`backend/app/`)

- **Application Entry (`main.py`)**: FastAPI app factory `create_app()`, `SecurityHardeningMiddleware` (`core/security.py` enforcing headers, 256 KB body caps, safe `X-Request-Id`, path segment validation), tightened `CORSMiddleware`, centralized exception handlers (`core/exceptions.py`), structured JSON logs (`core/logging.py`), and `SlidingWindowRateLimiter` (`core/rate_limit.py`). Disables OpenAPI `/docs`/`/redoc` automatically in `production`.
- **Fail-Secure Configuration (`core/config.py`)**: Blocks `STORAGE_BACKEND=memory`, `AI_MOCK_MODE=true`, `AI_PRIMARY_PROVIDER=mock`, wildcard/empty `CORS_ORIGINS`, and non-HTTPS `SUPABASE_URL` in `production`/`staging`.
- **Authentication & Authorization (`core/auth.py`)**: Verifies Bearer JWTs server-side via Supabase `/auth/v1/user` (never trusting unverified decoded claims) and enforces `owner_id` filtering / PostgREST caller-JWT RLS across every project resource.
- **Services (`services/`)**: `ProjectService`, `ExtractionService`, `AmbiguityService`, `ClarificationService`, `ReconciliationService`, `BriefService`, and `WorkflowService` coordinate validation, single-flight coalescing (`in_flight`), staleness detection (`compute_source_fingerprint` + revision checks), and domain invariants.

---

## 4. Data Integrity, Evidence Provenance, & Approval Safeguards

1. **Sources remain immutable history**: Adding a follow-up email or meeting note never overwrites prior sources (`revision` increments cleanly on edits).
2. **Meeting notes provenance**: `phone_call_notes`, `virtual_meeting_notes`, and `in_person_meeting_notes` default to `evidence_origin='freelancer_meeting_notes'` and `client_confirmation='unverified'`, and cannot masquerade as `client_direct` or `client_approved`.
3. **Classification != Client Approval**: `confirmed` means clear and evidence-supported in sources, never formal client approval (`approval_state='not_approved'`).
4. **No fabricated approval**: Schema validators (`@model_validator`), backend rules, and PostgreSQL `CHECK` constraints reject any attempt by AI outputs, clarifications, developer proposals, reconciliation drafts, or generated briefs to claim `approval_state='approved'`.
5. **Staleness propagation**: Source edits update `source_fingerprint` and trigger SQL staleness markers across downstream runs and briefs without silently erasing existing work.

---

## 5. Persistence & Deployment Architecture

- **Development / Automated Tests**: Explicit `STORAGE_BACKEND=memory` stores (`InMemoryProjectRepository`, `InMemoryExtractionRunStore`, `InMemoryAmbiguityRunStore`, `InMemoryClarificationStore`, `InMemoryReconciliationStore`, `InMemoryBriefStore`, `InMemoryWorkflowLedger`) isolated per `(owner_id, project_id)`.
- **Persistent Supabase PostgreSQL Mode (`STORAGE_BACKEND=supabase`)**: Every repository and engine store persists via caller-JWT PostgREST adapters (`db/supabase_repo.py`, `clarification_store.py`, `reconciliation_store.py`, `brief_store.py`, `workflow_stores.py`) across migrations `0001`–`0006` under forced Row Level Security (`owner_id = auth.uid()`). `SUPABASE_SERVICE_ROLE_KEY` is never used for user CRUD.
- **Target Hosting Layout**: Vercel (`frontend/vercel.json`) + Render (`render.yaml` / `backend/Dockerfile`) + Supabase Auth/PostgreSQL + Gemini/Groq server-side AI. See [docs/DEPLOYMENT.md](DEPLOYMENT.md).
