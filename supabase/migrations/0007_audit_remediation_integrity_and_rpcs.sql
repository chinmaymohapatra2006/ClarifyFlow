-- Migration 0007: Post-Audit Remediation — Integrity Constraints, Ledger PK Fix, Missing Columns, & Transactional RPCs
-- Security & Invariants:
--   - All functions are SECURITY INVOKER with fixed search_path = pg_catalog, public so RLS auth.uid() policies remain strictly enforced.
--   - All brief, reconciliation, clarification, and draft states continue to enforce approval_state <> 'approved'.

-- 1. ISSUE-002 / Workflow Ledger Primary Key Decoupling (allow multiple runs referencing the same cached artifact_run_id)
alter table public.workflow_run_ledger
  add column if not exists op_id text,
  add column if not exists artifact_run_id text;

update public.workflow_run_ledger
set
  op_id = coalesce(op_id, run_id),
  artifact_run_id = coalesce(artifact_run_id, run_id)
where op_id is null or artifact_run_id is null;

alter table public.workflow_run_ledger
  alter column op_id set not null;

do $$
declare
  v_pk_cols text[];
begin
  select array_agg(a.attname order by u.ord)
  into v_pk_cols
  from pg_constraint c
  join pg_class t on t.oid = c.conrelid
  join pg_namespace n on n.oid = t.relnamespace
  cross join unnest(c.conkey) with ordinality as u(attnum, ord)
  join pg_attribute a on a.attrelid = t.oid and a.attnum = u.attnum
  where n.nspname = 'public'
    and t.relname = 'workflow_run_ledger'
    and c.contype = 'p';

  if v_pk_cols is distinct from array['op_id'] then
    alter table public.workflow_run_ledger drop constraint if exists workflow_run_ledger_pkey;
    alter table public.workflow_run_ledger add constraint workflow_run_ledger_pkey primary key (op_id);
  end if;
end
$$;

create index if not exists idx_workflow_run_ledger_project_artifact
  on public.workflow_run_ledger (project_id, artifact_run_id);


-- 2. ISSUE-004 / Do not mark a brand-new project analysis_stale=true before any analysis or brief run exists
create or replace function public.mark_project_analysis_stale()
returns trigger
language plpgsql
security invoker
set search_path = pg_catalog, public
as $$
declare
  target_project_id text;
  v_has_prior_artifacts boolean := false;
begin
  target_project_id := coalesce(new.project_id, old.project_id);
  if target_project_id is null then
    return null;
  end if;

  select (
    exists (select 1 from public.extraction_runs er where er.project_id = target_project_id)
    or exists (select 1 from public.ambiguity_runs ar where ar.project_id = target_project_id)
    or exists (select 1 from public.clarification_runs cr where cr.project_id = target_project_id)
    or exists (select 1 from public.reconciliation_runs rr where rr.project_id = target_project_id)
    or exists (select 1 from public.project_briefs pb where pb.project_id = target_project_id)
  ) into v_has_prior_artifacts;

  if v_has_prior_artifacts then
    update public.projects
    set
      analysis_stale = true,
      updated_at = timezone('utc', now())
    where id = target_project_id
      and analysis_stale = false;
  end if;

  return null;
end;
$$;


-- 3. ISSUE-005 / Persist clarification reconciliation summary metadata columns on clarification_questions
alter table public.clarification_questions
  add column if not exists answer_completeness text,
  add column if not exists follow_up_suggestions jsonb not null default '[]'::jsonb,
  add column if not exists linked_reconciliation_id text;

do $$
begin
  if not exists (
    select 1
    from pg_constraint c
    join pg_class t on t.oid = c.conrelid
    join pg_namespace n on n.oid = t.relnamespace
    where n.nspname = 'public'
      and t.relname = 'clarification_questions'
      and c.conname = 'chk_clarification_questions_answer_completeness'
  ) then
    alter table public.clarification_questions
      add constraint chk_clarification_questions_answer_completeness check (
        answer_completeness is null
        or answer_completeness in ('complete', 'partial', 'ambiguous', 'conflicting', 'deferred', 'unrelated')
      );
  end if;
end
$$;


-- 4. Unique brief (project_id, version) invariant & cross-project integrity triggers
create unique index if not exists idx_project_briefs_unique_project_version
  on public.project_briefs (project_id, version);

