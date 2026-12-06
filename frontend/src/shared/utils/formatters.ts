import type {
  ApprovalState,
  ClientConfirmationState,
  DecisionOwner,
  DecisionStatus,
  EvidenceOrigin,
  EvidenceVerificationStatus,
  PriorityLevel,
  ReviewStatus,
  SourceType,
  WorkflowStageId,
  WorkflowStageStatus,
  WorkflowStatus,
} from "../../types/contracts";

const WORKFLOW_STATUS_LABELS: Record<WorkflowStatus, string> = {
  new_project: "New Project",
  input_added: "Sources Added",
  ready_for_analysis: "Intake Ready",
  analysis_pending: "Analysis Pending",
  analysis_completed: "Analysis Completed",
  human_review_pending: "Human Review Pending",
  clarification_pending: "Clarification Pending",
  draft_brief_available: "Draft Brief Available",
  brief_reviewed: "Brief Reviewed",
};

const WORKFLOW_STAGE_STATUS_LABELS: Record<WorkflowStageStatus, string> = {
  not_started: "Not Started",
  ready: "Ready",
  running: "Running",
  completed: "Completed",
  failed: "Failed",
  stale: "Stale",
  blocked: "Blocked",
};

const STAGE_LABELS: Record<WorkflowStageId, string> = {
  intake: "Project Intake",
  extraction: "Requirement Extraction",
  analysis: "Ambiguity Analysis",
  clarification_generation: "Clarification Questions",
  clarification_responses: "Responses & Review",
  brief_generation: "Project Brief Draft",
  brief_review: "Brief Review & Edits",
};

const SOURCE_TYPE_LABELS: Record<SourceType, string> = {
  written_message: "Written Message",
  email: "Email",
  phone_call_notes: "Phone Call Notes",
  virtual_meeting_notes: "Virtual Meeting Notes",
  in_person_meeting_notes: "In-Person Meeting Notes",
  document: "Document",
  client_answer: "Client Answer",
};

const EVIDENCE_ORIGIN_LABELS: Record<EvidenceOrigin, string> = {
  client_direct: "Client-written text",
  freelancer_meeting_notes: "Freelancer meeting notes",
  ai_inferred: "AI inferred",
  ai_proposed: "AI proposed",
  document_extract: "Document extract",
};

const APPROVAL_LABELS: Record<ApprovalState, string> = {
  not_approved: "Not approved",
  awaiting_approval: "Awaiting approval",
  approved: "Approved",
  rejected: "Rejected",
};

const CONFIRMATION_LABELS: Record<ClientConfirmationState, string> = {
  unverified: "Unverified",
  client_stated: "Client-stated (unapproved)",
  client_approved: "Client-approved",
  disputed: "Disputed",
};

const REVIEW_STATUS_LABELS: Record<ReviewStatus, string> = {
  pending_review: "Pending review",
  reviewed: "Reviewed internally",
  needs_correction: "Needs correction",
};

const DECISION_OWNER_LABELS: Record<DecisionOwner, string> = {
  client_decides: "Client specifies",
  developer_proposes: "Developer recommends",
  decision_deferred: "Decide later",
  unassigned: "Unassigned",
};

const DECISION_STATUS_LABELS: Record<DecisionStatus, string> = {
  unresolved: "Unresolved",
  awaiting_client_input: "Awaiting client input",
  awaiting_proposal: "Awaiting recommendation",
  awaiting_approval: "Awaiting client approval",
  deferred: "Deferred",
  exclusion_proposed: "Exclusion proposed",
};

const VERIFICATION_LABELS: Record<EvidenceVerificationStatus, string> = {
  verified_exact_match: "Verified exact quote",
  unverified: "Unverified quote",
  missing_source: "Source missing",
  quote_not_found: "Quote not found in source",
  offset_mismatch: "Quote position changed",
  not_applicable_missing_requirement: "Missing decision (no quote)",
};

const PRIORITY_LABELS: Record<PriorityLevel, string> = {
  blocking: "Blocking",
  important: "Important",
  preference: "Preference",
};

export function formatWorkflowStatus(status: WorkflowStatus | string): string {
  return WORKFLOW_STATUS_LABELS[status as WorkflowStatus] ?? status.replace(/_/g, " ");
}

export function formatStageStatus(status: WorkflowStageStatus): string {
  return WORKFLOW_STAGE_STATUS_LABELS[status] ?? status.replace(/_/g, " ");
}

export function formatStageLabel(stage: WorkflowStageId): string {
  return STAGE_LABELS[stage] ?? stage.replace(/_/g, " ");
}

export function formatSourceType(sourceType: SourceType | string): string {
  return SOURCE_TYPE_LABELS[sourceType as SourceType] ?? sourceType.replace(/_/g, " ");
}

export function formatEvidenceOrigin(origin: EvidenceOrigin | string): string {
  return EVIDENCE_ORIGIN_LABELS[origin as EvidenceOrigin] ?? origin.replace(/_/g, " ");
}

export function formatApprovalState(state: ApprovalState | string | undefined): string {
  if (!state) return "Not approved";
  return APPROVAL_LABELS[state as ApprovalState] ?? state.replace(/_/g, " ");
}

export function formatConfirmationState(
  state: ClientConfirmationState | string | undefined
): string {
  if (!state) return "Unverified";
  return CONFIRMATION_LABELS[state as ClientConfirmationState] ?? state.replace(/_/g, " ");
}

export function formatReviewStatus(status: ReviewStatus | string | undefined): string {
  if (!status) return "Pending review";
  return REVIEW_STATUS_LABELS[status as ReviewStatus] ?? status.replace(/_/g, " ");
}

export function formatDecisionOwner(owner: DecisionOwner | string | undefined): string {
  if (!owner) return "Unassigned";
  return DECISION_OWNER_LABELS[owner as DecisionOwner] ?? owner.replace(/_/g, " ");
}

export function formatDecisionStatus(status: DecisionStatus | string | undefined): string {
  if (!status) return "Unresolved";
  return DECISION_STATUS_LABELS[status as DecisionStatus] ?? status.replace(/_/g, " ");
}

export function formatVerificationStatus(
  status: EvidenceVerificationStatus | string | undefined
): string {
  if (!status) return "Unverified";
  return VERIFICATION_LABELS[status as EvidenceVerificationStatus] ?? status.replace(/_/g, " ");
}

export function formatPriority(priority: PriorityLevel | string | undefined): string {
  if (!priority) return "Important";
  return PRIORITY_LABELS[priority as PriorityLevel] ?? priority;
}

export function formatTimestamp(isoString: string | null | undefined): string {
  if (!isoString) return "—";
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  return date.toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}
