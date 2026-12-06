# ClarifyFlow — Known Bugs, Missing Functionality & Architectural Debt

**Project:** ClarifyFlow (Team Zero Dimension)  
**Audit Date:** 2026-12-06 (Post-Remediation Update)  
**Scope:** Updated after Steps 1–6 audit remediation fixes against source files, migrations `0001`–`0007`, CI/build outputs, and offline verification suites.

> [!NOTE]
> **Remediation Summary:** `ISSUE-001` through `ISSUE-012`, `ISSUE-014` through `ISSUE-018` have been **remediated in code and verified offline** via automated unit/integration tests and `httpx.MockTransport` simulations. **External deployment and live cloud verification (Supabase PostgreSQL migration push `0001`–`0007`, live Gemini/Groq inference, Render/Vercel hosting, and `preflight_check.py --strict-env`) remain blocked because live `.env` credentials do not exist in this workspace.** An automated local Chromium browser walkthrough against localhost Uvicorn + Vite was started (`http://127.0.0.1:8000` / `http://localhost:5173`) and explicitly canceled by the user prior to completion.

---

## Severity Definitions
- **CRITICAL:** Security breach, data loss, client-approval integrity violation, or core workflow blocker preventing demonstration/usage.
- **HIGH:** Major broken functionality in real runtime/persistence flows.
- **MEDIUM:** Important incomplete behavior, concurrency/atomicity edge case, UI desync, or accuracy gap.
- **LOW:** Minor UX, accessibility, build hygiene, or maintainability polish.

---

## 1. Critical & High-Priority Issues (Remediated Offline; Live DB Still Blocked)

### ISSUE-001 — **FIXED (Offline Code & Verified):** Interactive Offline Quick-Start (`AI_MOCK_MODE=true`)
- **Original Severity:** CRITICAL
- **Remediation Applied:** Added schema-valid, source-grounded deterministic fixture synthesis (`backend/app/providers/mock_demo_fixtures.py`) and enabled `MockProvider(use_demo_fallback=True)` in `build_ai_provider_manager()` (`backend/app/providers/dependencies.py`, `backend/app/providers/mock.py`) while keeping bare `MockProvider()` strict in unit tests. All synthetic demo outputs carry `[OFFLINE MOCK DEMO MODE]` notices.
- **Verification:** Passed real FastAPI `TestClient` end-to-end E1–E4 workflow test without `dependency_overrides` (`backend/tests/test_audit_remediation.py`).
- **Remaining:** Manual/interactive Chromium click-through against localhost servers was canceled prior to completion.

---

### ISSUE-002 — **FIXED IN CODE & `0007` SQL (Live DB Unapplied):** `workflow_run_ledger` Primary Key Collision
- **Original Severity:** HIGH
- **Remediation Applied:** Decoupled `workflow_run_ledger` primary key (`op_id`) from nullable `artifact_run_id` in `supabase/migrations/0007_audit_remediation_integrity_and_rpcs.sql` and `SupabaseWorkflowLedger` (`backend/app/db/workflow_stores.py`); added idempotent `_completed_ops` guard in `InMemoryWorkflowLedger` and `SupabaseWorkflowLedger`.
- **Verification:** Verified `workflow_run_ledger` schema updates and idempotent ledger completion checks in `backend/tests/test_audit_remediation.py`.
- **Remaining:** Pushing migration `0007` to a live Supabase PostgreSQL instance.

---

### ISSUE-003 — **FIXED IN CODE & TESTED:** Cross-User / Missing-Project Requests to Direct Stage Endpoints
- **Original Severity:** HIGH
- **Remediation Applied:** Updated `WorkflowService.execute_direct_stage()` (`backend/app/services/workflow_service.py`) to verify project ownership/existence and raise `404 PROJECT_NOT_FOUND` **before** acquiring a ledger operation lock; added in-flight future coalescing (`_STAGE_IN_FLIGHT`) and registered global `@app.exception_handler(RepositoryError)` in `backend/app/core/exceptions.py` mapping `404`/`409`/`503`/`500`.
- **Verification:** Cross-user & nonexistent project regression tests across all 5 direct stage POST endpoints returning `404` without orphan ledger locks (`backend/tests/test_audit_remediation.py`).