create or replace function public.enforce_reconciliation_run_same_project()
returns trigger
language plpgsql
security invoker
set search_path = pg_catalog, public
as $$
begin
  if not exists (
    select 1
    from public.clarification_runs c
    where c.id = new.clarification_run_id
      and c.project_id = new.project_id
  ) then
    raise exception 'Reconciliation run project_id (%) mismatches clarification_run_id (%)',
      new.project_id, new.clarification_run_id;
  end if;

  if new.analysis_run_id is not null and new.analysis_run_id <> 'amb_none' then
    if exists (
      select 1
      from public.ambiguity_runs a
      where a.id = new.analysis_run_id
        and a.project_id <> new.project_id
    ) then
      raise exception 'Reconciliation run project_id (%) mismatches analysis_run_id (%)',
        new.project_id, new.analysis_run_id;
    end if;
  end if;

  return new;
end;
$$;

drop trigger if exists trg_reconciliation_runs_same_project on public.reconciliation_runs;
create trigger trg_reconciliation_runs_same_project
  before insert or update on public.reconciliation_runs
  for each row execute function public.enforce_reconciliation_run_same_project();

create or replace function public.enforce_draft_revision_same_project()
returns trigger
language plpgsql
security invoker
set search_path = pg_catalog, public
as $$
begin
  if not exists (
    select 1
    from public.reconciliation_proposals p
    where p.id = new.proposal_id
      and p.project_id = new.project_id
  ) then
    raise exception 'Draft revision project_id (%) mismatches proposal_id (%)',
      new.project_id, new.proposal_id;
  end if;
  return new;
end;
$$;

drop trigger if exists trg_draft_revisions_same_project on public.draft_requirement_revisions;
create trigger trg_draft_revisions_same_project
  before insert or update on public.draft_requirement_revisions
  for each row execute function public.enforce_draft_revision_same_project();


-- 5. ISSUE-010 / Transactional SECURITY INVOKER RPCs for multi-table writes

create or replace function public.update_brief_with_revision(
  p_project_id text,
  p_brief_id text,
  p_expected_revision integer,
  p_next_revision integer,
  p_status text,
  p_review_status text,
  p_brief_payload jsonb,
  p_revision_id text default null,
  p_revision_version integer default null,
  p_event_type text default null,
  p_overview_snapshot text default '',
  p_edited_by text default null,
  p_note text default null,
  p_now timestamptz default timezone('utc', now())
)
returns jsonb
language plpgsql
security invoker
set search_path = pg_catalog, public
as $$
declare
  v_brief public.project_briefs%rowtype;
begin
  select *
  into v_brief
  from public.project_briefs
  where id = p_brief_id
    and project_id = p_project_id
  for update;

  if not found then
    raise exception 'Project brief % not found', p_brief_id using errcode = 'P0002';
  end if;

  if v_brief.revision <> p_expected_revision then
    raise exception 'Brief revision mismatch: expected %, actual %',
      p_expected_revision, v_brief.revision
      using errcode = '40001';
  end if;

  update public.project_briefs
  set
    revision = p_next_revision,
    status = p_status,
    review_status = p_review_status,
    brief_payload = p_brief_payload,
    updated_at = p_now
  where id = p_brief_id
    and project_id = p_project_id
    and revision = p_expected_revision
  returning * into v_brief;

  if p_revision_id is not null and p_event_type is not null then
    insert into public.project_brief_revisions (
      id,
      brief_id,
      project_id,
      version,
      revision,
      event_type,
      overview_snapshot,
      edited_by,
      note,
      created_at
    )
    values (
      p_revision_id,
      p_brief_id,
      p_project_id,
      coalesce(p_revision_version, v_brief.version),
      p_next_revision,
      p_event_type,
      coalesce(p_overview_snapshot, ''),
      coalesce(p_edited_by, 'unknown'),
      p_note,
      p_now
    );
  end if;

  return to_jsonb(v_brief);
end;
$$;

create or replace function public.update_question_and_decision_atomic(
  p_project_id text,
  p_clarification_run_id text,
  p_question_id text,
  p_question_patch jsonb,
  p_decision_id text,
  p_decision_patch jsonb,
  p_expected_updated_at timestamptz default null
)
returns jsonb
language plpgsql
security invoker
set search_path = pg_catalog, public
as $$
declare
  v_question public.clarification_questions%rowtype;
  v_decision public.decision_records%rowtype;
