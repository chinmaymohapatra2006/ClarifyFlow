-- ClarifyFlow Engine 3 Persistence Schema (Prompt 12)
-- Creates clarification_runs, clarification_questions, decision_records, and
-- clarification_responses with strict Row Level Security scoped via parent project ownership.

create table if not exists public.clarification_runs (
  id text primary key,
  project_id text not null references public.projects (id) on delete cascade,
  analysis_run_id text not null,
  extraction_run_id text not null,
  project_category text not null check (char_length(btrim(project_category)) between 1 and 64),
  generation_status text not null check (
    generation_status in ('completed', 'completed_with_warnings', 'stale')
  ),
  source_fingerprint text not null,
  source_revisions jsonb not null default '{}'::jsonb,
  is_stale boolean not null default false,
  provider text not null,
  model text not null,
  prompt_version text not null,
  fallback_used boolean not null default false,
  retry_count integer not null default 0 check (retry_count >= 0),
  max_questions_limit integer not null default 10 check (max_questions_limit between 1 and 25),
  total_unresolved_issues integer not null default 0 check (total_unresolved_issues >= 0),
  deferred_issue_ids jsonb not null default '[]'::jsonb,
  remaining_unresolved_issue_ids jsonb not null default '[]'::jsonb,
  warnings jsonb not null default '[]'::jsonb,
  rejected_questions jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.clarification_questions (
  id text not null,
  clarification_run_id text not null references public.clarification_runs (id) on delete cascade,
  project_id text not null references public.projects (id) on delete cascade,
  analysis_run_id text not null,
  related_requirement_id text not null,
  related_requirement_ids jsonb not null default '[]'::jsonb,
  related_issue_ids jsonb not null default '[]'::jsonb,
  source_ids jsonb not null default '[]'::jsonb,
  evidence_ids jsonb not null default '[]'::jsonb,
  question_text text not null check (char_length(btrim(question_text)) >= 5),
  original_question_text text,
  reason text not null default '',
  priority text not null check (priority in ('blocking', 'important', 'preference')),
  priority_reason text not null default '',
  question_type text not null,
  question_group text not null,
  answer_type text not null,
  decision_ownership_options jsonb not null default '[]'::jsonb,
  status text not null check (
    status in ('pending', 'answered', 'deferred', 'resolved', 'not_required')
  ),
  review_status text not null check (
    review_status in ('pending_review', 'reviewed', 'needs_correction')
  ),
  ready_to_share boolean not null default false,
  selected_decision_option text,
  decision_owner text not null default 'unassigned',
  developer_can_recommend boolean not null default false,
  proposal_text text,
  approval_state text not null default 'not_approved' check (
    approval_state in ('not_approved', 'awaiting_approval', 'approved', 'rejected')
  ),
  client_confirmation text not null default 'unverified' check (
    client_confirmation in ('unverified', 'client_stated', 'client_approved', 'disputed')
  ),
  latest_response_summary text,
  response_count integer not null default 0 check (response_count >= 0),
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  primary key (clarification_run_id, id),
  constraint chk_question_never_auto_approved check (approval_state <> 'approved')
);

create table if not exists public.decision_records (
  id text not null,
  clarification_run_id text not null references public.clarification_runs (id) on delete cascade,
  project_id text not null references public.projects (id) on delete cascade,
  related_question_id text not null,
  requirement_id text not null,
  decision_owner text not null check (
    decision_owner in ('client_decides', 'developer_proposes', 'decision_deferred', 'unassigned')
  ),
  decision_status text not null default 'unresolved',
  selected_option text,
  proposed_solution text,
  recorded_response text,
  recorded_by text,
  response_source_type text,
  origin_of_decision text not null default 'ai_proposed',
  review_status text not null default 'pending_review',
  client_confirmation text not null default 'unverified' check (
    client_confirmation in ('unverified', 'client_stated', 'client_approved', 'disputed')
  ),
  approval_state text not null default 'not_approved' check (
    approval_state in ('not_approved', 'awaiting_approval', 'approved', 'rejected')
  ),
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  primary key (clarification_run_id, id),
  foreign key (clarification_run_id, related_question_id)
    references public.clarification_questions (clarification_run_id, id) on delete cascade,
  constraint chk_deferred_decision_not_approved check (
    decision_owner <> 'decision_deferred' or approval_state <> 'approved'
  ),
  constraint chk_developer_proposal_not_auto_approved check (
    decision_owner <> 'developer_proposes'
    or client_confirmation = 'client_approved'
    or approval_state <> 'approved'
  )
);

create table if not exists public.clarification_responses (
  id text primary key,
  clarification_run_id text not null references public.clarification_runs (id) on delete cascade,
  project_id text not null references public.projects (id) on delete cascade,
  question_id text not null,
  related_requirement_id text not null,
  answer_type text not null,
  decision_option text,
  decision_owner text not null default 'unassigned',
  response_text text,
  explanatory_note text,
  proposal_text text,
  selected_option text,
  responded_by text not null,
  response_source_type text not null,
  provided_by_client_directly boolean not null default false,
  client_confirmation text not null default 'unverified' check (
    client_confirmation in ('unverified', 'client_stated', 'client_approved', 'disputed')
  ),
  approval_state text not null default 'not_approved' check (
    approval_state in ('not_approved', 'awaiting_approval', 'approved', 'rejected')
  ),
  creates_conflict boolean not null default false,
  conflict_summary text,
  responded_at timestamptz not null default timezone('utc', now()),
  foreign key (clarification_run_id, question_id)
    references public.clarification_questions (clarification_run_id, id) on delete cascade,
  constraint chk_response_never_auto_approved check (
    approval_state <> 'approved'
    and (provided_by_client_directly or client_confirmation <> 'client_approved')
  )
);

create index if not exists idx_clarification_runs_project_created
  on public.clarification_runs (project_id, created_at desc);

create index if not exists idx_clarification_questions_project
  on public.clarification_questions (project_id, clarification_run_id);

create index if not exists idx_decision_records_project
  on public.decision_records (project_id, clarification_run_id);

create index if not exists idx_clarification_responses_question
  on public.clarification_responses (project_id, question_id, responded_at asc);

alter table public.clarification_runs enable row level security;
alter table public.clarification_runs force row level security;

alter table public.clarification_questions enable row level security;
alter table public.clarification_questions force row level security;

alter table public.decision_records enable row level security;
alter table public.decision_records force row level security;

alter table public.clarification_responses enable row level security;
alter table public.clarification_responses force row level security;

-- Ownership RLS policies (enforced strictly via parent projects.owner_id = auth.uid())
create policy "clarification_runs_owner_all"
  on public.clarification_runs
  for all
  to authenticated
  using (
    exists (
      select 1 from public.projects p
      where p.id = clarification_runs.project_id and p.owner_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1 from public.projects p
      where p.id = clarification_runs.project_id and p.owner_id = auth.uid()
    )
  );

create policy "clarification_questions_owner_all"
  on public.clarification_questions
  for all
  to authenticated
  using (
    exists (
      select 1 from public.projects p
      where p.id = clarification_questions.project_id and p.owner_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1 from public.projects p
      where p.id = clarification_questions.project_id and p.owner_id = auth.uid()
    )
  );

create policy "decision_records_owner_all"
  on public.decision_records
  for all
  to authenticated
  using (
    exists (
      select 1 from public.projects p
      where p.id = decision_records.project_id and p.owner_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1 from public.projects p
      where p.id = decision_records.project_id and p.owner_id = auth.uid()
    )
  );

create policy "clarification_responses_owner_all"
  on public.clarification_responses
  for all
  to authenticated
  using (
    exists (
      select 1 from public.projects p
      where p.id = clarification_responses.project_id and p.owner_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1 from public.projects p
      where p.id = clarification_responses.project_id and p.owner_id = auth.uid()
    )
  );

create or replace function public.mark_clarification_runs_stale()
returns trigger
language plpgsql
security invoker
as $$
declare
  target_project_id text;
begin
  target_project_id := coalesce(new.project_id, old.project_id);
  update public.clarification_runs
  set
    is_stale = true,
    generation_status = 'stale',
    updated_at = timezone('utc', now())
  where project_id = target_project_id
    and is_stale = false;
  return null;
end;
$$;

drop trigger if exists trg_project_sources_mark_clarifications_stale on public.project_sources;
create trigger trg_project_sources_mark_clarifications_stale
  after insert or update or delete on public.project_sources
  for each row
  execute function public.mark_clarification_runs_stale();
