-- ClarifyFlow Initial Persistence Schema (Prompt 6)
-- Creates user-owned projects and project_sources tables with strict RLS,
-- referential integrity, UTC timestamps, revision tracking, and atomic creation RPC.

create table if not exists public.projects (
  id text primary key,
  owner_id uuid not null references auth.users (id) on delete cascade,
  title text not null check (char_length(btrim(title)) between 1 and 120),
  description text not null default '' check (char_length(description) <= 1000),
  category text not null check (char_length(btrim(category)) between 1 and 64),
  workflow_status text not null default 'new_project' check (
    workflow_status in (
      'new_project',
      'input_added',
      'analysis_pending',
      'analysis_completed',
      'human_review_pending',
      'clarification_pending',
      'ready_for_analysis',
      'draft_brief_available',
      'brief_reviewed'
    )
  ),
  revision integer not null default 1 check (revision >= 1),
  analysis_stale boolean not null default false,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.project_sources (
  id text primary key,
  project_id text not null references public.projects (id) on delete cascade,
  source_type text not null check (
    source_type in (
      'written_message',
      'email',
      'phone_call_notes',
      'virtual_meeting_notes',
      'in_person_meeting_notes',
      'document',
      'client_answer'
    )
  ),
  source_title text check (source_title is null or char_length(source_title) <= 120),
  content text not null check (
    char_length(btrim(content)) >= 1 and char_length(content) <= 15000
  ),
  entered_by text not null check (char_length(btrim(entered_by)) between 1 and 120),
  client_confirmation text not null default 'unverified' check (
    client_confirmation in ('unverified', 'client_stated', 'client_approved', 'disputed')
  ),
  evidence_origin text not null default 'client_direct' check (
    evidence_origin in (
      'client_direct',
      'freelancer_meeting_notes',
      'ai_inferred',
      'ai_proposed',
      'document_extract'
    )
  ),
  source_date timestamptz,
  filename text,
  page_number integer check (page_number is null or page_number >= 1),
  section text,
  revision integer not null default 1 check (revision >= 1),
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  constraint chk_meeting_notes_not_client_direct check (
    source_type not in ('phone_call_notes', 'virtual_meeting_notes', 'in_person_meeting_notes')
    or evidence_origin <> 'client_direct'
  )
);

-- Indexes for ownership filtering and chronological source retrieval
create index if not exists idx_projects_owner_updated
  on public.projects (owner_id, updated_at desc);

create index if not exists idx_project_sources_project_created
  on public.project_sources (project_id, created_at asc);

-- Enable and force Row Level Security
alter table public.projects enable row level security;
alter table public.projects force row level security;

alter table public.project_sources enable row level security;
alter table public.project_sources force row level security;

-- Projects RLS policies (authenticated owner only; owner reassignment forbidden)
create policy "projects_select_own"
  on public.projects
  for select
  to authenticated
  using (owner_id = auth.uid());

create policy "projects_insert_own"
  on public.projects
  for insert
  to authenticated
  with check (owner_id = auth.uid());

create policy "projects_update_own"
  on public.projects
  for update
  to authenticated
  using (owner_id = auth.uid())
  with check (owner_id = auth.uid());

create policy "projects_delete_own"
  on public.projects
  for delete
  to authenticated
  using (owner_id = auth.uid());

-- Project Sources RLS policies (scoped strictly via parent project ownership)
create policy "project_sources_select_own"
  on public.project_sources
  for select
  to authenticated
  using (
    exists (
      select 1
      from public.projects p
      where p.id = project_sources.project_id
        and p.owner_id = auth.uid()
    )
  );

create policy "project_sources_insert_own"
  on public.project_sources
  for insert
  to authenticated
  with check (
    exists (
      select 1
      from public.projects p
      where p.id = project_sources.project_id
        and p.owner_id = auth.uid()
    )
  );

create policy "project_sources_update_own"
  on public.project_sources
  for update
  to authenticated
  using (
    exists (
      select 1
      from public.projects p
      where p.id = project_sources.project_id
        and p.owner_id = auth.uid()
    )
  )
  with check (
    exists (
      select 1
      from public.projects p
      where p.id = project_sources.project_id
        and p.owner_id = auth.uid()
    )
  );

create policy "project_sources_delete_own"
  on public.project_sources
  for delete
  to authenticated
  using (
    exists (
      select 1
      from public.projects p
      where p.id = project_sources.project_id
        and p.owner_id = auth.uid()
    )
  );

-- Track downstream analysis staleness when sources change
create or replace function public.mark_project_analysis_stale()
returns trigger
language plpgsql
security invoker
as $$
declare
  target_project_id text;
begin
  target_project_id := coalesce(new.project_id, old.project_id);
  update public.projects
  set
    analysis_stale = true,
    updated_at = timezone('utc', now())
  where id = target_project_id;
  return null;
end;
$$;

drop trigger if exists trg_project_sources_mark_stale on public.project_sources;
create trigger trg_project_sources_mark_stale
  after insert or update or delete on public.project_sources
  for each row
  execute function public.mark_project_analysis_stale();

-- Atomic project + initial sources creation RPC (SECURITY INVOKER preserves RLS & auth.uid())
create or replace function public.create_project_with_sources(
  p_project_id text,
  p_title text,
  p_description text,
  p_category text,
  p_workflow_status text,
  p_sources jsonb default '[]'::jsonb
)
returns jsonb
language plpgsql
security invoker
as $$
declare
  v_owner_id uuid := auth.uid();
  v_now timestamptz := timezone('utc', now());
  v_project_row public.projects%rowtype;
  v_source jsonb;
  v_sources_json jsonb := '[]'::jsonb;
begin
  if v_owner_id is null then
    raise exception 'Authentication required' using errcode = '42501';
  end if;

  insert into public.projects (
    id,
    owner_id,
    title,
    description,
    category,
    workflow_status,
    revision,
    analysis_stale,
    created_at,
    updated_at
  )
  values (
    p_project_id,
    v_owner_id,
    p_title,
    coalesce(p_description, ''),
    p_category,
    p_workflow_status,
    1,
    false,
    v_now,
    v_now
  )
  returning * into v_project_row;

  for v_source in select * from jsonb_array_elements(coalesce(p_sources, '[]'::jsonb))
  loop
    insert into public.project_sources (
      id,
      project_id,
      source_type,
      source_title,
      content,
      entered_by,
      client_confirmation,
      evidence_origin,
      source_date,
      filename,
      page_number,
      section,
      revision,
      created_at,
      updated_at
    )
    values (
      v_source ->> 'id',
      p_project_id,
      v_source ->> 'source_type',
      nullif(v_source ->> 'source_title', ''),
      v_source ->> 'content',
      coalesce(nullif(v_source ->> 'entered_by', ''), 'freelancer'),
      coalesce(nullif(v_source ->> 'client_confirmation', ''), 'unverified'),
      coalesce(nullif(v_source ->> 'evidence_origin', ''), 'client_direct'),
      case
        when nullif(v_source ->> 'source_date', '') is not null
        then (v_source ->> 'source_date')::timestamptz
        else null
      end,
      nullif(v_source ->> 'filename', ''),
      case
        when nullif(v_source ->> 'page_number', '') is not null
        then (v_source ->> 'page_number')::integer
        else null
      end,
      nullif(v_source ->> 'section', ''),
      1,
      v_now,
      v_now
    );
  end loop;

  select coalesce(
    jsonb_agg(
      jsonb_build_object(
        'source_id', s.id,
        'project_id', s.project_id,
        'source_type', s.source_type,
        'title', s.source_title,
        'content', s.content,
        'entered_by', s.entered_by,
        'client_confirmation', s.client_confirmation,
        'evidence_origin', s.evidence_origin,
        'source_date', s.source_date,
        'filename', s.filename,
        'page_number', s.page_number,
        'section', s.section,
        'revision', s.revision,
        'created_at', s.created_at,
        'updated_at', s.updated_at
      )
      order by s.created_at asc
    ),
    '[]'::jsonb
  )
  into v_sources_json
  from public.project_sources s
  where s.project_id = p_project_id;

  return jsonb_build_object(
    'project_id', v_project_row.id,
    'owner_id', v_project_row.owner_id,
    'title', v_project_row.title,
    'description', v_project_row.description,
    'category', v_project_row.category,
    'workflow_status', v_project_row.workflow_status,
    'revision', v_project_row.revision,
    'analysis_stale', false,
    'created_at', v_project_row.created_at,
    'updated_at', v_project_row.updated_at,
    'sources', v_sources_json
  );
end;
$$;