begin
  select *
  into v_question
  from public.clarification_questions
  where clarification_run_id = p_clarification_run_id
    and project_id = p_project_id
    and id = p_question_id
  for update;

  if not found then
    raise exception 'Question % not found', p_question_id using errcode = 'P0002';
  end if;

  if p_expected_updated_at is not null
     and v_question.updated_at is distinct from p_expected_updated_at then
    raise exception 'Clarification question modified concurrently'
      using errcode = '40001';
  end if;

  update public.clarification_questions
  set
    question_text = case when p_question_patch ? 'question_text' then p_question_patch->>'question_text' else question_text end,
    original_question_text = case when p_question_patch ? 'original_question_text' then p_question_patch->>'original_question_text' else original_question_text end,
    status = case when p_question_patch ? 'status' then p_question_patch->>'status' else status end,
    review_status = case when p_question_patch ? 'review_status' then p_question_patch->>'review_status' else review_status end,
    ready_to_share = case when p_question_patch ? 'ready_to_share' then (p_question_patch->>'ready_to_share')::boolean else ready_to_share end,
    selected_decision_option = case when p_question_patch ? 'selected_decision_option' then p_question_patch->>'selected_decision_option' else selected_decision_option end,
    answer_type = case when p_question_patch ? 'answer_type' then p_question_patch->>'answer_type' else answer_type end,
    decision_owner = case when p_question_patch ? 'decision_owner' then p_question_patch->>'decision_owner' else decision_owner end,
    proposal_text = case when p_question_patch ? 'proposal_text' then p_question_patch->>'proposal_text' else proposal_text end,
    approval_state = case when p_question_patch ? 'approval_state' then p_question_patch->>'approval_state' else approval_state end,
    client_confirmation = case when p_question_patch ? 'client_confirmation' then p_question_patch->>'client_confirmation' else client_confirmation end,
    latest_response_summary = case when p_question_patch ? 'latest_response_summary' then p_question_patch->>'latest_response_summary' else latest_response_summary end,
    response_count = case when p_question_patch ? 'response_count' then (p_question_patch->>'response_count')::integer else response_count end,
    answer_completeness = case when p_question_patch ? 'answer_completeness' then p_question_patch->>'answer_completeness' else answer_completeness end,
    follow_up_suggestions = case when p_question_patch ? 'follow_up_suggestions' then coalesce(p_question_patch->'follow_up_suggestions', '[]'::jsonb) else follow_up_suggestions end,
    linked_reconciliation_id = case when p_question_patch ? 'linked_reconciliation_id' then p_question_patch->>'linked_reconciliation_id' else linked_reconciliation_id end,
    updated_at = case
      when p_question_patch ? 'updated_at' and p_question_patch->>'updated_at' is not null
        then (p_question_patch->>'updated_at')::timestamptz
      else timezone('utc', now())
    end
  where clarification_run_id = p_clarification_run_id
    and project_id = p_project_id
    and id = p_question_id
  returning * into v_question;

  update public.decision_records
  set
    decision_owner = case when p_decision_patch ? 'decision_owner' then p_decision_patch->>'decision_owner' else decision_owner end,
    decision_status = case when p_decision_patch ? 'decision_status' then p_decision_patch->>'decision_status' else decision_status end,
    selected_option = case when p_decision_patch ? 'selected_option' then p_decision_patch->>'selected_option' else selected_option end,
    proposed_solution = case when p_decision_patch ? 'proposed_solution' then p_decision_patch->>'proposed_solution' else proposed_solution end,
    recorded_response = case when p_decision_patch ? 'recorded_response' then p_decision_patch->>'recorded_response' else recorded_response end,
    recorded_by = case when p_decision_patch ? 'recorded_by' then p_decision_patch->>'recorded_by' else recorded_by end,
    response_source_type = case when p_decision_patch ? 'response_source_type' then p_decision_patch->>'response_source_type' else response_source_type end,
    origin_of_decision = case when p_decision_patch ? 'origin_of_decision' then p_decision_patch->>'origin_of_decision' else origin_of_decision end,
    review_status = case when p_decision_patch ? 'review_status' then p_decision_patch->>'review_status' else review_status end,
    client_confirmation = case when p_decision_patch ? 'client_confirmation' then p_decision_patch->>'client_confirmation' else client_confirmation end,
    approval_state = case when p_decision_patch ? 'approval_state' then p_decision_patch->>'approval_state' else approval_state end,
    updated_at = case
      when p_decision_patch ? 'updated_at' and p_decision_patch->>'updated_at' is not null
        then (p_decision_patch->>'updated_at')::timestamptz
      else timezone('utc', now())
    end
  where clarification_run_id = p_clarification_run_id
    and project_id = p_project_id
    and id = p_decision_id
  returning * into v_decision;

  if not found then
    raise exception 'Decision record % not found', p_decision_id using errcode = 'P0002';
  end if;

  return to_jsonb(v_question);
