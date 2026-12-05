import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { resolveEvidenceAnchor } from "../features/extraction/evidenceAnchor";
import { ExtractionResultsPanel } from "../features/extraction/ExtractionResultsPanel";
import type { IntakeSourceRecord } from "../features/project-intake/types";
import type { ExtractionRunResult } from "../types/contracts";

const SAMPLE_SOURCES: IntakeSourceRecord[] = [
  {
    source_id: "SRC-001",
    project_id: "proj_1",
    source_type: "written_message",
    channel_kind: "written",
    title: null,
    content: "I need an online clothing store with online payments.",
    entered_by: "freelancer",
    evidence_origin: "client_direct",
    client_confirmation: "unverified",
    source_date: null,
    created_at: "2026-12-05T12:00:00Z",
  },
  {
    source_id: "SRC-002",
    project_id: "proj_1",
    source_type: "phone_call_notes",
    channel_kind: "meeting",
    title: "Call 1",
    content: "Discount coupons might be added later.",
    entered_by: "freelancer",
    evidence_origin: "freelancer_meeting_notes",
    client_confirmation: "unverified",
    source_date: null,
    created_at: "2026-12-05T12:01:00Z",
  },
];

const SAMPLE_RESULT: ExtractionRunResult = {
  run_id: "ext_001",
  project_id: "proj_1",
  extraction_status: "completed",
  source_fingerprint: "abc",
  is_stale: false,
  provider: "gemini",
  model: "gemini-2.5-flash",
  prompt_version: "extract-v1",
  fallback_used: false,
  retry_count: 0,
  candidates: [
    {
      candidate_id: "REQ-001",
      project_id: "proj_1",
      title: "Online payment functionality",
      description: "Customers can pay online.",
      extraction_category: "functional",
      scope_type: "positive_requirement",
      stated_actor: "developer",
      review_status: "pending_review",
      approval_state: "not_approved",
      has_valid_evidence: true,
      is_potential_conflict: false,
      conflict_note: null,
      validation_warnings: [],
      evidence: [
        {
          evidence: {
            evidence_id: "EVD-001",
            requirement_id: "REQ-001",
            source_id: "SRC-001",
            quoted_text: "online payments",
            start_offset: 37,
            end_offset: 52,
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
        },
      ],
    },
    {
      candidate_id: "REQ-002",
      project_id: "proj_1",
      title: "Discount coupons (tentative)",
      description: "Discount coupons might be added later.",
      extraction_category: "tentative",
      scope_type: "tentative_idea",
      stated_actor: "client",
      review_status: "pending_review",
      approval_state: "not_approved",
      has_valid_evidence: true,
      is_potential_conflict: false,
      conflict_note: null,
      validation_warnings: [],
      evidence: [
        {
          evidence: {
            evidence_id: "EVD-002",
            requirement_id: "REQ-002",
            source_id: "SRC-002",
            quoted_text: "might be added later",
            start_offset: 17,
            end_offset: 37,
            page_number: null,
            section: null,
            verification_status: "verified_exact_match",
          },
          source_type: "phone_call_notes",
          evidence_origin: "freelancer_meeting_notes",
          client_confirmation: "unverified",
          source_revision: 1,
          requires_human_review: true,
          verification_reasons: [],
        },
      ],
    },
  ],
  rejected_candidates: [],
  warnings: [],
  storage_notice: "Temporary session storage.",
  created_at: "2026-12-05T12:02:00Z",
};

describe("ExtractionResultsPanel", () => {
  it("triggers extraction on click and guards duplicate clicks while processing", async () => {
    const onRun = vi.fn().mockResolvedValue(SAMPLE_RESULT);
    const { rerender } = render(
      <ExtractionResultsPanel
        isBackendSynced
        sources={SAMPLE_SOURCES}
        runResult={null}
        isProcessing={false}
        error={null}
        isStale={false}
        onRunExtraction={onRun}
        onNavigateToSources={vi.fn()}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: /Extract Requirements/i }));
    await waitFor(() => expect(onRun).toHaveBeenCalledTimes(1));

    rerender(
      <ExtractionResultsPanel
        isBackendSynced
        sources={SAMPLE_SOURCES}
        runResult={null}
        isProcessing
        error={null}
        isStale={false}
        onRunExtraction={onRun}
        onNavigateToSources={vi.fn()}
      />
    );
    expect(screen.getByRole("button", { name: /Extracting/i })).toBeDisabled();
  });

  it("displays pending-review candidates, highlighted evidence quotes, and meeting-note provenance", () => {
    render(
      <ExtractionResultsPanel
        isBackendSynced
        sources={SAMPLE_SOURCES}
        runResult={SAMPLE_RESULT}
        isProcessing={false}
        error={null}
        isStale={false}
        onRunExtraction={vi.fn()}
        onNavigateToSources={vi.fn()}
      />
    );

    expect(screen.getByText("Online payment functionality")).toBeInTheDocument();
    expect(screen.getByText("Discount coupons (tentative)")).toBeInTheDocument();
    expect(screen.getAllByText(/Extracted — Pending Review/i).length).toBe(2);

    // Expand evidence for REQ-002 (meeting note)
    const buttons = screen.getAllByRole("button", { name: /View Evidence/i });
    fireEvent.click(buttons[1]);
    expect(screen.getByText(/Freelancer meeting notes \(unverified\)/i)).toBeInTheDocument();
    expect(screen.getByText("might be added later")).toBeInTheDocument();
  });

  it("renders stale-results banner, error retry state, and empty extraction state", () => {
    const onRetry = vi.fn().mockResolvedValue(null);
    const { rerender } = render(
      <ExtractionResultsPanel
        isBackendSynced
        sources={SAMPLE_SOURCES}
        runResult={SAMPLE_RESULT}
        isProcessing={false}
        error="Requirement extraction is temporarily unavailable. Your project information has been preserved."
        isStale
        onRunExtraction={onRetry}
        onNavigateToSources={vi.fn()}
      />
    );

    expect(screen.getByText(/Extraction results are stale/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Retry Extraction/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);

    rerender(
      <ExtractionResultsPanel
        isBackendSynced
        sources={SAMPLE_SOURCES}
        runResult={{ ...SAMPLE_RESULT, candidates: [] }}
        isProcessing={false}
        error={null}
        isStale={false}
        onRunExtraction={onRetry}
        onNavigateToSources={vi.fn()}
      />
    );
    expect(screen.getByText(/No explicit requirements extracted/i)).toBeInTheDocument();
  });

  it("handles Python Unicode code-point offsets accurately on emoji content and blocks arbitrary repeated highlights", () => {
    const unicodeContent = "🚀 Launch online store — Website banana hai.";
    // Python code-point indices for "online store" are [9, 21], whereas JS UTF-16 is [10, 22] due to 🚀
    const anchor = resolveEvidenceAnchor(unicodeContent, {
      ...SAMPLE_RESULT.candidates[0].evidence[0],
      evidence: {
        ...SAMPLE_RESULT.candidates[0].evidence[0].evidence,
        quoted_text: "online store",
        start_offset: 9,
        end_offset: 21,
      },
      occurrence_count: 1,
      is_ambiguous_occurrence: false,
      anchor_confidence: "exact_unique",
    });

    expect(anchor.anchored).toBe(true);
    expect(anchor.match).toBe("online store");
    expect(anchor.before).toBe("🚀 Launch ");

    const repeated = resolveEvidenceAnchor("The client needs login. Login needs guest option.", {
      ...SAMPLE_RESULT.candidates[0].evidence[0],
      evidence: {
        ...SAMPLE_RESULT.candidates[0].evidence[0].evidence,
        quoted_text: "login",
        start_offset: null,
        end_offset: null,
      },
      occurrence_count: 2,
      is_ambiguous_occurrence: true,
      anchor_confidence: "ambiguous_repeated",
    });

    expect(repeated.anchored).toBe(false);
    expect(repeated.ambiguous).toBe(true);
    expect(repeated.warning).toMatch(/appears multiple times/i);
  });

  it("switches independently between multi-source evidence and shows duplicate, conflict, and rejected warnings", () => {
    const multiResult: ExtractionRunResult = {
      ...SAMPLE_RESULT,
      source_revisions: { "SRC-001": 1, "SRC-002": 1 },
      rejected_candidates: ["Rejected 'Customer registration required': Semantic contradiction."],
      candidates: [
        {
          ...SAMPLE_RESULT.candidates[0],
          is_potential_conflict: true,
          conflict_note: "Conflicts with REQ-002",
          is_possible_duplicate: true,
          duplicate_note: "Possible duplicate of REQ-002",
          related_candidate_ids: ["REQ-002"],
          needs_human_review: true,
          validation_outcome: "needs_review",
          evidence: [
            SAMPLE_RESULT.candidates[0].evidence[0],
            SAMPLE_RESULT.candidates[1].evidence[0],
          ],
        },
      ],
    };

    render(
      <ExtractionResultsPanel
        isBackendSynced
        sources={SAMPLE_SOURCES}
        runResult={multiResult}
        isProcessing={false}
        error={null}
        isStale={false}
        onRunExtraction={vi.fn()}
        onNavigateToSources={vi.fn()}
      />
    );

    expect(screen.getByText(/Rejected Unsupported Candidates/i)).toBeInTheDocument();
    expect(screen.getByText("Possible duplicate")).toBeInTheDocument();
    expect(screen.getByText("Needs review")).toBeInTheDocument();
    expect(screen.getByText(/Related: REQ-002/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /View Evidence \(2\)/i }));

    // Filter to SRC-002 only
    const src2Btn = screen.getByRole("button", { name: /SRC-002 \(phone_call_notes\)/i });
    fireEvent.click(src2Btn);
    expect(src2Btn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("might be added later")).toBeInTheDocument();
    expect(screen.queryByText("online payments")).not.toBeInTheDocument();

    // Switch back to All sources
    fireEvent.click(screen.getByRole("button", { name: /All sources \(2\)/i }));
    expect(screen.getByText("online payments")).toBeInTheDocument();
    expect(screen.getByText("might be added later")).toBeInTheDocument();
  });
});
