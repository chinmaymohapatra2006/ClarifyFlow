import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../features/auth/AuthContext";
import { formatBriefForClipboard } from "../features/briefs/copyBrief";
import { ProjectBriefPanel } from "../features/briefs/ProjectBriefPanel";
import { ToastProvider } from "../shared/components/ToastContext";
import { ThemeProvider } from "../theme/ThemeContext";
import type { AmbiguityAnalysisResult, ProjectBrief } from "../types/contracts";

const SAMPLE_ANALYSIS: AmbiguityAnalysisResult = {
  analysis_id: "amb_1",
  project_id: "proj_1",
  project_category: "website_development",
  extraction_run_id: "ext_1",
  analysis_status: "completed",
  source_fingerprint: "fp_1",
  source_revisions: { "SRC-1": 1 },
  is_stale: false,
  provider: "mock",
  model: "mock-deterministic-v1",
  prompt_version: "ambiguity-v2",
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
    preference_count: 0,
  },
  assessments: [],
  missing_decisions: [],
  conflicts: [],
  warnings: [],
  rejected_issues: [],
  storage_notice: "Memory",
  created_at: "2026-12-06T00:00:00Z",
};

const SAMPLE_BRIEF: ProjectBrief = {
  brief_id: "brf_1",
  project_id: "proj_1",
  project_category: "website_development",
  version: 1,
  revision: 1,
  title: "Clothing E-commerce Website",
  overview: "Draft overview for an online clothing store.",
  project_objectives: ["Product browsing", "Online payments"],
  target_users: "Explicitly stated user groups: customers.",
  confirmed_requirements: [],
  confirmed_deliverables: [],
  preliminary_deliverables: [
    {
      requirement_id: "REQ-1",
      title: "Product browsing",
      description: "Customers browse clothing catalog.",
      provenance_note: "Supported in written client request; awaiting approval.",
      requires_client_verification: true,
      evidence_ids: ["EVD-1"],
      approval_state: "not_approved",
    },
  ],
  functional_requirements: [
    {
      requirement_id: "REQ-1",
      title: "Product browsing",
      description: "Customers browse clothing catalog.",
      category: "functional",
      classification: "confirmed",
      scope_type: "positive_requirement",
      approval_state: "not_approved",
      review_status: "pending_review",
      client_confirmation: "client_stated",
      decision_owner: "client_decides",
      priority: "important",
      evidence_ids: ["EVD-1"],
      source_ids: ["SRC-1"],
      response_ids: [],
      revision: 1,
      provenance_note: "Written request",
      has_conflict: false,
      requires_human_review: true,
    },
  ],
  non_functional_requirements: [],
  pending_scope: [],
  constraints: [],
  technical_constraints: [],
  responsibilities: ["Client: Provide product photos."],
  client_responsibilities: [
    {
      item_id: "RESP-1",
      owner: "client",
      statement: "Provide product photos.",
      related_requirement_id: "REQ-PHOTO",
      evidence_ids: ["EVD-1"],
      source_ids: ["SRC-1"],
      provenance_note: "Direct client note",
      requires_confirmation: false,
    },
  ],
  developer_responsibilities: [],
  unassigned_responsibilities: [],
  timeline: "To be confirmed.",
  explicit_exclusions: [
    {
      requirement_id: "REQ-EX",
      title: "Loyalty program",
      description: "We do not need a loyalty program.",
      evidence_ids: ["EVD-1"],
      source_ids: ["SRC-1"],
      provenance_note: "Direct exclusion",
      has_conflict: false,
    },
  ],
  tentative_future_scope: [
    {
      requirement_id: "REQ-TENT",
      title: "Discount coupons",
      description: "Might add discount coupons later.",
      evidence_ids: ["EVD-1"],
      source_ids: ["SRC-1"],
      decision_status: "tentative_not_approved",
      provenance_note: "Phone note",
    },
  ],
  pending_decisions: [],
  unresolved_decisions: [
    {
      issue_id: "ISS-PAY",
      title: "Payment provider selection",
      reason: "Gateway undecided.",
      priority: "important",
      decision_status: "Developer recommendation pending client approval",
      decision_owner: "developer_proposes",
      related_requirement_ids: ["REQ-PAY"],
      related_question_id: "QUE-2",
      question_text: "Preferred payment gateway?",
      proposed_solution: null,
      approval_state: "not_approved",
    },
  ],
  clarification_questions: [],
  conflicts: [],
  assumptions_and_proposals: [],
  source_references: ["SRC-1"],
  evidence_links: [
    {
      evidence_id: "EVD-1",
      source_id: "SRC-1",
      source_title: "Initial Request",
      source_type: "written_message",
      evidence_origin: "client_direct",
      client_confirmation: "client_stated",
      requirement_id: "REQ-1",
      quoted_text: "customers can browse products",
      verification_status: "verified_exact_match",
    },
  ],
  section_notes: {},
  is_stale: false,
  review_status: "pending_review",
  approval_state: "not_approved",
  status: "draft_pending_review",
  storage_mode: "memory",
  storage_notice: "Temporary session storage",
};

