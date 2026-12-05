-- Prompt 18: Non-destructive PostgreSQL security, RLS defense-in-depth,
-- function search_path hardening, cross-project integrity triggers, and query indexes.

-- 1. Revoke anonymous role access across all domain tables (all API CRUD requires authenticated JWT + RLS)
revoke all on table public.projects from anon;
revoke all on table public.project_sources from anon;
revoke all on table public.clarification_runs from anon;
revoke all on table public.clarification_questions from anon;
revoke all on table public.decision_records from anon;
revoke all on table public.clarification_responses from anon;
revoke all on table public.reconciliation_runs from anon;
revoke all on table public.reconciliation_proposals from anon;
revoke all on table public.working_draft_requirements from anon;
revoke all on table public.draft_requirement_revisions from anon;
revoke all on table public.project_briefs from anon;
revoke all on table public.project_brief_revisions from anon;

-- 2. Re-assert RLS enable + force across all tables cleanly
alter table public.projects enable row level security;
alter table public.projects force row level security;
alter table public.project_sources enable row level security;
alter table public.project_sources force row level security;
alter table public.clarification_runs enable row level security;
alter table public.clarification_runs force row level security;
alter table public.clarification_questions enable row level security;
alter table public.clarification_questions force row level security;
alter table public.decision_records enable row level security;
alter table public.decision_records force row level security;
alter table public.clarification_responses enable row level security;
alter table public.clarification_responses force row level security;
alter table public.reconciliation_runs enable row level security;
alter table public.reconciliation_runs force row level security;
alter table public.reconciliation_proposals enable row level security;
alter table public.reconciliation_proposals force row level security;
alter table public.working_draft_requirements enable row level security;
alter table public.working_draft_requirements force row level security;
alter table public.draft_requirement_revisions enable row level security;
alter table public.draft_requirement_revisions force row level security;
alter table public.project_briefs enable row level security;
alter table public.project_briefs force row level security;
alter table public.project_brief_revisions enable row level security;
alter table public.project_brief_revisions force row level security;

-- 3. Harden function search_path on existing public trigger and RPC functions
alter function public.mark_project_analysis_stale() set search_path = pg_catalog, public;
alter function public.mark_clarification_runs_stale() set search_path = pg_catalog, public;
alter function public.mark_reconciliation_stale() set search_path = pg_catalog, public;
alter function public.mark_project_briefs_stale() set search_path = pg_catalog, public;

do $$
declare
    fn_sig text;
begin
    for fn_sig in
        select p.oid::regprocedure::text
        from pg_proc p
        join pg_namespace n on n.oid = p.pronamespace
        where n.nspname = 'public'
          and p.proname = 'create_project_with_sources'
    loop
        execute format('alter function %s set search_path = pg_catalog, public', fn_sig);
    end loop;
end $$;

-- 4. Performance & composite project-scoped query indexes
create index if not exists idx_clarification_questions_project_run
    on public.clarification_questions (project_id, clarification_run_id, id);

create index if not exists idx_decision_records_project_run
    on public.decision_records (project_id, clarification_run_id, id);

create index if not exists idx_clarification_responses_project_run
    on public.clarification_responses (project_id, clarification_run_id, responded_at);

create index if not exists idx_reconciliation_proposals_project_run
    on public.reconciliation_proposals (project_id, reconciliation_run_id, created_at);

create index if not exists idx_project_briefs_project_version
    on public.project_briefs (project_id, version desc, updated_at desc);

create index if not exists idx_project_brief_revisions_project_brief
    on public.project_brief_revisions (project_id, brief_id, created_at);

-- 5. Enforce cross-project integrity for parent run / brief links
create or replace function public.enforce_clarification_same_project()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $$
begin
    if not exists (
        select 1
        from public.clarification_runs r
        where r.id = new.clarification_run_id
          and r.project_id = new.project_id
    ) then
        raise exception 'Clarification child record project_id (%) mismatches clarification_run_id (%)',
            new.project_id, new.clarification_run_id;
    end if;
    return new;
end;
$$;

drop trigger if exists trg_clarification_questions_same_project on public.clarification_questions;
create trigger trg_clarification_questions_same_project
    before insert or update on public.clarification_questions
    for each row execute function public.enforce_clarification_same_project();

drop trigger if exists trg_decision_records_same_project on public.decision_records;
create trigger trg_decision_records_same_project
    before insert or update on public.decision_records
    for each row execute function public.enforce_clarification_same_project();

drop trigger if exists trg_clarification_responses_same_project on public.clarification_responses;
create trigger trg_clarification_responses_same_project
    before insert or update on public.clarification_responses
    for each row execute function public.enforce_clarification_same_project();

create or replace function public.enforce_brief_revision_same_project()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $$
begin
    if not exists (
        select 1
        from public.project_briefs b
        where b.id = new.brief_id
          and b.project_id = new.project_id
    ) then
        raise exception 'Brief revision project_id (%) mismatches brief_id (%)',
            new.project_id, new.brief_id;
    end if;
    return new;
end;
$$;

drop trigger if exists trg_project_brief_revisions_same_project on public.project_brief_revisions;
create trigger trg_project_brief_revisions_same_project
    before insert or update on public.project_brief_revisions
    for each row execute function public.enforce_brief_revision_same_project();

create or replace function public.enforce_reconciliation_same_project()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $$
begin
    if not exists (
        select 1
        from public.reconciliation_runs r
        where r.id = new.reconciliation_run_id
          and r.project_id = new.project_id
    ) then
        raise exception 'Reconciliation proposal project_id (%) mismatches reconciliation_run_id (%)',
            new.project_id, new.reconciliation_run_id;
    end if;
    return new;
end;
$$;

drop trigger if exists trg_reconciliation_proposals_same_project on public.reconciliation_proposals;
create trigger trg_reconciliation_proposals_same_project
    before insert or update on public.reconciliation_proposals
    for each row execute function public.enforce_reconciliation_same_project();
