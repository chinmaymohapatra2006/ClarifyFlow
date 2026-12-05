/**
 * Interim TypeScript domain contracts synchronized with backend Pydantic schemas
 * (`backend/app/schemas/`).
 *
 * Migration path: Once domain endpoints are exposed in FastAPI, generate these
 * types directly from `/openapi.json` (e.g. via `openapi-typescript`).
 * Business validation rules remain enforced exclusively on the backend.
 */

export type WorkflowStatus =
  | "new_project"
  | "input_added"
  | "analysis_pending"
  | "analysis_completed"
  | "human_review_pending"
  | "clarification_pending"
  | "ready_for_analysis"
  | "draft_brief_available"
  | "brief_reviewed";

export type SourceType =
  | "written_message"
  | "email"
  | "phone_call_notes"
  | "virtual_meeting_notes"
  | "in_person_meeting_notes"
  | "document"
  | "client_answer";

export type EvidenceOrigin =
  | "client_direct"
  | "freelancer_meeting_notes"
  | "ai_inferred"
  | "ai_proposed"
  | "document_extract";

export type ClientConfirmationState =
  | "unverified"
  | "client_stated"
  | "client_approved"
  | "disputed";

export type RequirementClassification = "confirmed" | "unclear" | "missing";

export type ScopeType =
  | "positive_requirement"
  | "explicit_exclusion"
  | "tentative_idea"
  | "developer_proposal";

export type DecisionOwner =
  | "client_decides"
  | "developer_proposes"
  | "decision_deferred"
  | "unassigned";

export type ApprovalState = "not_approved" | "awaiting_approval" | "approved" | "rejected";

export type ReviewStatus = "pending_review" | "reviewed" | "needs_correction";

export type PriorityLevel = "blocking" | "important" | "preference";

export type QuestionType =
  | "ambiguity_resolution"
  | "missing_information"
  | "decision_ownership"
  | "conflict_resolution"
  | "confirmation";

export type AnswerType =
  | "free_text"
  | "multiple_choice"
  | "client_specifies"
  | "developer_proposes"
  | "decide_later"
  | "not_required";

export type QuestionStatus = "pending" | "answered" | "deferred" | "resolved" | "not_required";

export type EvidenceVerificationStatus =
  | "verified_exact_match"
  | "unverified"
  | "missing_source"
  | "quote_not_found"
  | "offset_mismatch"
  | "not_applicable_missing_requirement";

export interface SourceRecord {
  source_id: string;
  project_id: string;
  source_type: SourceType;
  title?: string | null;
  content: string;
  entered_by: string;
  client_confirmation: ClientConfirmationState;
  evidence_origin: EvidenceOrigin;
  source_date: string | null;
  created_at: string;
  updated_at?: string | null;
  revision?: number;
  filename: string | null;
  page_number: number | null;
  section: string | null;
}

export interface EvidenceRecord {
  evidence_id: string;
  requirement_id: string;
  source_id: string;
  quoted_text: string;
  start_offset: number | null;
  end_offset: number | null;
  page_number: number | null;
  section: string | null;
  verification_status: EvidenceVerificationStatus;
}

export interface RequirementRecord {
  requirement_id: string;
  project_id: string;
  title: string;
  description: string;
  category: string;
  classification: RequirementClassification;
  scope_type: ScopeType;
  decision_owner: DecisionOwner;
  approval_state: ApprovalState;
  review_status: ReviewStatus;
  priority: PriorityLevel;
  evidence_ids: string[];
  reason: string;
  has_conflict: boolean;
  conflict_note: string | null;
}

