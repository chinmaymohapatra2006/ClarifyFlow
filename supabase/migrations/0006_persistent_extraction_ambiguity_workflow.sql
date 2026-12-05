-- Prompt 19: Persistent PostgreSQL storage for Engine 1 extraction runs,
-- Engine 2 ambiguity runs, and centralized workflow execution ledger under RLS.

-- 1. Engine 1: extraction_runs
create table if not exists public.extraction_runs (
    id text primary key,
    project_id text not null references public.projects (id) on delete cascade,
    extraction_status text not null check (
        extraction_status in ('completed', 'completed_with_warnings', 'stale')
    ),
    source_fingerprint text not null,
    is_stale boolean not null default false,
    provider text not null,
    model text not null,
    prompt_version text not null,
    run_payload jsonb not null,
    created_by uuid,
    created_at timestamptz not null default now()
);

create index if not exists idx_extraction_runs_project_created
    on public.extraction_runs (project_id, created_at desc);

alter table public.extraction_runs enable row level security;
alter table public.extraction_runs force row level security;
revoke all on table public.extraction_runs from anon;

create policy "extraction_runs_select_own"
    on public.extraction_runs for select to authenticated
    using (
        exists (
            select 1 from public.projects p
            where p.id = extraction_runs.project_id
              and p.owner_id = auth.uid()
        )
    );

create policy "extraction_runs_insert_own"
    on public.extraction_runs for insert to authenticated
    with check (
        exists (
            select 1 from public.projects p
            where p.id = extraction_runs.project_id
              and p.owner_id = auth.uid()
        )
    );

create policy "extraction_runs_update_own"
    on public.extraction_runs for update to authenticated
    using (
        exists (
            select 1 from public.projects p
            where p.id = extraction_runs.project_id
              and p.owner_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1 from public.projects p
            where p.id = extraction_runs.project_id
              and p.owner_id = auth.uid()
        )
    );

create policy "extraction_runs_delete_own"
    on public.extraction_runs for delete to authenticated
    using (
        exists (
            select 1 from public.projects p
            where p.id = extraction_runs.project_id
              and p.owner_id = auth.uid()
        )
    );

-- 2. Engine 2: ambiguity_runs
create table if not exists public.ambiguity_runs (
    id text primary key,
    project_id text not null references public.projects (id) on delete cascade,
    extraction_run_id text not null,
    analysis_status text not null check (
        analysis_status in ('completed', 'completed_with_warnings', 'stale')
    ),
    source_fingerprint text not null,
    is_stale boolean not null default false,
    provider text not null,
    model text not null,
    prompt_version text not null,
    run_payload jsonb not null,
    created_by uuid,
    created_at timestamptz not null default now()
);

create index if not exists idx_ambiguity_runs_project_created
    on public.ambiguity_runs (project_id, created_at desc);

alter table public.ambiguity_runs enable row level security;
alter table public.ambiguity_runs force row level security;
revoke all on table public.ambiguity_runs from anon;

create policy "ambiguity_runs_select_own"
    on public.ambiguity_runs for select to authenticated
    using (
        exists (
            select 1 from public.projects p
            where p.id = ambiguity_runs.project_id
              and p.owner_id = auth.uid()
        )
    );

create policy "ambiguity_runs_insert_own"
    on public.ambiguity_runs for insert to authenticated
    with check (
        exists (
            select 1 from public.projects p
            where p.id = ambiguity_runs.project_id
              and p.owner_id = auth.uid()
        )
    );

create policy "ambiguity_runs_update_own"
    on public.ambiguity_runs for update to authenticated
    using (
        exists (
            select 1 from public.projects p
            where p.id = ambiguity_runs.project_id
              and p.owner_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1 from public.projects p
            where p.id = ambiguity_runs.project_id
              and p.owner_id = auth.uid()
        )
    );

create policy "ambiguity_runs_delete_own"
    on public.ambiguity_runs for delete to authenticated
    using (
        exists (
            select 1 from public.projects p
            where p.id = ambiguity_runs.project_id
              and p.owner_id = auth.uid()
        )
    );

-- 3. Centralized workflow execution ledger
create table if not exists public.workflow_run_ledger (
    run_id text primary key,
    project_id text not null references public.projects (id) on delete cascade,
    stage text not null,
    status text not null check (
        status in ('not_started', 'ready', 'running', 'completed', 'failed', 'blocked', 'stale')
    ),
    source_fingerprint text not null,
    upstream_run_id text,
    provider text,
    model text,
    prompt_version text,
    started_at timestamptz not null default now(),
    completed_at timestamptz,
    duration_ms integer,
    error_code text,
    error_message text,
    is_current boolean not null default false
);

create index if not exists idx_workflow_ledger_project_started
    on public.workflow_run_ledger (project_id, started_at desc);

alter table public.workflow_run_ledger enable row level security;
alter table public.workflow_run_ledger force row level security;
revoke all on table public.workflow_run_ledger from anon;

create policy "workflow_ledger_select_own"
    on public.workflow_run_ledger for select to authenticated
    using (
        exists (
            select 1 from public.projects p
            where p.id = workflow_run_ledger.project_id
              and p.owner_id = auth.uid()
        )
    );

create policy "workflow_ledger_insert_own"
    on public.workflow_run_ledger for insert to authenticated
    with check (
        exists (
            select 1 from public.projects p
            where p.id = workflow_run_ledger.project_id
              and p.owner_id = auth.uid()
        )
    );

create policy "workflow_ledger_update_own"
    on public.workflow_run_ledger for update to authenticated
    using (
        exists (
            select 1 from public.projects p
            where p.id = workflow_run_ledger.project_id
              and p.owner_id = auth.uid()
        )
    )
    with check (
        exists (
            select 1 from public.projects p
            where p.id = workflow_run_ledger.project_id
              and p.owner_id = auth.uid()
        )
    );

create policy "workflow_ledger_delete_own"
    on public.workflow_run_ledger for delete to authenticated
    using (
        exists (
            select 1 from public.projects p
            where p.id = workflow_run_ledger.project_id
              and p.owner_id = auth.uid()
        )
    );

-- 4. Automatic staleness triggers on source modifications
create or replace function public.mark_extraction_and_ambiguity_stale()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $$
declare
    target_project_id text;
begin
    target_project_id := coalesce(new.project_id, old.project_id);
    if target_project_id is not null then
        update public.extraction_runs
        set is_stale = true,
            extraction_status = 'stale'
        where project_id = target_project_id
          and is_stale = false;

        update public.ambiguity_runs
        set is_stale = true,
            analysis_status = 'stale'
        where project_id = target_project_id
          and is_stale = false;
    end if;
    return coalesce(new, old);
end;
$$;

drop trigger if exists trg_sources_mark_e1_e2_stale on public.project_sources;
create trigger trg_sources_mark_e1_e2_stale
    after insert or update or delete on public.project_sources
    for each row execute function public.mark_extraction_and_ambiguity_stale();
