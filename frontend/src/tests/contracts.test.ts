import { describe, expect, it } from "vitest";
import type {
  ClarificationQuestion,
  DecisionRecord,
  EvidenceRecord,
  Project,
  ProjectBrief,
  RequirementRecord,
  SourceRecord,
} from "../types/api";

describe("Frontend domain TypeScript contracts", () => {
  it("supports constructing valid synchronized domain records", () => {
    const source: SourceRecord = {
      source_id: "SRC-001",
      project_id: "PROJ-001",
      source_type: "phone_call_notes",
      content: "Client requested five pages.",
      entered_by: "freelancer",
      client_confirmation: "unverified",
      evidence_origin: "freelancer_meeting_notes",
      source_date: null,
      created_at: "2026-12-05T12:00:00Z",
      filename: null,
      page_number: null,
      section: null,
    };

    const evidence: EvidenceRecord = {
      evidence_id: "EVD-001",
      requirement_id: "REQ-001",
      source_id: "SRC-001",
      quoted_text: "five pages",
      start_offset: 17,
      end_offset: 27,
      page_number: null,
      section: null,
      verification_status: "verified_exact_match",
    };

    const requirement: RequirementRecord = {
      requirement_id: "REQ-001",
      project_id: "PROJ-001",
      title: "Five-page website",
      description: "Build a five-page marketing website.",
      category: "functional",
      classification: "confirmed",
      scope_type: "positive_requirement",
      decision_owner: "unassigned",
      approval_state: "awaiting_approval",
      review_status: "pending_review",
      priority: "important",
      evidence_ids: [evidence.evidence_id],
      reason: "Stated in freelancer phone call notes.",
      has_conflict: false,
      conflict_note: null,
    };

    const question: ClarificationQuestion = {
      question_id: "Q-001",
      project_id: "PROJ-001",
      related_requirement_id: "REQ-001",
      question_text: "Which five pages should be included?",
      reason: "Page list was not specified.",
      priority: "important",
      question_type: "ambiguity_resolution",
      answer_type: "client_specifies",
      decision_ownership_options: ["client_decides"],
      status: "pending",
    };

    const decision: DecisionRecord = {
      decision_id: "DEC-001",
      requirement_id: "REQ-001",
      decision_owner: "developer_proposes",
      proposed_solution: null,
      approval_state: "awaiting_approval",
      origin_of_decision: "ai_proposed",
      review_status: "pending_review",
    };

    const brief: ProjectBrief = {
      project_id: "PROJ-001",
      title: "Draft Brief",
      overview: "Five-page website",
      confirmed_requirements: [requirement],
      confirmed_deliverables: [],
      constraints: [],
      responsibilities: [],
      timeline: "To be confirmed.",
      pending_decisions: [decision],
      clarification_questions: [question],
      source_references: [source.source_id],
      review_status: "pending_review",
      approval_state: "not_approved",
    };

    const project: Project = {
      project_id: "PROJ-001",
      title: "Marketing Site",
      description: "",
      category: "web_app",
      created_at: "2026-12-05T12:00:00Z",
      updated_at: "2026-12-05T12:00:00Z",
      workflow_status: "draft_brief_available",
      sources: [source],
      requirements: [requirement],
      evidence: [evidence],
      questions: [question],
      decisions: [decision],
      brief,
    };

    expect(project.brief?.approval_state).toBe("not_approved");
    expect(source.client_confirmation).toBe("unverified");
  });
});