end;
$$;

create or replace function public.append_clarification_response_atomic(
  p_project_id text,
  p_clarification_run_id text,
  p_response jsonb,
  p_question_id text,
  p_question_patch jsonb,
  p_decision_id text,
  p_decision_patch jsonb,
  p_expected_updated_at timestamptz default null
)
returns jsonb
language plpgsql
security invoker
set search_path = pg_catalog, public
as $$
declare
  v_question_json jsonb;
begin
  insert into public.clarification_responses (
    id,
    clarification_run_id,
    project_id,
    question_id,
    related_requirement_id,
    answer_type,
    decision_option,
    decision_owner,
    response_text,
    explanatory_note,
    proposal_text,
    selected_option,
    responded_by,
    response_source_type,
    provided_by_client_directly,
    client_confirmation,
    approval_state,
    creates_conflict,
    conflict_summary,
    responded_at
  )
  values (
    p_response->>'id',
    p_clarification_run_id,
    p_project_id,
    p_response->>'question_id',
    p_response->>'related_requirement_id',
    p_response->>'answer_type',
    p_response->>'decision_option',
    coalesce(p_response->>'decision_owner', 'unassigned'),
    p_response->>'response_text',
    p_response->>'explanatory_note',
    p_response->>'proposal_text',
    p_response->>'selected_option',
    p_response->>'responded_by',
    p_response->>'response_source_type',
    coalesce((p_response->>'provided_by_client_directly')::boolean, false),
    coalesce(p_response->>'client_confirmation', 'unverified'),
    coalesce(p_response->>'approval_state', 'not_approved'),
    coalesce((p_response->>'creates_conflict')::boolean, false),
    p_response->>'conflict_summary',
    coalesce((p_response->>'responded_at')::timestamptz, timezone('utc', now()))
  );

  v_question_json := public.update_question_and_decision_atomic(
    p_project_id,
    p_clarification_run_id,
    p_question_id,
    p_question_patch,
    p_decision_id,
    p_decision_patch,
    p_expected_updated_at
  );

  return v_question_json;
end;
$$;

create or replace function public.review_proposal_atomic(
  p_project_id text,
  p_proposal_id text,
  p_expected_revision integer,
  p_proposal_patch jsonb,
  p_updated_draft jsonb default null,
  p_expected_draft_revision integer default null,
  p_revision_entry jsonb default null
)
returns jsonb
language plpgsql
security invoker
set search_path = pg_catalog, public
as $$
declare
  v_prop public.reconciliation_proposals%rowtype;
  v_draft public.working_draft_requirements%rowtype;
  v_req_id text;
