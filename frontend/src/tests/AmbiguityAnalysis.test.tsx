import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AmbiguityAnalysisPanel } from "../features/ambiguity/AmbiguityAnalysisPanel";
import type { IntakeSourceRecord } from "../features/project-intake/types";
import type { AmbiguityAnalysisResult, ExtractionRunResult } from "../types/contracts";

const SAMPLE_SOURCES: IntakeSourceRecord[] = [
  {
    source_id: "SRC-001",
    project_id: "proj_1",
    source_type: "written_message",
    channel_kind: "written",
    title: "Client Msg",
    content: "Make a modern clothing website with online payments. Five pages.",
    entered_by: "freelancer",
    evidence_origin: "client_direct",
    client_confirmation: "unverified",
    source_date: null,
    created_at: "2026-12-05T12:00:00Z",
  },
  {
    source_id: "SRC-002",
    project_id: "proj_1",
    source_type: "email",
    channel_kind: "written",
    title: "Follow-up",
    content: "Actually we want six pages instead.",
    entered_by: "freelancer",
    evidence_origin: "client_direct",
    client_confirmation: "unverified",
    source_date: null,
    created_at: "2026-12-05T12:05:00Z",
  },
];

const SAMPLE_EXTRACTION: ExtractionRunResult = {
  run_id: "ext_001",
  project_id: "proj_1",
  extraction_status: "completed",
  source_fingerprint: "fp_1",
  is_stale: false,
  provider: "gemini",
  model: "gemini-2.5-flash",
  prompt_version: "extract-v2",
  fallback_used: false,
  retry_count: 0,
  candidates: [
    {
      candidate_id: "REQ-001",
      project_id: "proj_1",
      title: "Online payments",
      description: "Customers pay online.",
      extraction_category: "functional",
      scope_type: "positive_requirement",
      stated_actor: "developer",
      review_status: "pending_review",
      approval_state: "not_approved",
      has_valid_evidence: true,
      is_potential_conflict: false,
      conflict_note: null,
      validation_warnings: [],
      evidence: [],
    },
  ],
  rejected_candidates: [],
  warnings: [],
  storage_notice: "Temporary store",
  created_at: "2026-12-05T12:06:00Z",
};

const SAMPLE_ANALYSIS: AmbiguityAnalysisResult = {
  analysis_id: "amb_001",
  project_id: "proj_1",
  project_category: "website_development",
  extraction_run_id: "ext_001",
  analysis_status: "completed",
  source_fingerprint: "fp_1",
  source_revisions: { "SRC-001": 1, "SRC-002": 1 },
  is_stale: false,
  provider: "gemini",
  model: "gemini-2.5-flash",
  prompt_version: "ambiguity-v1",
  fallback_used: false,
  retry_count: 0,
  summary: {
    total_requirements: 2,
    confirmed_count: 1,
    unclear_count: 1,
    missing_count: 1,
    conflict_count: 1,
    blocking_count: 1,
    important_count: 1,
    preference_count: 1,
  },
  assessments: [
    {
      requirement_id: "REQ-001",
      project_id: "proj_1",
      title: "Online payments",
      description: "Support online payments.",
      extraction_category: "functional",
      scope_type: "positive_requirement",
      stated_actor: "developer",
      classification: "confirmed",
      reason: "Explicitly states online payments.",
      ambiguity_notes: [],
      vague_terms: [],
      priority: "important",
      review_required: true,
      review_status: "pending_review",
      approval_state: "not_approved",
      decision_owner: "unassigned",
      is_tentative: false,
      is_explicit_exclusion: false,
      has_conflict: false,
      related_conflict_ids: [],
      source_ids: ["SRC-001"],
      has_valid_evidence: true,
      requires_human_review: false,
      evidence: [
        {
          evidence: {
            evidence_id: "EVD-001",
            requirement_id: "REQ-001",
            source_id: "SRC-001",
            quoted_text: "online payments",
            start_offset: 36,
            end_offset: 51,
            page_number: null,
            section: null,
            verification_status: "verified_exact_match",
          },
          source_type: "written_message",
          evidence_origin: "client_direct",
          client_confirmation: "unverified",
          source_revision: 1,
          requires_human_review: false,
          verification_reasons: [],
          occurrence_count: 1,
          is_ambiguous_occurrence: false,
          anchor_confidence: "exact_unique",
        },
      ],
    },
    {
      requirement_id: "REQ-002",
      project_id: "proj_1",
      title: "Modern website design",
      description: "Make a modern clothing website.",
      extraction_category: "non_functional",
      scope_type: "positive_requirement",
      stated_actor: "developer",
      classification: "unclear",
      reason: "Modern design lacks measurable criteria.",
      ambiguity_notes: ["Clarify visual direction."],
      vague_terms: ["modern"],
      priority: "preference",
      review_required: true,
      review_status: "pending_review",
      approval_state: "not_approved",
      decision_owner: "unassigned",
      is_tentative: false,
      is_explicit_exclusion: false,
      has_conflict: true,
      related_conflict_ids: ["CNF-001"],
      source_ids: ["SRC-001"],
      has_valid_evidence: true,
      requires_human_review: true,
      evidence: [],
    },
  ],
  missing_decisions: [
    {
      issue_id: "ISS-001",
      project_id: "proj_1",
      title: "Payment provider selection",
      reason: "Online payments require choosing a gateway.",
      classification: "missing",
      category_topic: "payment_provider",
      checklist_source: "hybrid",
      related_requirement_ids: ["REQ-001"],
      evidence_ids: [],
      priority: "important",
      priority_reason: "Material implementation choice.",
      workflow_status: "pending_clarification",
      review_status: "pending_review",
      approval_state: "not_approved",
      suggested_decision_owner: "developer_proposes",
      developer_can_recommend: true,
    },
  ],
  conflicts: [
    {
      conflict_id: "CNF-001",
      project_id: "proj_1",
      title: "Conflicting quantities: Five pages vs Six pages",
      conflict_type: "scope_revision",
      conflict_status: "potential_contradiction",
      conflicting_dimension: "page_count",
      description: "Sources disagree on page count.",
      related_requirement_ids: ["REQ-002", "REQ-003"],
      source_ids: ["SRC-001", "SRC-002"],
      evidence_ids: ["EVD-001"],
      statements: ["SRC-001: Five pages.", "SRC-002: Actually six pages instead."],
      priority: "blocking",
      priority_reason: "Impacts project deliverables.",
      is_possible_revision: true,
      requires_human_review: true,
      review_status: "pending_review",
    },
  ],
  warnings: [],
  rejected_issues: [],
  storage_notice: "Temporary session storage.",
  created_at: "2026-12-05T12:08:00Z",
};

