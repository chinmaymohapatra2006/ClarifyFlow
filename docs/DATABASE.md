# ClarifyFlow — Supabase PostgreSQL Database Schema

All user CRUD executes via Supabase PostgREST using the authenticated caller's verified JWT (`Authorization: Bearer <jwt>`) + Supabase publishable key (`apikey`). `SUPABASE_SERVICE_ROLE_KEY` is reserved for administrative/migration usage only and is never used for user CRUD.

---

## 1. Migration Sequence (`supabase/migrations/`)

1. **`0001_initial_projects_and_sources.sql`** — Core projects, sources, ownership FKs to `auth.users(id)`, staleness trigger, and `SECURITY INVOKER` RPC `create_project_with_sources`.
2. **`0002_engine3_clarifications_and_decisions.sql`** — Clarification runs, questions, decision records, client/freelancer responses, `CHECK` constraints blocking auto-approval, and source staleness triggers.
3. **`0003_engine3_reconciliation.sql`** — Reconciliation runs, proposals, working draft requirements, and draft revision logs.
4. **`0004_engine4_project_briefs.sql`** — Versioned `project_briefs` (`jsonb` document snapshots + metadata) and `project_brief_revisions`.
5. **`0005_security_and_integrity_hardening.sql`** — Revokes `anon` grants on all domain tables, re-enforces `FORCE ROW LEVEL SECURITY`, pins `search_path = pg_catalog, public` on triggers/functions, adds composite `(project_id, ...)` indexes, and enforces cross-project parent/child triggers.
6. **`0006_persistent_extraction_ambiguity_workflow.sql`** — Persists Engine 1 `extraction_runs`, Engine 2 `ambiguity_runs`, and `workflow_run_ledger` with forced RLS, `anon` revocation, and source-change staleness triggers.

---

## 2. Tables & Ownership Relationships

| Migration | Table | Primary Key | Ownership / Parent Link | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `0001` | `public.projects` | `id` (`text`) | `owner_id -> auth.users(id) ON DELETE CASCADE` | Top-level user project metadata, status, revision, `analysis_stale` |
| `0001` | `public.project_sources` | `id` (`text`) | `project_id -> public.projects(id) ON DELETE CASCADE` | Written requests, emails, call/meeting notes + provenance & revision |
| `0006` | `public.extraction_runs` | `id` (`text`) | `project_id -> public.projects(id) ON DELETE CASCADE` | Engine 1 extraction snapshots & `run_payload jsonb` |
| `0006` | `public.ambiguity_runs` | `id` (`text`) | `project_id -> public.projects(id) ON DELETE CASCADE` | Engine 2 classification, missing decisions, conflicts, & `run_payload jsonb` |
| `0006` | `public.workflow_run_ledger` | `run_id` (`text`) | `project_id -> public.projects(id) ON DELETE CASCADE` | Stage run history (`running`/`completed`/`failed`/`stale`), timings, & errors |
| `0002` | `public.clarification_runs` | `id` (`text`) | `project_id -> public.projects(id) ON DELETE CASCADE` | Engine 3 question generation run metadata & fingerprint |
| `0002` | `public.clarification_questions` | `id` (`text`) | `clarification_run_id`, `project_id -> public.projects(id)` | Prioritized questions, review status, and Decision Ownership state |
| `0002` | `public.decision_records` | `id` (`text`) | `clarification_run_id`, `project_id -> public.projects(id)` | Separate Decision Ownership (`client_decides`, `developer_proposes`, etc.) |
| `0002` | `public.clarification_responses` | `id` (`text`) | `clarification_run_id`, `project_id -> public.projects(id)` | Recorded client/freelancer responses preserving provenance |
| `0003` | `public.reconciliation_runs` | `id` (`text`) | `project_id -> public.projects(id) ON DELETE CASCADE` | Answer interpretation runs (`ResponseInterpretation jsonb`) |
| `0003` | `public.reconciliation_proposals` | `id` (`text`) | `reconciliation_run_id`, `project_id -> public.projects(id)` | Draft update proposals (`pending_review` / `accepted_for_draft` / `rejected`) |
| `0003` | `public.working_draft_requirements` | `(project_id, requirement_id)` | `project_id -> public.projects(id) ON DELETE CASCADE` | Mutable working drafts separate from immutable sources |
| `0003` | `public.draft_requirement_revisions` | `id` (`text`) | `project_id -> public.projects(id) ON DELETE CASCADE` | Audit trail of reviewed draft changes applied |
| `0004` | `public.project_briefs` | `id` (`text`) | `project_id -> public.projects(id) ON DELETE CASCADE` | Versioned draft briefs (`version`, `revision`, `brief_payload jsonb`) |
| `0004` | `public.project_brief_revisions` | `id` (`text`) | `brief_id -> public.project_briefs(id)`, `project_id` | Narrative edit and generation audit log |

---

## 3. Row Level Security & Integrity Enforcements

- **RLS Enabled & Forced on All 15 Tables**:
  - `public.projects`: `owner_id = auth.uid()` across `SELECT`, `INSERT`, `UPDATE`, `DELETE`.
  - All 14 project-owned child tables: `exists (select 1 from public.projects p where p.id = <table>.project_id and p.owner_id = auth.uid())`.
- **Anonymous Role Locked Down**: `0005` and `0006` execute `revoke all on table public.<table_name> from anon;` across every domain table.
- **No Auto-Approval Constraints**: `CHECK (approval_state <> 'approved')` constraints prevent clarification questions, reconciliation proposals, working drafts, and draft project briefs from being persisted as client-approved.
- **Cross-Project Trigger Guards (`0005`)**: `enforce_clarification_same_project`, `enforce_brief_revision_same_project`, and `enforce_reconciliation_same_project` reject inserting child records referencing a parent run or brief from another project.
- **Automated Staleness Triggers**: Modifying `project_sources` marks parent project `analysis_stale = true` and flips downstream `extraction_runs`, `ambiguity_runs`, `clarification_runs`, `reconciliation_proposals`, and `project_briefs` to stale without deleting history.
