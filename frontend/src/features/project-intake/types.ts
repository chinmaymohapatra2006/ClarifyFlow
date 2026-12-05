import type {
  ClientConfirmationState,
  EvidenceOrigin,
  Project,
  SourceRecord,
  SourceType,
  WorkflowStatus,
} from "../../types/contracts";

export type WrittenChannelOption = "client_message" | "email" | "other_written";
export type MeetingTypeOption =
  | "phone_call_notes"
  | "virtual_meeting_notes"
  | "in_person_meeting_notes";

export interface ProjectMetadataDraft {
  title: string;
  description: string;
  category: string;
}

export interface IntakeSourceRecord {
  source_id: string;
  project_id: string;
  source_type: SourceType;
  channel_kind: "written" | "meeting";
  title: string | null;
  content: string;
  entered_by: string;
  evidence_origin: EvidenceOrigin;
  client_confirmation: ClientConfirmationState;
  source_date: string | null;
  created_at: string;
  updated_at?: string | null;
  revision?: number;
}

export interface ProjectIntakeDraft {
  project_id: string;
  isBackendSynced: boolean;
  workflowStatus: WorkflowStatus;
  revision?: number;
  analysisStale?: boolean;
  created_at: string;
  updated_at: string;
  metadata: ProjectMetadataDraft;
  sources: IntakeSourceRecord[];
}

export interface WrittenSourceInput {
  channel: WrittenChannelOption;
  title?: string;
  content: string;
}

export interface MeetingNotesInput {
  meetingType: MeetingTypeOption;
  title?: string;
  meetingDate?: string;
  notes: string;
}

export interface PreparedAnalysisPayload {
  project: Project;
  sources: SourceRecord[];
}