describe("AmbiguityAnalysisPanel", () => {
  it("runs Engine 2 analysis on click and disables button while processing", async () => {
    const onRun = vi.fn().mockResolvedValue(SAMPLE_ANALYSIS);
    const { rerender } = render(
      <AmbiguityAnalysisPanel
        isBackendSynced
        sources={SAMPLE_SOURCES}
        extractionResult={SAMPLE_EXTRACTION}
        isExtractionStale={false}
        analysisResult={null}
        isProcessing={false}
        error={null}
        isStale={false}
        onRunAnalysis={onRun}
        onNavigateToSources={vi.fn()}
        onNavigateToExtraction={vi.fn()}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: /Analyze Requirements/i }));
    await waitFor(() => expect(onRun).toHaveBeenCalledTimes(1));

    rerender(
      <AmbiguityAnalysisPanel
        isBackendSynced
        sources={SAMPLE_SOURCES}
        extractionResult={SAMPLE_EXTRACTION}
        isExtractionStale={false}
        analysisResult={null}
        isProcessing
        error={null}
        isStale={false}
        onRunAnalysis={onRun}
        onNavigateToSources={vi.fn()}
        onNavigateToExtraction={vi.fn()}
      />
    );
    expect(screen.getByRole("button", { name: /Analyzing/i })).toBeDisabled();
  });

  it("filters between Confirmed, Unclear, Missing, Conflicts, and Priority levels, and opens source evidence", () => {
    const onSources = vi.fn();
    render(
      <AmbiguityAnalysisPanel
        isBackendSynced
        sources={SAMPLE_SOURCES}
        extractionResult={SAMPLE_EXTRACTION}
        isExtractionStale={false}
        analysisResult={SAMPLE_ANALYSIS}
        isProcessing={false}
        error={null}
        isStale={false}
        onRunAnalysis={vi.fn()}
        onNavigateToSources={onSources}
        onNavigateToExtraction={vi.fn()}
      />
    );

    expect(screen.getByText("Online payments")).toBeInTheDocument();
    expect(screen.getByText("Modern website design")).toBeInTheDocument();
    expect(screen.getByText("Payment provider selection")).toBeInTheDocument();
    expect(screen.getByText(/Conflicting quantities/i)).toBeInTheDocument();
    expect(screen.getByText(/No fabricated client quote/i)).toBeInTheDocument();

    // Expand evidence & navigate to Sources
    fireEvent.click(screen.getByRole("button", { name: /View Evidence \(1\)/i }));
    fireEvent.click(screen.getByRole("button", { name: /View in Sources/i }));
    expect(onSources).toHaveBeenCalledTimes(1);

    // Filter to Unclear tab
    fireEvent.click(screen.getByRole("tab", { name: /Unclear \(1\)/i }));
    expect(screen.getByText("Modern website design")).toBeInTheDocument();
    expect(screen.queryByText("Online payments")).not.toBeInTheDocument();
    expect(screen.queryByText("Payment provider selection")).not.toBeInTheDocument();

    // Filter to Missing tab
    fireEvent.click(screen.getByRole("tab", { name: /Missing \(1\)/i }));
    expect(screen.getByText("Payment provider selection")).toBeInTheDocument();

    // Priority filter: Blocking hides Important missing decision and shows empty state
    fireEvent.click(screen.getByRole("button", { name: "blocking" }));
    expect(screen.queryByText("Payment provider selection")).not.toBeInTheDocument();
    expect(screen.getByText(/No missing decisions detected/i)).toBeInTheDocument();
  });

  it("displays stale warning and error retry state without hiding existing input", () => {
    const onRetry = vi.fn().mockResolvedValue(null);
    render(
      <AmbiguityAnalysisPanel
        isBackendSynced
        sources={SAMPLE_SOURCES}
        extractionResult={SAMPLE_EXTRACTION}
        isExtractionStale={false}
        analysisResult={SAMPLE_ANALYSIS}
        isProcessing={false}
        error="Ambiguity analysis is temporarily unavailable."
        isStale
        onRunAnalysis={onRetry}
        onNavigateToSources={vi.fn()}
        onNavigateToExtraction={vi.fn()}
      />
    );

    expect(screen.getByText(/Ambiguity analysis results are stale/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Approval: Not approved/i).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/Potential contradiction/i)).toBeInTheDocument();
    expect(screen.getByText(/Dimension: page_count/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Retry Analysis/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});
