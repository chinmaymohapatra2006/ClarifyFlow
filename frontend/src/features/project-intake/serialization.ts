import type {
  Project,
  ProjectCreateRequest,
  SourceCreateRequest,
  SourceRecord,
  SourceType,
} from "../../types/contracts";
import type {
  IntakeSourceRecord,
  PreparedAnalysisPayload,
  ProjectIntakeDraft,
  WrittenChannelOption,
} from "./types";

const MEETING_TYPES = new Set<SourceType>([
  "phone_call_notes",
  "virtual_meeting_notes",
  "in_person_meeting_notes",
]);

export function mapWrittenChannelToSourceType(channel: WrittenChannelOption): SourceType {
  if (channel === "email") {
    return "email";
  }
  return "written_message";
}

export function toCanonicalSourceRecord(source: IntakeSourceRecord): SourceRecord {
  return {
    source_id: source.source_id,
    project_id: source.project_id,
    source_type: source.source_type,
    title: source.title,
    content: source.content,
    entered_by: source.entered_by,
    client_confirmation: source.client_confirmation,
    evidence_origin: source.evidence_origin,
    source_date: source.source_date
      ? source.source_date.includes("T")
        ? source.source_date
        : `${source.source_date}T00:00:00Z`
      : null,
    created_at: source.created_at,
    updated_at: source.updated_at ?? null,
    revision: source.revision ?? 1,
    filename: null,
    page_number: null,
    section: null,
  };
}

export function toSourceCreateRequest(source: IntakeSourceRecord): SourceCreateRequest {
  return {
    source_type: source.source_type,
    title: source.title,
    content: source.content,
    entered_by: source.entered_by,
    client_confirmation: source.client_confirmation,
    evidence_origin: source.evidence_origin,
    source_date: source.source_date
      ? source.source_date.includes("T")
        ? source.source_date
        : `${source.source_date}T00:00:00Z`
      : null,
  };
}

export function toProjectCreateRequest(draft: ProjectIntakeDraft): ProjectCreateRequest {
  return {
    title: draft.metadata.title.trim(),
    description: draft.metadata.description.trim(),
    category: draft.metadata.category,
    sources: draft.sources.map(toSourceCreateRequest),
  };
}

export function fromBackendSourceRecord(src: SourceRecord): IntakeSourceRecord {
  const isoDate = src.source_date ? src.source_date.slice(0, 10) : null;
  return {
    source_id: src.source_id,
    project_id: src.project_id,
    source_type: src.source_type,
    channel_kind: MEETING_TYPES.has(src.source_type) ? "meeting" : "written",
    title: src.title ?? null,
    content: src.content,
    entered_by: src.entered_by,
    evidence_origin: src.evidence_origin,
    client_confirmation: src.client_confirmation,
    source_date: isoDate,
    created_at: src.created_at,
    updated_at: src.updated_at ?? null,
    revision: src.revision ?? 1,
  };
}

export function fromBackendProject(project: Project): ProjectIntakeDraft {
  return {
    project_id: project.project_id,
    isBackendSynced: true,
    workflowStatus: project.workflow_status,
    revision: project.revision ?? 1,
    analysisStale: project.analysis_stale ?? false,
    created_at: project.created_at,
    updated_at: project.updated_at,
    metadata: {
      title: project.title,
      description: project.description,
      category: project.category,
    },
    sources: project.sources.map(fromBackendSourceRecord),
  };
}

/**
 * Serialize a validated intake draft into canonical Project + SourceRecord[] contracts
 * ready for backend submission without inventing requirements or approvals.
 */
export function prepareAnalysisPayload(draft: ProjectIntakeDraft): PreparedAnalysisPayload {
  const sources = draft.sources.map(toCanonicalSourceRecord);

  const project: Project = {
    project_id: draft.project_id,
    title: draft.metadata.title.trim(),
    description: draft.metadata.description.trim(),
    category: draft.metadata.category,
    created_at: draft.created_at,
    updated_at: draft.updated_at,
    workflow_status:
      draft.isBackendSynced
        ? draft.workflowStatus
        : sources.length > 0
          ? "input_added"
          : "new_project",
    sources,
    requirements: [],
    evidence: [],
    questions: [],
    decisions: [],
    brief: null,
  };

  return { project, sources };
}
