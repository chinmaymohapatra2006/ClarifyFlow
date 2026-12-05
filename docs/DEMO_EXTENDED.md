# ClarifyFlow — Extended Technical Walkthrough (12 Stages)

Use this extended script for technical Q&A rounds, finalist deep dives, or recorded end-to-end demonstrations.

---

## Stage 1 — Authentication & Fail-Secure Mode Indicator
- Show header `ConnectivityBadge` (`Memory Test Mode` when running without Supabase URL/publishable key; `Supabase Persistent Mode` when JWT Auth + PostgREST RLS are configured).
- In persistent mode, demonstrate `/projects` behind `RequireAuthGate` — signing out clears `sessionStorage`, resets React active-project context (`clarifyflow:session-cleared` custom DOM event), and blocks backend access cleanly (`401`).

## Stage 2 — Project Dashboard (`/projects`) & Empty Truthfulness
- Demonstrate searching/opening saved projects vs. empty states. No fake sample metrics or placeholder deliverables appear when a workspace is empty.

## Stage 3 — Multi-Source Intake (`/projects/new?new=1`)
- Enter **Title:** `Clothing E-commerce Website`, **Category:** `website_development` (*Website Development*), and three distinct source channels:
  1. `written_message` (direct written client request)
  2. `phone_call_notes` (freelancer call notes)
  3. `email` (follow-up email, or `virtual_meeting_notes`)
- Point out source validation (`MAX_SOURCES_PER_PROJECT = 25`), per-source provenance badges (`client_direct` vs. `freelancer_meeting_notes`), ordering arrows, and source-edit preservation on validation errors.

## Stage 4 — Structured Review & Complete Intake (`2. Review Information`)
- Inspect the compiled payload preview, check word/character limits, and click **Complete Intake Validation** (`POST /api/projects/{id}/intake/complete`) transitioning workflow state cleanly toward `ready_for_analysis`.

## Stage 5 — Engine 1: Evidence Verification Gate (`3. Extract Requirements`)
- Run **Extract Requirements** (`POST /api/projects/{id}/extract`).
- Click an evidence link on a requirement card to open `EvidenceViewer` highlighting the exact supporting `quoted_text` and source provenance (`client_verbatim` vs. `freelancer_note`).
- Point out backend verification (`evidence_verification.py`): extracted items lacking verified substring alignment in saved sources are flagged or rejected rather than trusted blindly.

## Stage 6 — Engine 2: Ambiguity, Checklists & Contradictions (`4. Analyze Ambiguity`)
- Run Engine 2 (`POST /api/projects/{id}/analyze-ambiguity`).
- Filter between **All**, **Confirmed (clear wording; unapproved)**, **Unclear**, **Missing Decisions**, and **Conflicts**.
- Show `website_development` category checklist gaps (such as unselected payment gateway), while excluded items (`loyalty program`) do not generate spurious gap questions.

## Stage 7 — Engine 3: Question Prioritization & Decision Ownership (`5. Clarify Decisions`)
- Click **Generate Clarification Questions** (`POST /api/projects/{id}/clarifications/generate`).
- Assign distinct **Decision Ownership** policies across questions:
  - `client_specifies` -> tracks client decision (`client_decides`) and stays pending until response.
  - `developer_proposes` -> sets `approval_state = awaiting_approval` (`Developer Will Recommend · Awaiting Approval`).
  - `decide_later` -> defers decision (`decision_deferred`), surfaced explicitly in brief unresolved decisions.
  - `not_required` -> proposed as non-blocking while preserving rationale badge (`not_required (proposed)`).

## Stage 8 — Client Response Interpretation & Before/After Reconciliation
- Record an answer on a question (`POST /api/projects/{id}/clarifications/{question_id}/responses`) via **Save Decision & Response**, then trigger **Reconcile Answer** (`POST /api/projects/{id}/clarifications/{question_id}/reconcile`).
- Inspect structured answer interpretation, detected conflicts with prior statements, and **Reconciliation Proposals (Before / After Review)**.
- Review a safe draft proposal (`POST /api/projects/{id}/reconciliation-proposals/{proposal_id}/review` with `action="accept_for_draft"`) — verify working draft updates without mutating `approval_state='approved'`.

## Stage 9 — Engine 4: Eligibility Filter & Honest Project Brief (`6. Project Brief`)
- Click **Generate Project Brief** (`POST /api/projects/{id}/briefs/generate`).
- Explain `deliverables_filter.py`: ONLY genuinely verified client-approved items enter `confirmed_deliverables`; unapproved specs, developer proposals (`awaiting_approval`), and unclear notes go into `preliminary_deliverables` (`Preliminary Deliverables — Awaiting Approval`), while explicit exclusions (`scope_type='explicit_exclusion'`) and tentative items stay separated.

## Stage 10 — Interactive Brief Editing, Optimistic Locking & Version Comparison
- Edit `overview`, `project_objectives`, `target_users`, `timeline`, or `section_notes` via **Edit Brief** (`PATCH /api/projects/{id}/briefs/{brief_id}` sending `expected_revision`).
- Trigger a stale-revision `409 REVISION_CONFLICT` if needed to show optimistic revision concurrency protection.
- Reload (`F5`) and verify edits remain intact (`approval_state` stays `not_approved`).
- Regenerate a second brief version (`POST /api/projects/{id}/briefs/generate` with `force_regenerate: true`) and inspect **Saved versions** comparison (`GET /api/projects/{id}/briefs/compare`).

## Stage 11 — Upstream Change & Staleness Detection
- Return to **1. Capture Project & Sources**, edit or append a source text, and inspect tabs **3–6**:
  - Stale banners clearly alert the operator that sources changed since Engine 1 / 2 / 3 / 4 ran, and stale brief/decision mutations are rejected cleanly (`409 STALE_BRIEF` / stale errors) until re-run.

## Stage 12 — Cross-User Ownership Isolation (Backend Security Proof)
- In automated tests (`test_final_e2e_demo.py`, `test_security_hardening.py`) or live Supabase mode with two accounts (`User A` and `User B`):
  - Any request from `User B` targeting `User A`'s `project_id` returns **`404 PROJECT_NOT_FOUND`** across `/extract`, `/analyze-ambiguity`, `/clarify`, `/brief`, and `/workflow`.
