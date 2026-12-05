-- ClarifyFlow Engine 4 Evidence-Linked Project Brief Persistence Schema (Prompt 14)
-- Stores project_briefs and project_brief_revisions with strict Row Level Security scoped
-- via parent project ownership and database check constraints preventing auto-approval.

create table if not exists public.project_briefs (
  id text primary key,
  project_id text not null references public.projects (id) on delete cascade,
  version integer not null check (version >= 1),
  revision integer not null default 1 check (revision >= 1),
  title text not null,
  source_fingerprint text not null,
  extraction_run_id text,
  analysis_run_id text,
  clarification_run_id text,
  is_stale boolean not null default false,
  stale_reason text,
  status text not null default 'draft_pending_review' check (
    status in ('draft_pending_review', 'reviewed', 'stale')
  ),
  review_status text not null default 'pending_review' check (
    review_status in ('pending_review', 'reviewed', 'needs_correction')
  ),
  approval_state text not null default 'not_approved' check (
    approval_state in ('not_approved', 'awaiting_approval', 'rejected')
  ),
  brief_payload jsonb not null,
  created_by text,
  generated_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.project_brief_revisions (
  id text primary key,
  brief_id text not null references public.project_briefs (id) on delete cascade,
  project_id text not null references public.projects (id) on delete cascade,
  version integer not null check (version >= 1),
  revision integer not null check (revision >= 1),
  event_type text not null check (
    event_type in ('generated', 'edited', 'regenerated', 'marked_stale')
  ),
  overview_snapshot text not null default '',
  edited_by text not null,
  note text,
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_project_briefs_project_version
  on public.project_briefs (project_id, version desc, updated_at desc);

create index if not exists idx_project_brief_revisions_brief
  on public.project_brief_revisions (brief_id, revision desc);

alter table public.project_briefs enable row level security;
alter table public.project_briefs force row level security;

alter table public.project_brief_revisions enable row level security;
alter table public.project_brief_revisions force row level security;

create policy "project_briefs_owner_all"
  on public.project_briefs
  for all
  to authenticated
  using (
    exists (
      select 1 from public.projects p
      where p.id = project_briefs.project_id and p.owner_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1 from public.projects p
      where p.id = project_briefs.project_id and p.owner_id = auth.uid()
    )
  );

create policy "project_brief_revisions_owner_all"
  on public.project_brief_revisions
  for all
  to authenticated
  using (
    exists (
      select 1 from public.projects p
      where p.id = project_brief_revisions.project_id and p.owner_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1 from public.projects p
      where p.id = project_brief_revisions.project_id and p.owner_id = auth.uid()
    )
  );

create or replace function public.mark_project_briefs_stale()
returns trigger
language plpgsql
security invoker
as $$
declare
  target_project_id text;
begin
  target_project_id := coalesce(new.project_id, old.project_id);
  update public.project_briefs
  set is_stale = true,
      status = 'stale',
      stale_reason = 'Project sources changed after this brief was generated.',
      updated_at = timezone('utc', now())
  where project_id = target_project_id and is_stale = false;
  return null;
end;
$$;

drop trigger if exists trg_project_sources_mark_briefs_stale on public.project_sources;
create trigger trg_project_sources_mark_briefs_stale
  after insert or update or delete on public.project_sources
  for each row
  execute function public.mark_project_briefs_stale();
