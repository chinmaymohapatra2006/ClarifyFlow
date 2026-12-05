"""Shared domain enumerations for ClarifyFlow's requirements discovery lifecycle."""

from enum import StrEnum


class WorkflowStatus(StrEnum):
    """Lifecycle stages of a ClarifyFlow project without implying client approval."""

    NEW_PROJECT = "new_project"
    INPUT_ADDED = "input_added"
    ANALYSIS_PENDING = "analysis_pending"
    ANALYSIS_COMPLETED = "analysis_completed"
    HUMAN_REVIEW_PENDING = "human_review_pending"
    CLARIFICATION_PENDING = "clarification_pending"
    READY_FOR_ANALYSIS = "ready_for_analysis"
    DRAFT_BRIEF_AVAILABLE = "draft_brief_available"
    BRIEF_REVIEWED = "brief_reviewed"


class SourceType(StrEnum):
    """Supported client communication and note channels."""

    WRITTEN_MESSAGE = "written_message"
    EMAIL = "email"
    PHONE_CALL_NOTES = "phone_call_notes"
    VIRTUAL_MEETING_NOTES = "virtual_meeting_notes"
    IN_PERSON_MEETING_NOTES = "in_person_meeting_notes"
    DOCUMENT = "document"
    CLIENT_ANSWER = "client_answer"


class EvidenceOrigin(StrEnum):
    """Distinguishes direct client statements from freelancer notes and AI output."""

    CLIENT_DIRECT = "client_direct"
    FREELANCER_MEETING_NOTES = "freelancer_meeting_notes"
    AI_INFERRED = "ai_inferred"
    AI_PROPOSED = "ai_proposed"
    DOCUMENT_EXTRACT = "document_extract"


class ClientConfirmationState(StrEnum):
    """Verification state of a source or statement with respect to client confirmation."""

    UNVERIFIED = "unverified"
    CLIENT_STATED = "client_stated"
    CLIENT_APPROVED = "client_approved"
    DISPUTED = "disputed"


class RequirementClassification(StrEnum):
    """Engine 2 classification separating confirmed facts from ambiguity and gaps."""

    CONFIRMED = "confirmed"
    UNCLEAR = "unclear"
    MISSING = "missing"


class ScopeType(StrEnum):
    """Scope boundary classification for a requirement."""

    POSITIVE_REQUIREMENT = "positive_requirement"
    EXPLICIT_EXCLUSION = "explicit_exclusion"
    TENTATIVE_IDEA = "tentative_idea"
    DEVELOPER_PROPOSAL = "developer_proposal"


class DecisionOwner(StrEnum):
    """Identifies who owns a technical or product decision."""

    CLIENT_DECIDES = "client_decides"
    DEVELOPER_PROPOSES = "developer_proposes"
    DECISION_DEFERRED = "decision_deferred"
    UNASSIGNED = "unassigned"


class ApprovalState(StrEnum):
    """Explicit client approval state, kept separate from AI classification."""

    NOT_APPROVED = "not_approved"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"


class ReviewStatus(StrEnum):
    """Human review progress on an extracted record or brief."""

    PENDING_REVIEW = "pending_review"
    REVIEWED = "reviewed"
    NEEDS_CORRECTION = "needs_correction"


class PriorityLevel(StrEnum):
    """Priority level for requirements and clarification questions."""

    BLOCKING = "blocking"
    IMPORTANT = "important"
    PREFERENCE = "preference"


class QuestionType(StrEnum):
    """Categorization of why a clarification question is being asked."""

    AMBIGUITY_RESOLUTION = "ambiguity_resolution"
    MISSING_INFORMATION = "missing_information"
    DECISION_OWNERSHIP = "decision_ownership"
    CONFLICT_RESOLUTION = "conflict_resolution"
    CONFIRMATION = "confirmation"


class AnswerType(StrEnum):
    """Expected response format for a clarification question."""

    FREE_TEXT = "free_text"
    MULTIPLE_CHOICE = "multiple_choice"
    CLIENT_SPECIFIES = "client_specifies"
    DEVELOPER_PROPOSES = "developer_proposes"
    DECIDE_LATER = "decide_later"
    NOT_REQUIRED = "not_required"


class QuestionStatus(StrEnum):
    """Lifecycle state of a clarification question."""

    PENDING = "pending"
    ANSWERED = "answered"
    DEFERRED = "deferred"
    RESOLVED = "resolved"
    NOT_REQUIRED = "not_required"


class EvidenceVerificationStatus(StrEnum):
    """Deterministic verification result for an EvidenceRecord."""

    VERIFIED_EXACT_MATCH = "verified_exact_match"
    UNVERIFIED = "unverified"
    MISSING_SOURCE = "missing_source"
    QUOTE_NOT_FOUND = "quote_not_found"
    OFFSET_MISMATCH = "offset_mismatch"
    NOT_APPLICABLE_MISSING_REQUIREMENT = "not_applicable_missing_requirement"
