# ClarifyFlow Supabase Database Migrations

## Migration Order

Apply migrations sequentially before enabling `STORAGE_BACKEND=supabase`:

1. `migrations/0001_initial_projects_and_sources.sql` — Creates `public.projects`, `public.project_sources`, indexes, `FORCE ROW LEVEL SECURITY` policies, staleness trigger, and the `SECURITY INVOKER` `create_project_with_sources` RPC.
2. `migrations/0002_engine3_clarifications_and_decisions.sql` — Creates Engine 3 `clarification_runs`, `clarification_questions`, `decision_records`, `clarification_responses` with RLS and staleness triggers.
3. `migrations/0003_engine3_reconciliation.sql` — Creates `reconciliation_runs`, `reconciliation_proposals`, `working_draft_requirements`, and `draft_requirement_revisions` with RLS and optimistic revision checks.
4. `migrations/0004_engine4_project_briefs.sql` — Creates Engine 4 `project_briefs` and `project_brief_revisions` with RLS and non-auto-approval check constraints.
5. `migrations/0005_security_and_integrity_hardening.sql` — Revokes `anon` grants across domain tables, enforces `FORCE ROW LEVEL SECURITY`, sets `search_path = pg_catalog, public`, adds composite indexes, and prevents cross-project child record links.
6. `migrations/0006_persistent_extraction_ambiguity_workflow.sql` — Persists Engine 1 `extraction_runs`, Engine 2 `ambiguity_runs`, and `workflow_run_ledger` in PostgreSQL under RLS so complete workflow state survives instance restarts.
7. `migrations/0007_audit_remediation_integrity_and_rpcs.sql` — Promotes `op_id` as `workflow_run_ledger` primary key, enforces cross-project triggers on `reconciliation_runs` and `draft_requirement_revisions`, adds unique brief-version indexing, updates `mark_project_analysis_stale()`, and adds `SECURITY INVOKER` atomic RPCs (`update_brief_with_revision`, `update_question_and_decision_atomic`, `append_clarification_response_atomic`, `review_proposal_atomic`).

## Security Model

- All user-facing reads and writes execute through FastAPI using the authenticated user's verified Supabase JWT (`Authorization: Bearer <access_token>`) and the Supabase publishable key (`apikey`).
- `SUPABASE_SERVICE_ROLE_KEY` is never used for ordinary project or source CRUD operations.
- PostgreSQL Row Level Security (`owner_id = auth.uid()`) ensures User A can never read, modify, delete, or attach sources to User B's projects.
- `create_project_with_sources` uses `SECURITY INVOKER` so PostgreSQL executes the atomic transaction under the caller's `auth.uid()` and enforces RLS.

## Future Private Storage (Deferred)

- Document uploads in later prompts will use a **private** Supabase Storage bucket with path prefixes scoped to `{owner_id}/{project_id}/...` and RLS storage policies verifying project ownership. Never create a public bucket for confidential client files.

## Applying Migrations to a Development Project

Using Supabase CLI (linked to a **development** project only — never reset a production database without explicit approval and backups):

```powershell
supabase db push
```

Or execute `supabase/migrations/0001_initial_projects_and_sources.sql` inside the Supabase Dashboard SQL Editor for your development project.