function wrap(ui: React.ReactElement) {
  return render(
    <ThemeProvider>
      <ToastProvider>{ui}</ToastProvider>
    </ThemeProvider>
  );
}

describe("ProjectBriefPanel & Engine 4 Frontend Integration", () => {
  it("formats copy-ready brief with Draft labels and never falsely labels unapproved items Approved", () => {
    const text = formatBriefForClipboard(SAMPLE_BRIEF);
    expect(text).toContain("Project Brief — Clothing E-commerce Website");
    expect(text).toContain("Status: Draft — Pending Review | Approval State: not_approved");
    expect(text).toContain("None yet (no requirements have verified client approval).");
    expect(text).toContain("[Awaiting Approval] Product browsing");
    expect(text).toContain("Provide product photos.");
    expect(text).toContain("Loyalty program");
  });

  it("calls Generate Project Brief, prevents duplicate clicks when generating, and separates approved vs preliminary deliverables", async () => {
    const onGenerate = vi.fn().mockResolvedValue(SAMPLE_BRIEF);

    const { rerender } = wrap(
      <ProjectBriefPanel
        projectTitle="Clothing Store"
        isBackendSynced={true}
        analysisResult={SAMPLE_ANALYSIS}
        isAnalysisStale={false}
        briefList={null}
        activeBrief={null}
        isLoading={false}
        isGenerating={false}
        isSaving={false}
        error={null}
        onGenerate={onGenerate}
        onSaveEdits={vi.fn()}
        onNavigateToSources={vi.fn()}
        onNavigateToClarifications={vi.fn()}
      />
    );

    const genButtons = screen.getAllByRole("button", { name: /Generate Project Brief/i });
    fireEvent.click(genButtons[0]);
    await waitFor(() =>
      expect(onGenerate).toHaveBeenCalledWith({ use_ai_wording: false, force_regenerate: false })
    );

    // Rerender in generating state -> buttons disabled cleanly
    rerender(
      <ThemeProvider>
        <ToastProvider>
          <ProjectBriefPanel
            projectTitle="Clothing Store"
            isBackendSynced={true}
            analysisResult={SAMPLE_ANALYSIS}
            isAnalysisStale={false}
            briefList={null}
            activeBrief={null}
            isLoading={false}
            isGenerating={true}
            isSaving={false}
            error={null}
            onGenerate={onGenerate}
            onSaveEdits={vi.fn()}
            onNavigateToSources={vi.fn()}
            onNavigateToClarifications={vi.fn()}
          />
        </ToastProvider>
      </ThemeProvider>
    );
    expect(screen.getAllByRole("button", { name: /Generate Project Brief/i })[0]).toBeDisabled();
  });

  it("renders structured sections, evidence inspection, clipboard handling, edit mode, and preserves edits on failed save", async () => {
    const writeText = vi
      .fn()
      .mockRejectedValueOnce(new Error("Clipboard denied"))
      .mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });

    const onSaveEdits = vi
      .fn()
      .mockRejectedValueOnce(new Error("Revision mismatch"))
      .mockResolvedValueOnce({
        ...SAMPLE_BRIEF,
        revision: 2,
        overview: "Revised storefront narrative.",
      });

    wrap(
      <ProjectBriefPanel
        projectTitle="Clothing Store"
        isBackendSynced={true}
        analysisResult={SAMPLE_ANALYSIS}
        isAnalysisStale={false}
        briefList={{
          project_id: "proj_1",
          is_stale: false,
          latest_brief: SAMPLE_BRIEF,
          items: [SAMPLE_BRIEF],
          storage_mode: "memory",
          storage_notice: "Temporary session storage",
        }}
        activeBrief={SAMPLE_BRIEF}
        isLoading={false}
        isGenerating={false}
        isSaving={false}
        error={null}
        onGenerate={vi.fn()}
        onSaveEdits={onSaveEdits}
        onNavigateToSources={vi.fn()}
        onNavigateToClarifications={vi.fn()}
      />
    );

    expect(screen.getByText(/No client-approved deliverables yet/i)).toBeInTheDocument();
    expect(screen.getByText(/Client-Approved Deliverables \(0\)/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Preliminary Deliverables — Awaiting Approval \(1\)/i)
    ).toBeInTheDocument();
    expect(screen.getByText("Provide product photos.")).toBeInTheDocument();
    expect(screen.getByText(/We do not need a loyalty program/i)).toBeInTheDocument();
    expect(screen.getByText(/Payment provider selection/i)).toBeInTheDocument();
    expect(screen.queryByText(/^Approved deliverable$/i)).not.toBeInTheDocument();

    // Evidence inspection opens exact quote
    const evBtn = screen.getByRole("button", { name: /Inspect evidence \(1\)/i });
    fireEvent.click(evBtn);
    expect(await screen.findByText(/customers can browse products/i)).toBeInTheDocument();

    // Clipboard error then success
    fireEvent.click(screen.getByRole("button", { name: /Copy Brief/i }));
    expect(await screen.findByText(/Clipboard denied/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Copy Brief/i }));
    expect(
      await screen.findByText(/Project brief copied to clipboard cleanly\./i)
    ).toBeInTheDocument();

    // Expand/collapse toggle
    const collapseButtons = screen.getAllByRole("button", { name: /Collapse/i });
    fireEvent.click(collapseButtons[0]);
    expect(screen.getByRole("button", { name: /Expand/i })).toBeInTheDocument();

    // Edit Brief -> fail once (must preserve input!) -> succeed on retry
    fireEvent.click(screen.getByRole("button", { name: /Edit Brief/i }));
    const overviewInput = screen.getByLabelText(/Project Overview/i) as HTMLTextAreaElement;
    fireEvent.change(overviewInput, { target: { value: "Revised storefront narrative." } });
    fireEvent.click(screen.getByRole("button", { name: /Save Changes/i }));

    expect(await screen.findByText(/Revision mismatch/i)).toBeInTheDocument();
    expect(overviewInput.value).toBe("Revised storefront narrative.");

    fireEvent.click(screen.getByRole("button", { name: /Save Changes/i }));
    expect(await screen.findByText(/Saved draft revision 2\./i)).toBeInTheDocument();
  });

  it("displays stale brief warning and disables Edit Brief when stale", () => {
    const staleBrief: ProjectBrief = {
      ...SAMPLE_BRIEF,
      is_stale: true,
      status: "stale",
      stale_reason: "Upstream sources changed.",
    };

    wrap(
      <ProjectBriefPanel
        projectTitle="Clothing Store"
        isBackendSynced={true}
        analysisResult={SAMPLE_ANALYSIS}
        isAnalysisStale={false}
        briefList={{
          project_id: "proj_1",
          is_stale: true,
          latest_brief: staleBrief,
          items: [staleBrief],
          storage_mode: "memory",
          storage_notice: "Temporary session storage",
        }}
        activeBrief={staleBrief}
        isLoading={false}
        isGenerating={false}
        isSaving={false}
        error={null}
        onGenerate={vi.fn()}
        onSaveEdits={vi.fn()}
        onNavigateToSources={vi.fn()}
        onNavigateToClarifications={vi.fn()}
      />
    );

    expect(screen.getByText(/Stale Project Brief:/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Edit Brief/i })).toBeDisabled();
  });

  it("renders /brief directory route cleanly", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/config/storage-mode")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ storage_backend: "memory", auth_required: false }),
          };
        }
        if (url.endsWith("/api/projects")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              items: [
                {
                  project_id: "proj_1",
                  title: "Clothing E-commerce Website",
                  description: "Online store",
                  category: "website_development",
                  workflow_status: "draft_brief_available",
                  source_count: 3,
                  created_at: "2026-12-06T00:00:00Z",
                  updated_at: "2026-12-06T00:00:00Z",
                },
              ],
              total: 1,
              storage_mode: "in_memory_development",
            }),
          };
        }
        return {
          ok: true,
          status: 200,
          json: async () => ({ status: "ok", service: "clarifyflow-backend", version: "0.1.0" }),
        };
      })
    );

    render(
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider>
            <MemoryRouter initialEntries={["/brief"]}>
              <AppRoutes />
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    );

    expect(
      await screen.findByText(/Evidence-Linked Project Briefs \(Engine 4\)/i)
    ).toBeInTheDocument();
    expect(await screen.findByText("Clothing E-commerce Website")).toBeInTheDocument();
  });

  it("renders real quality counts without fake percentages, opens clarifications from warnings, and previews clean Markdown", async () => {
    const onNavigateToClarifications = vi.fn();
    const briefWithQuality: ProjectBrief = {
      ...SAMPLE_BRIEF,
      quality_report: {
        brief_id: "brf_1",
        project_id: "proj_1",
        version: 1,
        revision: 1,
        is_structurally_valid: true,
        is_stale: false,
        approval_state: "not_approved",
        review_status: "pending_review",
        summary: {
          supported_requirements_count: 1,
          approved_deliverables_count: 0,
          preliminary_deliverables_count: 1,
          pending_decisions_count: 1,
          conflicts_count: 0,
          exclusions_count: 1,
          blocking_count: 0,
          warning_count: 1,
          info_count: 0,
        },
        issues: [
          {
            code: "PENDING_DECISIONS_OPEN",
            severity: "warning",
            message: "1 pending decision remains unanswered before final scope sign-off.",
            section_key: "pending_decisions",
            action_target: "clarifications",
            action_label: "Review Clarifications",
          },
        ],
        checked_at: "2026-12-06T00:00:00Z",
      },
      traceability_report: {
        brief_id: "brf_1",
        version: 1,
        total_claims: 3,
        supported_claims: 2,
        pending_review_claims: 1,
        stale_claims: 0,
        entries: [],
      },
    };

    wrap(
      <ProjectBriefPanel
        projectTitle="Clothing Store"
        isBackendSynced={true}
        analysisResult={SAMPLE_ANALYSIS}
        isAnalysisStale={false}
        briefList={{
          project_id: "proj_1",
          is_stale: false,
          latest_brief: briefWithQuality,
          items: [briefWithQuality],
          storage_mode: "memory",
          storage_notice: "Temporary session storage",
        }}
        activeBrief={briefWithQuality}
        isLoading={false}
        isGenerating={false}
        isSaving={false}
        error={null}
        onGenerate={vi.fn()}
        onSaveEdits={vi.fn()}
        onNavigateToSources={vi.fn()}
        onNavigateToClarifications={onNavigateToClarifications}
      />
    );

    expect(screen.getByText(/Quality & Readiness Diagnostics/i)).toBeInTheDocument();
    expect(screen.getByText(/0 blocking structural issues/i)).toBeInTheDocument();
    expect(screen.queryByText(/% ready/i)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Review Clarifications/i }));
    expect(onNavigateToClarifications).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: /Markdown Preview/i }));
    expect(await screen.findByText(/Export-Ready Markdown Preview/i)).toBeInTheDocument();
    expect(screen.getByText(/# Project Brief — Clothing E-commerce Website/i)).toBeInTheDocument();
    expect(screen.queryByText(/brf_1/)).not.toBeInTheDocument();
  });

  it("displays regeneration notices and compares brief versions v1 vs v2", async () => {
    const v1: ProjectBrief = { ...SAMPLE_BRIEF, brief_id: "brf_v1", version: 1, revision: 2 };
    const v2: ProjectBrief = {
      ...SAMPLE_BRIEF,
      brief_id: "brf_v2",
      version: 2,
      revision: 1,
      parent_brief_id: "brf_v1",
      regeneration_notices: [
        "Previous version v1 remains preserved with manual edits to: overview.",
      ],
    };
    const onCompareVersions = vi.fn().mockResolvedValue({
      project_id: "proj_1",
      old_brief_id: "brf_v1",
      old_version: 1,
      new_brief_id: "brf_v2",
      new_version: 2,
      changed_sections: ["overview"],
      section_diffs: [
        {
          section_key: "overview",
          section_title: "Project Overview",
          previous_text: "Edited v1 overview",
          updated_text: "Regenerated v2 overview",
          changed: true,
          manual_edit_affected: true,
        },
      ],
      added_pending_decisions: [],
      removed_pending_decisions: [],
      changed_requirement_ids: [],
      changed_approved_deliverable_ids: [],
      affected_manual_edits: ["overview"],
      summary_note: "Detected changes in 1 section.",
    });

    wrap(
      <ProjectBriefPanel
        projectTitle="Clothing Store"
        isBackendSynced={true}
        analysisResult={SAMPLE_ANALYSIS}
        isAnalysisStale={false}
        briefList={{
          project_id: "proj_1",
          is_stale: false,
          latest_brief: v2,
          items: [v1, v2],
          storage_mode: "memory",
          storage_notice: "Temporary session storage",
        }}
        activeBrief={v2}
        isLoading={false}
        isGenerating={false}
        isSaving={false}
        error={null}
        onCompareVersions={onCompareVersions}
        onClearComparison={vi.fn()}
        onGenerate={vi.fn()}
        onSaveEdits={vi.fn()}
        onNavigateToSources={vi.fn()}
        onNavigateToClarifications={vi.fn()}
      />
    );

    expect(screen.getByText(/Regeneration & Manual Edit Preservation/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Previous version v1 remains preserved with manual edits to: overview/i)
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Compare Versions$/i }));
    await waitFor(() => expect(onCompareVersions).toHaveBeenCalledWith(1, 2));
  });

  it("renders non-functional requirements, revision history, clears overview notes, and exports markdown", async () => {
    const onSaveEdits = vi.fn().mockResolvedValue({
      ...SAMPLE_BRIEF,
      revision: 2,
      section_notes: {},
    });
    const briefWithQualityAndRevisions: ProjectBrief = {
      ...SAMPLE_BRIEF,
      section_notes: { project_overview: "Temporary note" },
      non_functional_requirements: [
        {
          requirement_id: "REQ-NFR-1",
          title: "Fast page response",
          description: "Catalog pages load under 500ms.",
          category: "non_functional",
          classification: "confirmed",
          scope_type: "positive_requirement",
          approval_state: "not_approved",
          review_status: "pending_review",
          client_confirmation: "client_stated",
          decision_owner: "client_decides",
          priority: "important",
          evidence_ids: [],
          source_ids: ["SRC-1"],
          response_ids: [],
          revision: 1,
          provenance_note: "Written request",
          has_conflict: false,
          requires_human_review: true,
        },
      ],
      revision_history: [
        {
          version: 1,
          revision: 1,
          event_type: "generated",
          overview_snapshot: "Initial draft overview.",
          edited_by: "system",
          note: "Initial brief compilation",
          created_at: "2026-12-06T00:00:00Z",
        },
      ],
    };

    Object.defineProperty(navigator, "clipboard", {
      value: undefined,
      configurable: true,
    });
    const createObjectUrlSpy = vi.fn(() => "blob:clarifyflow-test");
    const revokeObjectUrlSpy = vi.fn();
    const anchorClickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => {});
    vi.stubGlobal("URL", {
      createObjectURL: createObjectUrlSpy,
      revokeObjectURL: revokeObjectUrlSpy,
    });

    wrap(
      <ProjectBriefPanel
        projectTitle="Clothing Store"
        isBackendSynced={true}
        analysisResult={SAMPLE_ANALYSIS}
        isAnalysisStale={false}
        briefList={{
          project_id: "proj_1",
          is_stale: false,
          latest_brief: briefWithQualityAndRevisions,
          items: [briefWithQualityAndRevisions],
          storage_mode: "memory",
          storage_notice: "Temporary session storage",
        }}
        activeBrief={briefWithQualityAndRevisions}
        isLoading={false}
        isGenerating={false}
        isSaving={false}
        error={null}
        onGenerate={vi.fn()}
        onSaveEdits={onSaveEdits}
        onNavigateToSources={vi.fn()}
        onNavigateToClarifications={vi.fn()}
      />
    );

    expect(screen.getByText(/Non-Functional & Quality Requirements/i)).toBeInTheDocument();
    expect(screen.getByText(/Fast page response:/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Expand$/i }));
    expect(await screen.findByText(/Initial brief compilation/i)).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: /Copy Markdown/i })[0]);
    expect(await screen.findByText(/Clipboard API unavailable/i)).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: /Download \.md/i })[0]);
    expect(createObjectUrlSpy).toHaveBeenCalledTimes(1);
    expect(anchorClickSpy).toHaveBeenCalledTimes(1);
    expect(revokeObjectUrlSpy).toHaveBeenCalledWith("blob:clarifyflow-test");
    anchorClickSpy.mockRestore();

    fireEvent.click(screen.getByRole("button", { name: /Edit Brief/i }));
    const noteInput = screen.getByLabelText(/Overview Review Note/i);
    expect((noteInput as HTMLInputElement).value).toBe("Temporary note");
    fireEvent.change(noteInput, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: /Save Changes/i }));

    await waitFor(() =>
      expect(onSaveEdits).toHaveBeenCalledWith(
        "brf_1",
        expect.objectContaining({
          section_notes: {},
        })
      )
    );
    vi.unstubAllGlobals();
  });
});
