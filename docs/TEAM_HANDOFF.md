# ClarifyFlow — Team Handoff Guide

**Project:** ClarifyFlow  
**Team:** Zero Dimension (Six Members)  
**Purpose:** Role-based ownership map so every team member can maintain, run, verify, and present their area of ClarifyFlow confidently.

> **Note:** Assignments below are structured by engineering role for Team Zero Dimension's six members rather than naming individuals.

---

## Role Ownership Matrix (6 Members)

### 1. Full-Stack & Workflow Orchestration Lead
- **Primary Modules:**
  - `backend/app/main.py`, `backend/app/api/routes/projects.py`, `backend/app/api/routes/health.py`
  - `backend/app/services/workflow_service.py`, `backend/app/orchestration/pipeline.py`, `backend/app/orchestration/workflow_ledger.py`
  - `frontend/src/features/workflow/useWorkflowStatus.ts`, `frontend/src/features/workflow/WorkflowProgressBar.tsx`
- **Core Responsibilities:** Single-flight concurrency lock (`CONCURRENT_WORKFLOW_OPERATION`), cancellation recovery (`release_aborted_operation_sync`), upstream stale propagation across Engines 1–4, end-to-end API contract consistency.
- **Primary Verification Commands:**
  - `cd backend; .\.venv\Scripts\pytest.exe tests\test_workflow_orchestration.py tests\test_final_e2e_demo.py -v`

### 2. AI Infrastructure & Engines 1–2 Lead
- **Primary Modules:**
  - `backend/app/providers/` (`base.py`, `manager.py`, `gemini.py`, `groq.py`, `mock.py`, `structured_output.py`, `contracts.py`)
  - `backend/app/prompts/` (`base.py`, `extraction.py`, `ambiguity.py`)
  - `backend/app/engines/extraction*.py`, `backend/app/engines/ambiguity*.py`
  - `backend/app/services/extraction_service.py`, `backend/app/services/ambiguity_service.py`, `backend/app/services/evidence_verification.py`
- **Core Responsibilities:** Prompt-injection wrapping (`<untrusted_client_source>` delimiter sanitization), structured JSON validation/repair, Gemini->Groq failover ordering, exact substring evidence verification, category checklists.
- **Primary Verification Commands:**
  - `cd backend; .\.venv\Scripts\pytest.exe tests\test_ai_infrastructure.py tests\test_extraction_api.py tests\test_ambiguity_api.py -v`

### 3. Engine 3, Reconciliation & Engine 4 Brief Integrity Lead
- **Primary Modules:**
  - `backend/app/prompts/clarification.py`, `backend/app/prompts/brief.py`
  - `backend/app/engines/clarification*.py`, `backend/app/engines/reconciliation*.py`, `backend/app/engines/brief*.py`
  - `backend/app/services/clarification_service.py`, `backend/app/services/reconciliation_service.py`, `backend/app/services/brief_service.py`, `backend/app/services/deliverables_filter.py`, `backend/app/services/decision_validation.py`
- **Core Responsibilities:** Decision Ownership transitions (`client_specifies`, `developer_proposes`, `decision_deferred`, `not_required`), answer interpretation & before/after reconciliation diffing, `confirmed_deliverables` vs. `preliminary_deliverables` eligibility firewall, brief optimistic revision locking (`expected_revision`) and versioning.
- **Primary Verification Commands:**
  - `cd backend; .\.venv\Scripts\pytest.exe tests\test_clarification_api.py tests\test_reconciliation_api.py tests\test_brief_api.py -v`

### 4. Frontend UI/UX, Accessibility & Design System Lead
- **Primary Modules:**
  - `frontend/src/styles/tokens.css`, `frontend/src/styles/index.css`, `frontend/src/theme/ThemeContext.tsx`
  - `frontend/src/shared/components/`, `frontend/src/shared/layout/AppShell.tsx`
  - `frontend/src/pages/`, `frontend/src/features/project-intake/`, `frontend/src/features/extraction/`, `frontend/src/features/ambiguity/`, `frontend/src/features/clarifications/`, `frontend/src/features/briefs/`
  - `frontend/UI_UX_QUALITY_CHECKLIST.md`
- **Core Responsibilities:** `--cf-*` light/dark theme tokens, WCAG keyboard navigation & modal focus trapping, responsive mobile-to-desktop layouts, truthful empty/stale/approval indicators, API client timeout/retry resilience (`frontend/src/api/client.ts`, `frontend/src/api/projects.ts`).
- **Primary Verification Commands:**
  - `cd frontend; npm.cmd run typecheck; npm.cmd run lint; npm.cmd run test; npm.cmd run build`

### 5. Database, Security, Auth & Supabase RLS Lead
- **Primary Modules:**
  - `supabase/migrations/` (`0001` through `0006`) & `supabase/README.md`
  - `backend/app/core/` (`config.py`, `auth.py`, `security.py`, `rate_limit.py`)
  - `backend/app/db/` (`base.py`, `memory.py`, `supabase_repo.py`, `clarification_store.py`, `reconciliation_store.py`, `brief_store.py`, `workflow_stores.py`)
  - `frontend/src/features/auth/` (`AuthContext.tsx`, `AuthPanel.tsx`), `SECURITY_AND_PRODUCTION.md`
- **Core Responsibilities:** Caller-JWT Supabase PostgREST forwarding (no client-facing `service_role` bypass), PostgreSQL RLS + cross-project triggers, ASGI security headers & body size enforcement (`262144` bytes), per-user rate limiting, sign-out / `401` session cleanup.
- **Primary Verification Commands:**
  - `cd backend; .\.venv\Scripts\pytest.exe tests\test_security_hardening.py tests\test_persistent_workflow_stores.py -v`

### 6. QA, DevOps, CI/CD & Hackathon Presentation Lead
- **Primary Modules:**
  - `.github/workflows/ci.yml`, `render.yaml`, `frontend/vercel.json`, `backend/Dockerfile`, `backend/scripts/preflight_check.py`
  - `docs/` (`DEMO_SCRIPT.md`, `DEMO_EXTENDED.md`, `DEMO_RUNBOOK.md`, `JUDGE_QA.md`, `TEST_REPORT.md`, `DEPLOYMENT.md`, `KNOWN_LIMITATIONS.md`)
- **Core Responsibilities:** CI gate integrity, pre-demo environment preflight, running the official `Clothing E-commerce Website` demo cleanly, adhering strictly to honest disclosure boundaries during judge Q&A.
- **Primary Verification Commands:**
  - `cd backend; .\.venv\Scripts\ruff.exe check .; .\.venv\Scripts\python.exe scripts\preflight_check.py; .\.venv\Scripts\pytest.exe -v`

---

## Daily Team Onboarding Commands

```powershell
# Backend Setup & Full Test Run
cd backend
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\pytest.exe -v

# Frontend Setup, Tests & Production Bundle
cd ..\frontend
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run test
npm.cmd run build
```
