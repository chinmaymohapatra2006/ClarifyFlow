-- ClarifyFlow Engine 3 Answer Reconciliation & Proposal Review Persistence Schema (Prompt 13)
-- Stores reconciliation_runs, reconciliation_proposals, working_draft_requirements, and
-- draft_requirement_revisions with strict Row Level Security scoped via parent project ownership.

create table if not exists public.reconciliation_runs (
  id text primary key,
  project_id text not null references public.projects (id) on delete cascade,
  clarification_run_id text not null references public.clarification_runs (id) on delete cascade,
  question_id text not null,
  response_ids jsonb not null default '[]'::jsonb,
  analysis_run_id text not null,
  source_fingerprint text not null,
  is_stale boolean not null default false,
  provider text not null,
  model text not null,
  prompt_version text not null,
  fallback_used boolean not null default false,
  retry_count integer not null default 0 check (retry_count >= 0),
  interpretation jsonb not null,
  warnings jsonb not null default '[]'::jsonb,
  rejected_proposals jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.reconciliation_proposals (
  id text primary key,
  reconciliation_run_id text not null references public.reconciliation_runs (id) on delete cascade,
  project_id text not null references public.projects (id) on delete cascade,
  response_id text not null,
  question_id text not null,
  related_requirement_ids jsonb not null,
  related_issue_ids jsonb not null default '[]'::jsonb,
  change_type text not null check (
    change_type in (
      'clarify_requirement',
      'update_description',
      'resolve_missing_decision',
      'narrow_ambiguity',
      'propose_scope_exclusion',
      'propose_scope_addition',
      'scope_revision',
      'preserve_deferred'
    )
  ),
  current_value text not null,
  proposed_value text not null,
  reason text not null,
  evidence_ids jsonb not null default '[]'::jsonb,
  source_fingerprint text not null,
  requirement_revision integer not null default 1 check (requirement_revision >= 1),
  revision integer not null default 1 check (revision >= 1),
  is_stale boolean not null default false,
  review_status text not null default 'pending_review' check (
    review_status in ('pending_review', 'accepted_for_draft', 'rejected', 'deferred_review')
  ),
  reviewed_by text,
  review_note text,
  reviewed_at timestamptz,
  applied_to_draft boolean not null default false,
  applied_at timestamptz,
  approval_state text not null default 'not_approved' check (
    approval_state in ('not_approved', 'awaiting_approval', 'rejected')
  ),
  client_confirmation text not null default 'unverified' check (
    client_confirmation in ('unverified', 'client_stated', 'disputed')
  ),
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.working_draft_requirements (
  project_id text not null references public.projects (id) on delete cascade,
  requirement_id text not null,
  title text not null,
  original_description text not null,
  draft_description text not null,
  classification text not null check (classification in ('confirmed', 'unclear', 'missing')),
  scope_type text not null check (
    scope_type in ('positive_requirement', 'explicit_exclusion', 'tentative_idea', 'developer_proposal')
  ),
  decision_owner text not null default 'unassigned' check (
    decision_owner in ('client_decides', 'developer_proposes', 'decision_deferred', 'unassigned')
  ),
  approval_state text not null default 'not_approved' check (
    approval_state in ('not_approved', 'awaiting_approval', 'rejected')
  ),
  review_status text not null default 'pending_review' check (
    review_status in ('pending_review', 'reviewed', 'needs_correction')
  ),
  revision integer not null default 1 check (revision >= 1),
  evidence_ids jsonb not null default '[]'::jsonb,
  applied_proposal_ids jsonb not null default '[]'::jsonb,
  updated_at timestamptz not null default timezone('utc', now()),
  primary key (project_id, requirement_id)
);

create table if not exists public.draft_requirement_revisions (
  id text primary key,
  project_id text not null references public.projects (id) on delete cascade,
  requirement_id text not null,
  proposal_id text not null references public.reconciliation_proposals (id) on delete cascade,
  response_id text not null,
  revision integer not null check (revision >= 1),
  previous_description text not null,
  updated_description text not null,
  previous_classification text not null,
  updated_classification text not null,
  previous_scope_type text not null,
  updated_scope_type text not null,
  approval_state text not null default 'not_approved' check (approval_state <> 'approved'),
  applied_by text not null,
  applied_at timestamptz not null default timezone('utc', now()),
  foreign key (project_id, requirement_id)
    references public.working_draft_requirements (project_id, requirement_id) on delete cascade
);

create index if not exists idx_reconciliation_runs_project_created
  on public.reconciliation_runs (project_id, created_at desc);

create index if not exists idx_reconciliation_proposals_project_updated
  on public.reconciliation_proposals (project_id, updated_at desc);

create index if not exists idx_draft_revisions_project_req
  on public.draft_requirement_revisions (project_id, requirement_id, revision asc);

alter table public.reconciliation_runs enable row level security;
alter table public.reconciliation_runs force row level security;

alter table public.reconciliation_proposals enable row level security;
alter table public.reconciliation_proposals force row level security;

alter table public.working_draft_requirements enable row level security;
alter table public.working_draft_requirements force row level security;

alter table public.draft_requirement_revisions enable row level security;
alter table public.draft_requirement_revisions force row level security;

create policy "reconciliation_runs_owner_all"
  on public.reconciliation_runs
  for all
  to authenticated
  using (
    exists (
      select 1 from public.projects p
      where p.id = reconciliation_runs.project_id and p.owner_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1 from public.projects p
      where p.id = reconciliation_runs.project_id and p.owner_id = auth.uid()
    )
  );

create policy "reconciliation_proposals_owner_all"
  on public.reconciliation_proposals
  for all
  to authenticated
  using (
    exists (
      select 1 from public.projects p
      where p.id = reconciliation_proposals.project_id and p.owner_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1 from public.projects p
      where p.id = reconciliation_proposals.project_id and p.owner_id = auth.uid()
    )
  );

create policy "working_draft_requirements_owner_all"
  on public.working_draft_requirements
  for all
  to authenticated
  using (
    exists (
      select 1 from public.projects p
      where p.id = working_draft_requirements.project_id and p.owner_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1 from public.projects p
      where p.id = working_draft_requirements.project_id and p.owner_id = auth.uid()
    )
  );

create policy "draft_requirement_revisions_owner_all"
  on public.draft_requirement_revisions
  for all
  to authenticated
  using (
    exists (
      select 1 from public.projects p
      where p.id = draft_requirement_revisions.project_id and p.owner_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1 from public.projects p
      where p.id = draft_requirement_revisions.project_id and p.owner_id = auth.uid()
    )
  );

create or replace function public.mark_reconciliation_stale()
returns trigger
language plpgsql
security invoker
as $$
declare
  target_project_id text;
begin
  target_project_id := coalesce(new.project_id, old.project_id);
  update public.reconciliation_runs
  set is_stale = true
  where project_id = target_project_id and is_stale = false;

  update public.reconciliation_proposals
  set is_stale = true, updated_at = timezone('utc', now())
  where project_id = target_project_id and is_stale = false;
  return null;
end;
$$;

drop trigger if exists trg_project_sources_mark_reconciliation_stale on public.project_sources;
create trigger trg_project_sources_mark_reconciliation_stale
  after insert or update or delete on public.project_sources
  for each row
  execute function public.mark_reconciliation_stale();