---

### ISSUE-004 — **FIXED IN CODE & `0007` SQL (Live DB Unapplied):** `analysis_stale` Flag on Initial Project Intake
- **Original Severity:** HIGH
- **Remediation Applied:** Updated `mark_project_analysis_stale()` in `0007_audit_remediation_integrity_and_rpcs.sql` so `analysis_stale = true` flips only when `extraction_runs`, `ambiguity_runs`, `clarification_runs`, or `project_briefs` already exist; aligned `InMemoryProjectRepository` and `ProjectService` (`_POST_ANALYSIS_STATUSES`).
- **Verification:** Verified `analysis_stale == False` after initial project + source intake and `is_stale == True` when editing a source after extraction (`backend/tests/test_audit_remediation.py`).

---

### ISSUE-005 — **FIXED IN CODE & `0007` SQL (Live DB Unapplied):** `ClarificationQuestion` Reconciliation Persistence & UI Refresh
- **Original Severity:** HIGH
- **Remediation Applied:** Added `answer_completeness`, `follow_up_suggestions`, and `linked_reconciliation_id` columns in `0007` SQL and persisted/loaded them in `SupabaseClarificationStore`; wired `clarifications.refreshClarifications()` on reconcile & proposal review inside `ProjectIntakeWorkspace.tsx`.
- **Verification:** `SupabaseClarificationStore` `httpx.MockTransport` round-trip tests (`backend/tests/test_audit_remediation.py`) and Vitest (`ClarificationsWorkflow.test.tsx`).

---

## 2. Medium-Priority Issues (Remediated Offline)

- **ISSUE-006 — FIXED (URL Sync & Child Reset):** `ProjectIntakeWorkspace.tsx` now bidirectionally synchronizes `?projectId=` and `?tab=` via `useSearchParams()` while protecting initial project load (`pendingInitialLoadRef`) and skipping redundant fetches in `useProjectIntake.ts`. `ClarificationWorkspacePanel.tsx` resets local card state (`draftsById`, `filter`, `editingId`, `selectedIds`) on `projectId` change; `Tabs.tsx` adds optional `keepMounted`. *(Note: workspace `<Tabs>` retains default unmount-on-switch so hidden DOM nodes do not collide with form validation queries; source `Move Up`/`Move Down` ordering remains session-local.)*
- **ISSUE-007 — FIXED (Brief UI & Export):** `ProjectBriefPanel.tsx` renders `non_functional_requirements`, renders `revision_history`, deletes `section_notes.project_overview` when cleared, verifies `navigator.clipboard.writeText` availability before reporting success, and adds Blob `.md` file download (`Download .md`). `BriefDocumentBuilder` (`backend/app/engines/brief_document.py`) includes `section_notes` in export documents. *(Remaining post-hackathon: `ReconciliationPanel` list rendering for `revisions`, binary `.pdf`/`.docx` export.)*
- **ISSUE-008 — FIXED (Batching & Limits):** Raised `Settings.ai_max_input_chars` to `80_000`; grouped `>10` items in Engine 2 (`ambiguity.py`) and Engine 3 (`clarification.py`, `reconciliation.py`) into bounded JSON batch messages (`<= 20` input messages) and capped serialized Engine 3 prompt payload at `55_000` chars; raised frontend timeouts (`frontend/src/api/client.ts` default `15_000 ms`, `frontend/src/api/projects.ts` AI/workflow POSTs `90_000 ms`).
- **ISSUE-009 — FIXED (Error Surfacing & Cross-Hook Sync):** Added `refreshExtraction()`, `refreshAnalysis()`, and `refreshClarifications()` helpers; `useRequirementExtraction`, `useAmbiguityAnalysis`, `useClarifications`, and `useReconciliation` surface non-404 mount/refresh errors via `ErrorState`.
- **ISSUE-010 — FIXED IN CODE & `0007` SQL (Live DB Unapplied):** Added `0007` `SECURITY INVOKER` atomic SQL RPCs (`update_brief_with_revision`, `update_question_and_decision_atomic`, `append_clarification_response_atomic`, `review_proposal_atomic`), cross-project triggers (`trg_reconciliation_runs_same_project`, `trg_draft_revisions_same_project`), unique `(project_id, version)` index on `project_briefs`, rollback compensation in `ProjectService`, empty `204` handling in `SupabaseProjectRepository`, and `asyncio.shield` ledger cleanup on `CancelledError`. *(Single-worker process architecture remains required for Render.)*
- **ISSUE-011 — FIXED (Engine Rules & Heuristics):** Fixed `"500ms"` regex boundary & case-insensitive currency regex (`extraction_semantic.py`), all 12 months in `INCOMPLETE_DATE_RE` (`ambiguity_rules.py`), conflict stopwords & `"now"` cue (`ambiguity_conflicts.py`), `"unverified_meeting_note"` emission (`schemas/ambiguity.py`), `_carry_forward_human_records` state retention (`clarification_service.py`), generalized `unrelated` topic check (`reconciliation_rules.py`), non-approved draft classification promotion (`reconciliation_service.py`), and dead ternary removal (`brief_rules.py`).