begin
  select *
  into v_prop
  from public.reconciliation_proposals
  where project_id = p_project_id
    and id = p_proposal_id
  for update;

  if not found then
    raise exception 'Reconciliation proposal % not found', p_proposal_id using errcode = 'P0002';
  end if;

  if v_prop.revision <> p_expected_revision then
    raise exception 'Proposal revision mismatch: expected %, actual %',
      p_expected_revision, v_prop.revision
      using errcode = '40001';
  end if;

  if p_updated_draft is not null then
    v_req_id := p_updated_draft->>'requirement_id';
    select *
    into v_draft
    from public.working_draft_requirements
    where project_id = p_project_id
      and requirement_id = v_req_id
    for update;

    if not found then
      raise exception 'Working draft requirement % not found', v_req_id using errcode = 'P0002';
    end if;

    if p_expected_draft_revision is not null and v_draft.revision <> p_expected_draft_revision then
      raise exception 'Working draft revision mismatch: expected %, actual %',
        p_expected_draft_revision, v_draft.revision
        using errcode = '40001';
    end if;

    update public.working_draft_requirements
    set
      draft_description = p_updated_draft->>'draft_description',
      classification = p_updated_draft->>'classification',
      scope_type = p_updated_draft->>'scope_type',
      decision_owner = p_updated_draft->>'decision_owner',
      review_status = p_updated_draft->>'review_status',
      approval_state = p_updated_draft->>'approval_state',
      revision = (p_updated_draft->>'revision')::integer,
      applied_proposal_ids = coalesce(p_updated_draft->'applied_proposal_ids', '[]'::jsonb),
      updated_at = coalesce((p_updated_draft->>'updated_at')::timestamptz, timezone('utc', now()))
    where project_id = p_project_id
      and requirement_id = v_req_id;

    if p_revision_entry is not null then
      insert into public.draft_requirement_revisions (
        id,
        project_id,
        requirement_id,
        proposal_id,
        response_id,
        revision,
        previous_description,
        updated_description,
        previous_classification,
        updated_classification,
        previous_scope_type,
        updated_scope_type,
        approval_state,
        applied_by,
        applied_at
      )
      values (
        p_revision_entry->>'id',
        p_project_id,
        p_revision_entry->>'requirement_id',
        p_revision_entry->>'proposal_id',
        p_revision_entry->>'response_id',
        (p_revision_entry->>'revision')::integer,
        p_revision_entry->>'previous_description',
        p_revision_entry->>'updated_description',
        p_revision_entry->>'previous_classification',
        p_revision_entry->>'updated_classification',
        p_revision_entry->>'previous_scope_type',
        p_revision_entry->>'updated_scope_type',
        p_revision_entry->>'approval_state',
        p_revision_entry->>'applied_by',
        coalesce((p_revision_entry->>'applied_at')::timestamptz, timezone('utc', now()))
      );
    end if;
  end if;

  update public.reconciliation_proposals
  set
    review_status = p_proposal_patch->>'review_status',
    reviewed_by = p_proposal_patch->>'reviewed_by',
    review_note = p_proposal_patch->>'review_note',
    reviewed_at = (p_proposal_patch->>'reviewed_at')::timestamptz,
    applied_to_draft = (p_proposal_patch->>'applied_to_draft')::boolean,
    applied_at = (p_proposal_patch->>'applied_at')::timestamptz,
    approval_state = case
      when p_proposal_patch ? 'approval_state' then p_proposal_patch->>'approval_state'
      else approval_state
    end,
    revision = (p_proposal_patch->>'revision')::integer,
    updated_at = coalesce((p_proposal_patch->>'updated_at')::timestamptz, timezone('utc', now()))
  where project_id = p_project_id
    and id = p_proposal_id
    and revision = p_expected_revision
  returning * into v_prop;

  return to_jsonb(v_prop);
end;
$$;

revoke all on function public.update_brief_with_revision(
  text, text, integer, integer, text, text, jsonb, text, integer, text, text, text, text, timestamptz
) from public;
grant execute on function public.update_brief_with_revision(
  text, text, integer, integer, text, text, jsonb, text, integer, text, text, text, text, timestamptz
) to authenticated;

revoke all on function public.update_question_and_decision_atomic(
  text, text, text, jsonb, text, jsonb, timestamptz
) from public;
grant execute on function public.update_question_and_decision_atomic(
  text, text, text, jsonb, text, jsonb, timestamptz
) to authenticated;

revoke all on function public.append_clarification_response_atomic(
  text, text, jsonb, text, jsonb, text, jsonb, timestamptz
) from public;
grant execute on function public.append_clarification_response_atomic(
  text, text, jsonb, text, jsonb, text, jsonb, timestamptz
) to authenticated;

revoke all on function public.review_proposal_atomic(
  text, text, integer, jsonb, jsonb, integer, jsonb
) from public;
grant execute on function public.review_proposal_atomic(
  text, text, integer, jsonb, jsonb, integer, jsonb
) to authenticated;