export interface ClarificationQuestion {
  question_id: string;
  project_id: string;
  analysis_run_id?: string;
  related_requirement_id: string;
  related_requirement_ids?: string[];
  related_issue_ids?: string[];
  source_ids?: string[];
  evidence_ids?: string[];
  question_text: string;
  original_question_text?: string | null;
  reason: string;
  priority: PriorityLevel;
  priority_reason?: string;
  question_type: QuestionType;
  question_group?: QuestionGroup;
  answer_type: AnswerType;
  decision_ownership_options: (DecisionOwner | DecisionDispositionOption | string)[];
  status: QuestionStatus;
  review_status?: ReviewStatus;
  ready_to_share?: boolean;
  selected_decision_option?: AnswerType | null;
  decision_owner?: DecisionOwner;
  developer_can_recommend?: boolean;
  proposal_text?: string | null;
  approval_state?: ApprovalState;
  client_confirmation?: ClientConfirmationState;
  latest_response_summary?: string | null;
  response_count?: number;
  answer_completeness?: AnswerCompleteness | null;
  follow_up_suggestions?: string[];
  linked_reconciliation_id?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export type AnswerCompleteness =
  | "complete"
  | "partial"
  | "ambiguous"
  | "conflicting"
  | "deferred"
  | "unrelated";

export type ProposalChangeType =
  | "clarify_requirement"
  | "update_description"
  | "resolve_missing_decision"
  | "narrow_ambiguity"
  | "propose_scope_exclusion"
  | "propose_scope_addition"
  | "scope_revision"
  | "preserve_deferred";

export type ProposalReviewAction = "accept_for_draft" | "reject" | "defer_review";

export type ProposalReviewState =
  | "pending_review"
  | "accepted_for_draft"
  | "rejected"
  | "deferred_review";

export interface InterpretedFact {
  field: string;
  value: string;
  confidence_note: string;
}

export interface CrossQuestionMatch {
  target_question_id: string;
  related_requirement_ids: string[];
  summary: string;
  completeness: AnswerCompleteness;
}

export interface DetectedAnswerConflict {
  related_requirement_id: string;
  existing_statement: string;
  response_statement: string;
  conflict_description: string;
  requires_human_review: boolean;
}

export interface ResponseInterpretation {
  interpretation_id: string;
  project_id: string;
  question_id: string;
  response_id: string;
  response_ids: string[];
  analysis_run_id: string;
  completeness: AnswerCompleteness;
  addresses_question: boolean;
  interpreted_facts: InterpretedFact[];
  remaining_uncertainties: string[];
  detected_conflicts: DetectedAnswerConflict[];
  cross_question_matches: CrossQuestionMatch[];
  follow_up_questions: string[];
  decision_ownership_effect: DecisionOwner;
  requires_human_review: boolean;
  source_fingerprint: string;
  created_at: string;
}

export interface ReconciliationProposal {
  proposal_id: string;
  reconciliation_run_id: string;
  project_id: string;
  response_id: string;
  question_id: string;
  related_requirement_ids: string[];
  related_issue_ids: string[];
  change_type: ProposalChangeType;
  current_value: string;
  proposed_value: string;
  reason: string;
  evidence_ids: string[];
  source_fingerprint: string;
  requirement_revision: number;
  revision: number;
  is_stale: boolean;
  review_status: ProposalReviewState;
  reviewed_by?: string | null;
  review_note?: string | null;
  reviewed_at?: string | null;
  applied_to_draft: boolean;
  applied_at?: string | null;
  approval_state: ApprovalState;
  client_confirmation: ClientConfirmationState;
  created_at: string;
  updated_at: string;
}

export interface WorkingDraftRequirement {
  requirement_id: string;
  project_id: string;
  title: string;
  original_description: string;
  draft_description: string;
  classification: RequirementClassification;
  scope_type: ScopeType;
  decision_owner: DecisionOwner;
  approval_state: ApprovalState;
  review_status: ReviewStatus;
  revision: number;
  evidence_ids: string[];
  applied_proposal_ids: string[];
  updated_at: string;
}

export interface DraftRequirementRevision {
  revision_id: string;
  project_id: string;
  requirement_id: string;
  proposal_id: string;
  response_id: string;
  revision: number;
  previous_description: string;
  updated_description: string;
  previous_classification: RequirementClassification;
  updated_classification: RequirementClassification;
  previous_scope_type: ScopeType;
  updated_scope_type: ScopeType;
  approval_state: ApprovalState;
  applied_by: string;
  applied_at: string;
}

export interface ReconciliationRunResult {
  reconciliation_run_id: string;
  project_id: string;
  question_id: string;
  response_ids: string[];
  clarification_run_id: string;
  analysis_run_id: string;
  source_fingerprint: string;
  is_stale: boolean;
  reused_in_flight?: boolean;
  provider: "gemini" | "groq" | "mock";
  model: string;
  prompt_version: string;
  fallback_used: boolean;
  retry_count: number;
  interpretation: ResponseInterpretation;
  proposals: ReconciliationProposal[];
  warnings: string[];
  rejected_proposals: string[];
  storage_mode?: "memory" | "supabase";
  storage_notice: string;
  created_at: string;
}

export interface ReconciliationProposalsListResponse {
  project_id: string;
  is_stale: boolean;
  source_fingerprint: string;
  proposals: ReconciliationProposal[];
  working_draft_requirements: WorkingDraftRequirement[];
  revision_history: DraftRequirementRevision[];
  interpretations: ResponseInterpretation[];
  storage_mode?: "memory" | "supabase";
  storage_notice: string;
}

export interface ProposalReviewRequest {
  action: ProposalReviewAction;
  expected_revision: number;
  review_note?: string;
}

export interface ProposalReviewResult {
  proposal: ReconciliationProposal;
  updated_requirement: WorkingDraftRequirement | null;
  revision_entry: DraftRequirementRevision | null;
  message: string;
}

export type QuestionGroup =
  | "project_scope"
  | "design_preferences"
  | "technical_decisions"
  | "content_and_responsibilities"
  | "timeline"
  | "integrations"
  | "conflicting_requirements"
  | "other";

export type DecisionDispositionOption =
  | "client_specifies"
  | "developer_proposes"
  | "decide_later"
  | "not_required";

export type DecisionStatus =
  | "unresolved"
  | "awaiting_client_input"
  | "awaiting_proposal"
  | "awaiting_approval"
  | "deferred"
  | "exclusion_proposed";

export interface ClarificationResponse {
  response_id: string;
  question_id: string;
  project_id: string;
  related_requirement_id: string;
  answer_type: AnswerType;
  decision_option?: AnswerType | null;
  decision_owner?: DecisionOwner;
  response_text: string | null;
  explanatory_note?: string | null;
  proposal_text?: string | null;
  selected_option: string | null;
  responded_by: string;
  response_source_type?: SourceType;
  provided_by_client_directly?: boolean;
  client_confirmation?: ClientConfirmationState;
  approval_state?: ApprovalState;
  responded_at: string;
  creates_conflict: boolean;
  conflict_summary: string | null;
}

export interface DeveloperProposal {
  proposal_id: string;
  requirement_id: string;
  proposed_solution: string;
  rationale: string;
  proposed_by: string;
  approval_state: ApprovalState;
}

export interface DecisionRecord {
  decision_id: string;
  project_id?: string | null;
  related_question_id?: string | null;
  requirement_id: string;
  decision_owner: DecisionOwner;
  decision_status?: DecisionStatus;
  selected_option?: AnswerType | null;
  proposed_solution: string | null;
  recorded_response?: string | null;
  recorded_by?: string | null;
  response_source_type?: SourceType | null;
  client_confirmation?: ClientConfirmationState;
  approval_state: ApprovalState;
  origin_of_decision: EvidenceOrigin;
  review_status: ReviewStatus;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface ClarificationRunResult {
  clarification_run_id: string;
  project_id: string;
  project_category: string;
  analysis_run_id: string;
  extraction_run_id: string;
  generation_status: "completed" | "completed_with_warnings" | "stale";
  source_fingerprint: string;
  source_revisions: Record<string, number>;
  is_stale: boolean;
  reused_in_flight?: boolean;
  provider: "gemini" | "groq" | "mock";
  model: string;
  prompt_version: string;
  fallback_used: boolean;
  retry_count: number;
  max_questions_limit: number;
  total_unresolved_issues: number;
  deferred_issue_ids: string[];
  remaining_unresolved_issue_ids: string[];
  questions: ClarificationQuestion[];
  decisions: DecisionRecord[];
  responses: ClarificationResponse[];
  warnings: string[];
  rejected_questions: string[];
  storage_mode?: "memory" | "supabase";
  storage_notice: string;
  created_at: string;
  updated_at: string;
}

export interface ClarificationQuestionUpdateRequest {
  question_text?: string;
  ready_to_share?: boolean;
  review_status?: ReviewStatus;
  status?: "pending" | "deferred";
  decision_option?: DecisionDispositionOption;
  proposal_text?: string;
}

export interface ClarificationResponseCreateRequest {
  decision_option?: DecisionDispositionOption;
  response_text?: string;
  explanatory_note?: string;
  proposal_text?: string;
  response_source_type?: SourceType;
  provided_by_client_directly?: boolean;
}

export interface ClarificationQuestionDetailResponse {
  question: ClarificationQuestion;
  decision: DecisionRecord | null;
  responses: ClarificationResponse[];
}

export interface ClarificationResponseSubmitResult {
  response: ClarificationResponse;
  question: ClarificationQuestion;
  decision: DecisionRecord;
  message: string;
}

export type BriefDraftStatus = "draft_pending_review" | "reviewed" | "stale";

export interface DeliverableItem {
  requirement_id: string;
  title: string;
  description: string;
  provenance_note: string;
  requires_client_verification: boolean;
  evidence_ids?: string[];
  source_ids?: string[];
  approval_state?: ApprovalState;
  review_status?: ReviewStatus;
  client_confirmation?: ClientConfirmationState;
  requirement_revision?: number;
  eligibility_reason?: string;
}

export interface BriefScopeItem {
  requirement_id: string;
  title: string;
  description: string;
  category: string;
  classification: RequirementClassification;
  scope_type: ScopeType;
  approval_state: ApprovalState;
  review_status: ReviewStatus;
  client_confirmation: ClientConfirmationState;
  decision_owner: DecisionOwner;
  priority: PriorityLevel;
  evidence_ids: string[];
  source_ids: string[];
  response_ids: string[];
  revision: number;
  provenance_note: string;
  has_conflict: boolean;
  requires_human_review: boolean;
}

export interface BriefExclusionItem {
  requirement_id: string;
  title: string;
  description: string;
  evidence_ids: string[];
  source_ids: string[];
  provenance_note: string;
  has_conflict: boolean;
}

export interface BriefTentativeItem {
  requirement_id: string;
  title: string;
  description: string;
  evidence_ids: string[];
  source_ids: string[];
  decision_status: string;
  provenance_note: string;
}

export interface BriefResponsibilityItem {
  item_id: string;
  owner: "client" | "developer" | "unassigned";
  statement: string;
  related_requirement_id: string | null;
  evidence_ids: string[];
  source_ids: string[];
  provenance_note: string;
  requires_confirmation: boolean;
}

export interface BriefPendingDecisionItem {
  issue_id: string;
  title: string;
  reason: string;
  priority: PriorityLevel;
  decision_status: string;
  decision_owner: DecisionOwner;
  related_requirement_ids: string[];
  related_question_id: string | null;
  question_text: string | null;
  proposed_solution: string | null;
  approval_state: ApprovalState;
}

export interface BriefConflictItem {
  conflict_id: string;
  title: string;
  conflict_type: string;
  description: string;
  statements: string[];
  related_requirement_ids: string[];
  source_ids: string[];
  evidence_ids: string[];
  priority: PriorityLevel;
  review_status: ReviewStatus;
}

export interface BriefAssumptionProposalItem {
  proposal_id: string;
  title: string;
  proposed_value: string;
  reason: string;
  related_requirement_ids: string[];
  question_id: string | null;
  decision_owner: DecisionOwner;
  review_status: string;
  approval_state: ApprovalState;
  proposed_by: string;
}

export interface BriefConstraintItem {
  constraint_id: string;
  constraint_type: "technical" | "budget" | "timeline" | "non_functional" | "platform";
  statement: string;
  related_requirement_id: string | null;
  evidence_ids: string[];
  source_ids: string[];
  is_approximate: boolean;
  requires_confirmation: boolean;
}

export interface BriefEvidenceLink {
  evidence_id: string;
  source_id: string;
  source_title: string;
  source_type: SourceType;
  evidence_origin: EvidenceOrigin;
  client_confirmation: ClientConfirmationState;
  requirement_id: string;
  quoted_text: string;
  verification_status: EvidenceVerificationStatus;
}

export interface BriefSectionBlock {
  section_key: string;
  section_number: number;
  title: string;
  summary_note: string;
  section_kind: "narrative" | "structured";
  editable: boolean;
  visible: boolean;
}

export interface BriefRevisionSummary {
  version: number;
  revision: number;
  event_type: "generated" | "edited" | "regenerated" | "marked_stale";
  overview_snapshot: string;
  edited_by: string;
  note?: string | null;
  created_at: string;
}

export type QualitySeverity = "blocking" | "warning" | "informational";

export interface BriefQualityIssue {
  code: string;
  severity: QualitySeverity;
  message: string;
  section_key?: string | null;
  related_record_ids?: string[];
  action_target?: "clarifications" | "sources" | "deliverables" | "regenerate" | "editor" | null;
  action_label?: string | null;
  related_question_id?: string | null;
}

export interface BriefQualitySummary {
  supported_requirements_count: number;
  approved_deliverables_count: number;
  preliminary_deliverables_count: number;
  pending_decisions_count: number;
  conflicts_count: number;
  exclusions_count: number;
  blocking_count: number;
  warning_count: number;
  info_count: number;
}

export interface BriefQualityReport {
  brief_id: string;
  project_id: string;
  version: number;
  revision: number;
  is_structurally_valid: boolean;
  is_stale: boolean;
  approval_state: ApprovalState;
  review_status: ReviewStatus;
  summary: BriefQualitySummary;
  issues: BriefQualityIssue[];
  checked_at: string;
}

export interface BriefTraceabilityEntry {
  statement_id: string;
  section_key: string;
  statement_summary: string;
  requirement_ids: string[];
  evidence_ids: string[];
  source_ids: string[];
  source_revisions: Record<string, number>;
  evidence_verification_status: EvidenceVerificationStatus;
  client_confirmation: ClientConfirmationState;
  approval_state: ApprovalState;
  is_stale: boolean;
  warnings: string[];
}

export interface BriefTraceabilityReport {
  brief_id: string;
  version: number;
  total_claims: number;
  supported_claims: number;
  pending_review_claims: number;
  stale_claims: number;
  entries: BriefTraceabilityEntry[];
}

export interface BriefDocumentItem {
  title: string;
  body: string;
  status_label: string;
  owner_label: string;
  priority?: string | null;
  evidence_count: number;
  source_titles: string[];
}

export interface BriefDocumentBlock {
  block_id: string;
  block_type:
    | "paragraph"
    | "bullet_list"
    | "deliverable_checklist"
    | "decision_list"
    | "responsibility_list"
    | "conflict_list"
    | "metadata_list";
  text?: string | null;
  items: BriefDocumentItem[];
  status_label?: string | null;
}

export interface BriefDocumentSection {
  section_id: string;
  section_number: number;
  heading: string;
  editable: boolean;
  blocks: BriefDocumentBlock[];
}

export interface ExportReadyBriefDocument {
  document_version: string;
  brief_id: string;
  project_id: string;
  version: number;
  revision: number;
  title: string;
  status_label: string;
  approval_state: ApprovalState;
  is_stale: boolean;
  generated_at: string;
  sections: BriefDocumentSection[];
  markdown_preview: string;
  plain_text_preview: string;
}

export interface BriefSectionDiff {
  section_key: string;
  section_title: string;
  previous_text: string;
  updated_text: string;
  changed: boolean;
  manual_edit_affected: boolean;
}

export interface BriefVersionComparison {
  project_id: string;
  old_brief_id: string;
  old_version: number;
  new_brief_id: string;
  new_version: number;
  changed_sections: string[];
  section_diffs: BriefSectionDiff[];
  added_pending_decisions: string[];
  removed_pending_decisions: string[];
  changed_requirement_ids: string[];
  changed_approved_deliverable_ids: string[];
  affected_manual_edits: string[];
  summary_note: string;
}

export interface ProjectBrief {
  brief_id?: string;
  project_id: string;
  project_category?: string;
  version?: number;
  revision?: number;
  title: string;
  overview: string;
  project_objectives?: string[];
  target_users?: string;
  confirmed_requirements: RequirementRecord[];
  confirmed_deliverables: DeliverableItem[];
  preliminary_deliverables?: DeliverableItem[];
  functional_requirements?: BriefScopeItem[];
  non_functional_requirements?: BriefScopeItem[];
  pending_scope?: BriefScopeItem[];
  constraints: string[];
  technical_constraints?: BriefConstraintItem[];
  responsibilities: string[];
  client_responsibilities?: BriefResponsibilityItem[];
  developer_responsibilities?: BriefResponsibilityItem[];
  unassigned_responsibilities?: BriefResponsibilityItem[];
  timeline: string;
  explicit_exclusions?: BriefExclusionItem[];
  tentative_future_scope?: BriefTentativeItem[];
  pending_decisions: DecisionRecord[];
  unresolved_decisions?: BriefPendingDecisionItem[];
  clarification_questions: ClarificationQuestion[];
  conflicts?: BriefConflictItem[];
  assumptions_and_proposals?: BriefAssumptionProposalItem[];
  source_references: string[];
  evidence_links?: BriefEvidenceLink[];
  section_blocks?: BriefSectionBlock[];
  section_notes?: Record<string, string>;
  template_id?: string;
  template_version?: string;
  source_fingerprint?: string;
  extraction_run_id?: string | null;
  analysis_run_id?: string | null;
  clarification_run_id?: string | null;
  is_stale?: boolean;
  stale_reason?: string | null;
  reused_in_flight?: boolean;
  status?: BriefDraftStatus;
  review_status: ReviewStatus;
  approval_state: ApprovalState;
  ai_wording_used?: boolean;
  wording_provider?: "gemini" | "groq" | "mock" | null;
  wording_model?: string | null;
  wording_prompt_version?: string | null;
  warnings?: string[];
  rejected_wording_attempts?: string[];
  revision_history?: BriefRevisionSummary[];
  manual_edit_fields?: string[];
  regeneration_notices?: string[];
  parent_brief_id?: string | null;
  quality_report?: BriefQualityReport | null;
  traceability_report?: BriefTraceabilityReport | null;
  document?: ExportReadyBriefDocument | null;
  storage_mode?: "memory" | "supabase";
  storage_notice?: string;
  generated_at?: string;
  updated_at?: string;
}

export interface BriefGenerateRequest {
  use_ai_wording?: boolean;
  force_regenerate?: boolean;
}

export interface BriefUpdateRequest {
  expected_revision: number;
  overview?: string;
  project_objectives?: string[];
  target_users?: string;
  timeline?: string;
  section_notes?: Record<string, string>;
  review_status?: ReviewStatus;
}

export interface BriefListResponse {
  project_id: string;
  is_stale: boolean;
  stale_reason?: string | null;
  latest_brief: ProjectBrief | null;
  items: ProjectBrief[];
  storage_mode: "memory" | "supabase";
  storage_notice: string;
}

export interface Project {
  project_id: string;
  owner_id?: string | null;
  title: string;
  description: string;
  category: string;
  created_at: string;
  updated_at: string;
  workflow_status: WorkflowStatus;
  revision?: number;
  analysis_stale?: boolean;
  sources: SourceRecord[];
  requirements: RequirementRecord[];
  evidence: EvidenceRecord[];
  questions: ClarificationQuestion[];
  decisions: DecisionRecord[];
  brief: ProjectBrief | null;
}

export interface SourceCreateRequest {
  source_type: SourceType;
  title?: string | null;
  content: string;
  entered_by?: string;
  client_confirmation?: ClientConfirmationState;
  evidence_origin?: EvidenceOrigin | null;
  source_date?: string | null;
}

export interface SourceUpdateRequest {
  source_type?: SourceType;
  title?: string | null;
  content?: string;
  source_date?: string | null;
  clear_source_date?: boolean;
  expected_revision?: number;
}

export interface ProjectCreateRequest {
  title: string;
  description?: string;
  category: string;
  sources?: SourceCreateRequest[];
}

export interface ProjectUpdateRequest {
  title?: string;
  description?: string;
  category?: string;
  expected_revision?: number;
}

export interface ProjectSummaryResponse {
  project_id: string;
  owner_id?: string | null;
  title: string;
  description: string;
  category: string;
  workflow_status: WorkflowStatus;
  revision?: number;
  analysis_stale?: boolean;
  source_count: number;
  created_at: string;
  updated_at: string;
}

export interface StorageModeResponse {
  storage_backend: "memory" | "supabase";
  auth_required: boolean;
}

export type ExtractionCategory =
  | "project_objective"
  | "functional"
  | "non_functional"
  | "deliverable"
  | "platform"
  | "technical_constraint"
  | "integration"
  | "timeline"
  | "responsibility"
  | "budget"
  | "exclusion"
  | "tentative";

export type StatedActor = "client" | "developer" | "shared" | "unspecified";

export type AnchorConfidence = "exact_unique" | "ambiguous_repeated" | "unresolved";
export type ValidationOutcome = "valid" | "needs_review" | "rejected_invalid_evidence" | "stale";

export interface ExtractionEvidenceItem {
  evidence: EvidenceRecord;
  source_type: SourceType;
  evidence_origin: EvidenceOrigin;
  client_confirmation: ClientConfirmationState;
  source_revision: number;
  requires_human_review: boolean;
  verification_reasons: string[];
  occurrence_count?: number;
  is_ambiguous_occurrence?: boolean;
  anchor_confidence?: AnchorConfidence;
}

export interface ExtractionCandidate {
  candidate_id: string;
  project_id: string;
  title: string;
  description: string;
  extraction_category: ExtractionCategory;
  scope_type: ScopeType;
  stated_actor: StatedActor;
  review_status: ReviewStatus;
  approval_state: ApprovalState;
  validation_outcome?: ValidationOutcome;
  needs_human_review?: boolean;
  evidence: ExtractionEvidenceItem[];
  has_valid_evidence: boolean;
  is_potential_conflict: boolean;
  conflict_note: string | null;
  is_possible_duplicate?: boolean;
  duplicate_note?: string | null;
  related_candidate_ids?: string[];
  validation_warnings: string[];
}

export interface ExtractionRunResult {
  run_id: string;
  project_id: string;
  extraction_status: "completed" | "completed_with_warnings" | "stale";
  source_fingerprint: string;
  source_revisions?: Record<string, number>;
  analyzed_source_count?: number;
  is_stale: boolean;
  reused_in_flight?: boolean;
  provider: "gemini" | "groq" | "mock";
  model: string;
  prompt_version: string;
  fallback_used: boolean;
  retry_count: number;
  candidates: ExtractionCandidate[];
  rejected_candidates: string[];
  warnings: string[];
  storage_notice: string;
  created_at: string;
}

export type ConflictType =
  | "numeric"
  | "inclusion_exclusion"
  | "timeline"
  | "responsibility"
  | "platform"
  | "technical_constraint"
  | "scope_revision"
  | "semantic";

export type ConflictStatus = "definite_contradiction" | "potential_contradiction";

export type MissingIssueType =
  | "scope_decision"
  | "implementation_choice"
  | "client_responsibility"
  | "technical_constraint"
  | "timeline_clarification"
  | "acceptance_criteria"
  | "optional_preference";

export type ClarificationApproach =
  | "client_must_choose"
  | "developer_recommendation_possible"
  | "defer_until_confirmed"
  | "confirm_exclusion_or_revision";

export interface RequirementAssessment {
  requirement_id: string;
  project_id: string;
  title: string;
  description: string;
  extraction_category: ExtractionCategory;
  scope_type: ScopeType;
  stated_actor: StatedActor;
  classification: "confirmed" | "unclear";
  reason: string;
  ambiguity_notes: string[];
  vague_terms: string[];
  priority: PriorityLevel;
  priority_reason?: string;
  review_required: boolean;
  review_status: ReviewStatus;
  approval_state: ApprovalState;
  decision_owner: DecisionOwner;
  is_tentative: boolean;
  is_explicit_exclusion: boolean;
  has_conflict: boolean;
  related_conflict_ids: string[];
  source_ids: string[];
  evidence: ExtractionEvidenceItem[];
  has_valid_evidence: boolean;
  requires_human_review: boolean;
}

export interface MissingDecisionIssue {
  issue_id: string;
  project_id: string;
  title: string;
  reason: string;
  classification: "missing";
  missing_issue_type?: MissingIssueType;
  category_topic: string;
  checklist_source: string;
  related_requirement_ids: string[];
  evidence_ids: string[];
  priority: PriorityLevel;
  priority_reason: string;
  is_conditional?: boolean;
  workflow_status: "pending_clarification";
  review_status: ReviewStatus;
  approval_state: ApprovalState;
  suggested_decision_owner: DecisionOwner;
  developer_can_recommend: boolean;
  recommended_clarification_approach?: ClarificationApproach;
}

export interface ConflictIssue {
  conflict_id: string;
  project_id: string;
  title: string;
  conflict_type: ConflictType;
  conflict_status?: ConflictStatus;
  conflicting_dimension?: string;
  description: string;
  related_requirement_ids: string[];
  source_ids: string[];
  evidence_ids: string[];
  statements: string[];
  priority: PriorityLevel;
  priority_reason: string;
  is_possible_revision: boolean;
  requires_human_review: boolean;
  review_status: ReviewStatus;
}

export interface AmbiguityAnalysisSummary {
  total_requirements: number;
  confirmed_count: number;
  unclear_count: number;
  missing_count: number;
  conflict_count: number;
  blocking_count: number;
  important_count: number;
  preference_count: number;
}

export interface AmbiguityAnalysisResult {
  analysis_id: string;
  project_id: string;
  project_category: string;
  extraction_run_id: string;
  analysis_status: "completed" | "completed_with_warnings" | "stale";
  source_fingerprint: string;
  source_revisions: Record<string, number>;
  is_stale: boolean;
  reused_in_flight?: boolean;
  provider: "gemini" | "groq" | "mock";
  model: string;
  prompt_version: string;
  fallback_used: boolean;
  retry_count: number;
  assessments: RequirementAssessment[];
  missing_decisions: MissingDecisionIssue[];
  conflicts: ConflictIssue[];
  summary: AmbiguityAnalysisSummary;
  warnings: string[];
  rejected_issues: string[];
  storage_notice: string;
  created_at: string;
}

export interface ProjectListResponse {
  items: ProjectSummaryResponse[];
  total: number;
  storage_mode: string;
}

export interface IntakeValidationResponse {
  project_id: string;
  is_valid: boolean;
  workflow_status: WorkflowStatus;
  source_count: number;
  errors: string[];
  message: string;
  project: Project;
}

export type WorkflowStageId =
  | "intake"
  | "extraction"
  | "analysis"
  | "clarification_generation"
  | "clarification_responses"
  | "brief_generation"
  | "brief_review";

export type ExecutableWorkflowStageId =
  | "extraction"
  | "analysis"
  | "clarification_generation"
  | "brief_generation";

export type WorkflowStageStatus =
  | "not_started"
  | "ready"
  | "running"
  | "completed"
  | "failed"
  | "stale"
  | "blocked";

export type WorkspaceTabId =
  | "capture"
  | "review"
  | "extract"
  | "ambiguity"
  | "clarifications"
  | "brief";

export interface WorkflowNextAction {
  action_id: string;
  label: string;
  description: string;
  target_stage: WorkflowStageId;
  tab_id: WorkspaceTabId;
  endpoint?: string | null;
  method?: "GET" | "POST" | "PATCH" | null;
  requires_ai: boolean;
  is_recommended: boolean;
}

export interface WorkflowRunRecord {
  run_id: string;
  project_id: string;
  stage: WorkflowStageId;
  status: "running" | "completed" | "failed" | "stale";
  source_fingerprint: string;
  upstream_run_id?: string | null;
  provider?: string | null;
  model?: string | null;
  prompt_version?: string | null;
  started_at: string;
  completed_at?: string | null;
  duration_ms?: number | null;
  error_code?: string | null;
  error_message?: string | null;
  is_current: boolean;
}

export interface WorkflowStageState {
  stage: WorkflowStageId;
  label: string;
  status: WorkflowStageStatus;
  ready: boolean;
  is_running: boolean;
  is_stale: boolean;
  current_run_id?: string | null;
  latest_attempt_status?: string | null;
  blocked_reasons: string[];
  prerequisite_stages: WorkflowStageId[];
  prerequisite_run_ids: Record<string, string>;
  last_error_code?: string | null;
  last_error_message?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  item_count: number;
  notes: string[];
  next_actions: WorkflowNextAction[];
}

export interface WorkflowStatusResponse {
  project_id: string;
  project_title: string;
  workflow_version: number;
  project_workflow_status: WorkflowStatus;
  current_stage: WorkflowStageId;
  source_count: number;
  source_fingerprint: string;
  has_active_operation: boolean;
  active_stage?: WorkflowStageId | null;
  zero_issues_outcome: boolean;
  brief_approval_state: ApprovalState;
  stages: WorkflowStageState[];
  recent_runs: WorkflowRunRecord[];
  next_actions: WorkflowNextAction[];
  dependency_graph: Record<string, string[]>;
  invalidation_rules: Record<string, string[]>;
  evaluated_at: string;
}

export interface WorkflowRunStepRequest {
  target_stage?: ExecutableWorkflowStageId;
  force_regenerate?: boolean;
  use_ai_wording?: boolean;
}

export interface WorkflowRunStepResult {
  executed_stage: ExecutableWorkflowStageId;
  reused_existing: boolean;
  run_id?: string | null;
  message: string;
  workflow: WorkflowStatusResponse;
}