---

## 3. Low-Priority / Polish & Remaining Unverified Items

| ID | Current Status | Summary | Affected Files |
| :--- | :--- | :--- | :--- |
| **ISSUE-012** | **FIXED** | `OverviewPage` renders `ErrorState` on failed dashboard project fetch instead of silently swallowing errors | `frontend/src/pages/OverviewPage.tsx`, `Navigation.test.tsx` |
| **ISSUE-013** | **OPEN (Low)** | Standalone stage routes (`/requirements`, `/ambiguity`, `/clarifications`, `/brief`) display directory view rather than auto-redirecting `?projectId=` | `ProjectStageDirectory.tsx` |
| **ISSUE-014** | **FIXED** | `AuthContext` guards `getSession()` rejections cleanly; `OverviewPage` renders explicit `Sign In` CTA card when `authRequired && !session` | `AuthContext.tsx`, `OverviewPage.tsx`, `Navigation.test.tsx` |
| **ISSUE-015** | **FIXED** | Toast container responsive mobile bounds (`w-[calc(100vw-2rem)]`), `Dialog` stable `onCloseRef`, `AppShell` mobile drawer `role="dialog"` wrapper preserving `complementary` `<aside>` + Tab focus trap, WCAG contrast updates in `tokens.css` | `ToastContext.tsx`, `Dialog.tsx`, `AppShell.tsx`, `tokens.css` |
| **ISSUE-016** | **FIXED / CLEANED** | Clarified `AnalysisPipeline` Prompt 2 stub docstring, typed `WorkflowService` store protocols (`ExtractionRunStore`/`AmbiguityRunStore`), and passed `settings` explicitly | `pipeline.py`, `workflow_service.py`, `api/routes/projects.py` |
| **ISSUE-017** | **FIXED** | Mounted `CORSMiddleware` outermost outside `SecurityHardeningMiddleware` (`main.py`) and added `enforce_public_read_rate_limit` to `/api/health/ai` | `main.py`, `api/routes/health.py`, `test_audit_remediation.py` |
| **ISSUE-018** | **FIXED** | Added `frontend/.prettierignore`, formatted codebase (`npm run format:check` passes cleanly), and removed empty `supabase-vendor` chunk from `vite.config.ts` | `frontend/.prettierignore`, `frontend/vite.config.ts` |
| **ISSUE-019** | **OPEN (Low)** | Minor UX copy tweaks (delete dialog text references development backend; raw JSON toggle in `IntakeReviewPanel`; `ready_to_share` question UI control) | `ProjectIntakeWorkspace.tsx`, `IntakeReviewPanel.tsx` |
| **ISSUE-020** | **OPEN (Debt)** | Large monolithic modules (>900–1,250 lines) retained intentionally to preserve existing contracts | `brief_rules.py`, `workflow_service.py`, `projects.py`, `contracts.ts`, `ProjectBriefPanel.tsx`, `ClarificationWorkspacePanel.tsx` |
| **LIVE ENV** | **BLOCKED BY EXTERNAL CREDENTIALS** | Live Supabase migration execution (`0001`–`0007`), live Supabase Auth JWT verification, live Gemini/Groq inference, hosted Render/Vercel deployments, and manual Chromium E2E walkthrough remain unverified locally | `.env` (absent) |
