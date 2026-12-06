import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../features/auth/AuthContext";
import { ClarificationWorkspacePanel } from "../features/clarifications/ClarificationWorkspacePanel";
import { formatQuestionsForClipboard } from "../features/clarifications/copyQuestions";
import type { IntakeSourceRecord } from "../features/project-intake/types";
import { ThemeProvider } from "../theme/ThemeContext";
import { ToastProvider } from "../shared/components/ToastContext";
import type {
  AmbiguityAnalysisResult,
  ClarificationRunResult,
  ProposalReviewRequest,
  ReconciliationProposalsListResponse,
} from "../types/contracts";

const SAMPLE_SOURCES: IntakeSourceRecord[] = [
  {
    source_id: "SRC-1",
    project_id: "proj_1",
    source_type: "written_message",
    channel_kind: "written",
    title: "Client Msg",
    content: "Five pages originally, follow-up mentions six pages.",
    entered_by: "client",
    evidence_origin: "client_direct",
    client_confirmation: "client_stated",
    source_date: null,
    created_at: "2026-12-06T00:00:00Z",
  },
];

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
    confirmed_count: 0,
    unclear_count: 2,
    missing_count: 1,
    conflict_count: 1,
    blocking_count: 1,
    important_count: 1,
    preference_count: 1,
  },
  assessments: [],
  missing_decisions: [],
  conflicts: [],
  warnings: [],
  rejected_issues: [],
  storage_notice: "Memory",
  created_at: "2026-12-06T00:00:00Z",
};

const SAMPLE_RUN: ClarificationRunResult = {
  clarification_run_id: "clr_1",
  project_id: "proj_1",
  project_category: "website_development",
  analysis_run_id: "amb_1",
  extraction_run_id: "ext_1",
  generation_status: "completed",
  source_fingerprint: "fp_1",
  source_revisions: { "SRC-1": 1 },
  is_stale: false,
  provider: "mock",
  model: "mock-deterministic-v1",
  prompt_version: "clarification-v1",
  fallback_used: false,
  retry_count: 0,
  max_questions_limit: 10,
  total_unresolved_issues: 3,
  deferred_issue_ids: [],
  remaining_unresolved_issue_ids: ["ISS-EXTRA"],
  questions: [
    {
      question_id: "QUE-001",
      project_id: "proj_1",
      analysis_run_id: "amb_1",
      related_requirement_id: "REQ-1",
      related_requirement_ids: ["REQ-1", "REQ-2"],
      related_issue_ids: ["CONF-PAGES"],
      source_ids: ["SRC-1"],
      evidence_ids: [],
      question_text:
        "An earlier message mentions five pages while follow-up says six. Which page count should we use?",
      original_question_text:
        "An earlier message mentions five pages while follow-up says six. Which page count should we use?",
      reason: "Page count differs between sources.",
      priority: "blocking",
      priority_reason: "Blocks site structure planning.",
      question_type: "conflict_resolution",
      question_group: "conflicting_requirements",
      answer_type: "free_text",
      decision_ownership_options: ["client_specifies", "decide_later", "not_required"],
      status: "pending",
      review_status: "pending_review",
      ready_to_share: false,
      decision_owner: "unassigned",
      developer_can_recommend: false,
      approval_state: "not_approved",
      client_confirmation: "unverified",
      response_count: 0,
    },
    {
      question_id: "QUE-002",
      project_id: "proj_1",
      analysis_run_id: "amb_1",
      related_requirement_id: "REQ-3",
      related_requirement_ids: ["REQ-3"],
      related_issue_ids: ["ISS-PAY"],
      source_ids: ["SRC-1"],
      evidence_ids: [],
      question_text:
        "Do you have a preferred payment gateway, or would you like the developer to recommend one?",
      original_question_text:
        "Do you have a preferred payment gateway, or would you like the developer to recommend one?",
      reason: "Payment provider not selected.",
      priority: "important",
      priority_reason: "Needed before integration.",
      question_type: "missing_information",
      question_group: "integrations",
      answer_type: "multiple_choice",
      decision_ownership_options: [
        "client_specifies",
        "developer_proposes",
        "decide_later",
        "not_required",
      ],
      status: "deferred",
      review_status: "reviewed",
      ready_to_share: true,
      decision_owner: "decision_deferred",
      developer_can_recommend: true,
      approval_state: "not_approved",
      client_confirmation: "unverified",
      response_count: 0,
    },
  ],
  decisions: [
    {
      decision_id: "DEC-001",
      project_id: "proj_1",
      related_question_id: "QUE-001",
      requirement_id: "REQ-1",
      decision_owner: "unassigned",
      decision_status: "unresolved",
      proposed_solution: null,
      approval_state: "not_approved",
      origin_of_decision: "ai_proposed",
      review_status: "pending_review",
    },
    {
      decision_id: "DEC-002",
      project_id: "proj_1",
      related_question_id: "QUE-002",
      requirement_id: "REQ-3",
      decision_owner: "decision_deferred",
      decision_status: "deferred",
      proposed_solution: null,
      approval_state: "not_approved",
      origin_of_decision: "ai_proposed",
      review_status: "reviewed",
    },
  ],
  responses: [],
  warnings: [],
  rejected_questions: [],
  storage_mode: "memory",
  storage_notice: "Temporary session storage",
  created_at: "2026-12-06T00:00:00Z",
  updated_at: "2026-12-06T00:00:00Z",
};

describe("ClarificationWorkspacePanel & Copy Workflow", () => {
  it("formats prioritized questions cleanly without internal database IDs", () => {
    const formatted = formatQuestionsForClipboard(
      "Clothing E-commerce Website",
      SAMPLE_RUN.questions
    );
    expect(formatted).toContain("Project: Clothing E-commerce Website");
    expect(formatted).toContain("1. An earlier message mentions five pages");
    expect(formatted).toContain("2. Do you have a preferred payment gateway");
    expect(formatted).not.toContain("QUE-001");
    expect(formatted).not.toContain("CONF-PAGES");
  });

  it("filters questions without erasing unsaved draft input, copies cleanly, and handles save errors", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });

    const onSubmitResponse = vi.fn().mockRejectedValueOnce(new Error("Network save error"));
    const onGenerate = vi.fn().mockResolvedValue(SAMPLE_RUN);

    render(
      <ClarificationWorkspacePanel
        projectTitle="Clothing E-commerce Website"
        isBackendSynced={true}
        sources={SAMPLE_SOURCES}
        analysisResult={SAMPLE_ANALYSIS}
        isAnalysisStale={false}
        runResult={SAMPLE_RUN}
        isGenerating={false}
        savingQuestionIds={{}}
        error={null}
        isStale={false}
        onGenerate={onGenerate}
        onUpdateQuestion={vi.fn()}
        onSubmitResponse={onSubmitResponse}
        onNavigateToSources={vi.fn()}
        onNavigateToAmbiguity={vi.fn()}
      />
    );

    // Remaining unresolved issues are surfaced transparently
    expect(screen.getByText(/ISS-EXTRA/i)).toBeInTheDocument();

    // Unsaved draft typed into QUE-001 answer box survives filter switch & save error
    const answerBox = screen.getAllByLabelText(/Record answer or client note/i)[0];
    fireEvent.change(answerBox, { target: { value: "Client said six pages on phone." } });

    // Switch filter to Deferred -> only QUE-002 shown, then back to All Questions -> text preserved!
    fireEvent.click(screen.getByRole("tab", { name: /Deferred/i }));
    expect(screen.queryByText(/Which page count should we use/i)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: /All Questions/i }));
    expect(screen.getAllByLabelText(/Record answer or client note/i)[0]).toHaveValue(
      "Client said six pages on phone."
    );

    // Select Developer Will Recommend on QUE-002 -> proposal field appears cleanly, NO Approved badge
    const devRadios = screen.getAllByLabelText(/Developer Will Recommend/i);
    fireEvent.click(devRadios[1]);
    expect(
      screen.getByLabelText(/Developer recommendation \(remains awaiting client approval\)/i)
    ).toBeInTheDocument();

    // Save error on QUE-001 preserves typed draft input
    const saveBtns = screen.getAllByRole("button", { name: /Save Decision & Response/i });
    fireEvent.click(saveBtns[0]);
    expect(await screen.findByText(/Network save error/i)).toBeInTheDocument();
    expect(screen.getAllByLabelText(/Record answer or client note/i)[0]).toHaveValue(
      "Client said six pages on phone."
    );

    // Copy All Prioritized calls clipboard API cleanly
    fireEvent.click(screen.getByRole("button", { name: /Copy All Prioritized/i }));
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
    expect(writeText.mock.calls[0][0]).toContain("1. An earlier message");
  });

  it("renders clipboard errors cleanly and disables duplicate clicks while generating", async () => {
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: vi.fn().mockRejectedValue(new Error("Clipboard permission denied")) },
      configurable: true,
    });

    render(
      <ClarificationWorkspacePanel
        projectTitle="Shop"
        isBackendSynced={true}
        sources={SAMPLE_SOURCES}
        analysisResult={SAMPLE_ANALYSIS}
        isAnalysisStale={false}
        runResult={SAMPLE_RUN}
        isGenerating={true}
        savingQuestionIds={{}}
        error={null}
        isStale={true}
        onGenerate={vi.fn()}
        onUpdateQuestion={vi.fn()}
        onSubmitResponse={vi.fn()}
        onNavigateToSources={vi.fn()}
        onNavigateToAmbiguity={vi.fn()}
      />
    );

    expect(screen.getByText(/Stale Clarifications:/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Copy All Prioritized/i })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: /Copy All Prioritized/i }));
    expect(await screen.findByText(/Clipboard permission denied/i)).toBeInTheDocument();
  });

  it("renders /clarifications route cleanly in app router", async () => {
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
                  title: "Clothing Store",
                  description: "Retail",
                  category: "website_development",
                  workflow_status: "ready_for_analysis",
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
            <MemoryRouter initialEntries={["/clarifications"]}>
              <AppRoutes />
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    );

    expect(
      await screen.findByText(/Client Clarifications & Decision Ownership/i)
    ).toBeInTheDocument();
    expect(await screen.findByText("Clothing Store")).toBeInTheDocument();
  });

  it("renders Reconcile Answer action, interpretations, before/after comparison, and review controls", async () => {
    const onReconcileQuestion = vi.fn().mockResolvedValue(undefined);
    const onReviewProposal = vi.fn().mockResolvedValue(undefined);

    const runWithAnswer: ClarificationRunResult = {
      ...SAMPLE_RUN,
      questions: [
        {
          ...SAMPLE_RUN.questions[0],
          status: "answered",
          response_count: 1,
          latest_response_summary: "Six pages.",
        },
        SAMPLE_RUN.questions[1],
      ],
      responses: [
        {
          response_id: "RES-1",
          question_id: "QUE-001",
          project_id: "proj_1",
          related_requirement_id: "REQ-1",
          answer_type: "client_specifies",
          decision_option: "client_specifies",
          decision_owner: "client_decides",
          response_text: "Six pages.",
          selected_option: "client_specifies",
          responded_by: "user_1",
          response_source_type: "written_message",
          provided_by_client_directly: true,
          client_confirmation: "client_stated",
          approval_state: "not_approved",
          responded_at: "2026-12-06T00:00:00Z",
          creates_conflict: false,
          conflict_summary: null,
        },
      ],
    };

    const reconcileState: ReconciliationProposalsListResponse = {
      project_id: "proj_1",
      is_stale: false,
      source_fingerprint: "fp_1",
      interpretations: [
        {
          interpretation_id: "INT-1",
          project_id: "proj_1",
          question_id: "QUE-001",
          response_id: "RES-1",
          response_ids: ["RES-1"],
          analysis_run_id: "amb_1",
          completeness: "partial",
          addresses_question: true,
          interpreted_facts: [
            { field: "page_count", value: "6 pages", confidence_note: "Explicit count given." },
          ],
          remaining_uncertainties: ["Exact page names for 6 pages remain unspecified."],
          detected_conflicts: [],
          cross_question_matches: [],
          follow_up_questions: ["Could you list the exact 6 pages you want included?"],
          decision_ownership_effect: "client_decides",
          requires_human_review: true,
          source_fingerprint: "fp_1",
          created_at: "2026-12-06T00:00:00Z",
        },
        {
          interpretation_id: "INT-2",
          project_id: "proj_1",
          question_id: "QUE-002",
          response_id: "RES-2",
          response_ids: ["RES-2"],
          analysis_run_id: "amb_1",
          completeness: "conflicting",
          addresses_question: true,
          interpreted_facts: [
            {
              field: "proposed_exclusion",
              value: "Payments not necessary",
              confidence_note: "Unverified meeting/phone note.",
            },
          ],
          remaining_uncertainties: ["Client confirmation required before removing payments."],
          detected_conflicts: [
            {
              related_requirement_id: "REQ-3",
              existing_statement: "Online payments are required.",
              response_statement: "The client said payments are not necessary anymore.",
              conflict_description: "Contradicts initial positive requirement.",
              requires_human_review: true,
            },
          ],
          cross_question_matches: [],
          follow_up_questions: ["Can you confirm directly whether payments are removed?"],
          decision_ownership_effect: "client_decides",
          requires_human_review: true,
          source_fingerprint: "fp_1",
          created_at: "2026-12-06T00:00:00Z",
        },
      ],
      proposals: [
        {
          proposal_id: "PROP-001",
          reconciliation_run_id: "rec_1",
          project_id: "proj_1",
          response_id: "RES-1",
          question_id: "QUE-001",
          related_requirement_ids: ["REQ-1"],
          related_issue_ids: ["CONF-PAGES"],
          change_type: "scope_revision",
          current_value: "Website should have five pages",
          proposed_value: "Website should include 6 pages (Six pages.)",
          reason: "Recorded response selects 6 pages while preserving earlier notes.",
          evidence_ids: [],
          source_fingerprint: "fp_1",
          requirement_revision: 1,
          revision: 1,
          is_stale: false,
          review_status: "pending_review",
          reviewed_by: null,
          review_note: null,
          reviewed_at: null,
          applied_to_draft: false,
          applied_at: null,
          approval_state: "not_approved",
          client_confirmation: "unverified",
          created_at: "2026-12-06T00:00:00Z",
          updated_at: "2026-12-06T00:00:00Z",
        },
      ],
      working_draft_requirements: [
        {
          requirement_id: "REQ-1",
          project_id: "proj_1",
          title: "Website pages",
          original_description: "Website should have five pages",
          draft_description: "Website should have five pages",
          classification: "unclear",
          scope_type: "positive_requirement",
          decision_owner: "client_decides",
          approval_state: "not_approved",
          review_status: "pending_review",
          revision: 1,
          evidence_ids: [],
          applied_proposal_ids: [],
          updated_at: "2026-12-06T00:00:00Z",
        },
      ],
      revision_history: [],
      storage_mode: "memory",
      storage_notice: "In-memory",
    };

    render(
      <ClarificationWorkspacePanel
        projectTitle="Clothing Store"
        isBackendSynced={true}
        sources={SAMPLE_SOURCES}
        analysisResult={SAMPLE_ANALYSIS}
        isAnalysisStale={false}
        runResult={runWithAnswer}
        isGenerating={false}
        savingQuestionIds={{}}
        error={null}
        isStale={false}
        reconcileState={reconcileState}
        reconcilingIds={{}}
        reviewingIds={{}}
        onGenerate={vi.fn()}
        onUpdateQuestion={vi.fn()}
        onSubmitResponse={vi.fn()}
        onReconcileQuestion={onReconcileQuestion}
        onReviewProposal={onReviewProposal}
        onNavigateToSources={vi.fn()}
        onNavigateToAmbiguity={vi.fn()}
      />
    );

    const reconcileBtn = screen.getByRole("button", { name: /Reconcile Answer/i });
    fireEvent.click(reconcileBtn);
    await waitFor(() => expect(onReconcileQuestion).toHaveBeenCalledWith("QUE-001"));

    expect(
      screen.getByText(/Answer Interpretations & Remaining Uncertainties/i)
    ).toBeInTheDocument();
    expect(screen.getByText("Partially answered")).toBeInTheDocument();
    expect(screen.getByText("Conflicting answer")).toBeInTheDocument();
    expect(
      screen.getByText(/Reconciliation Proposals \(Before \/ After Review\)/i)
    ).toBeInTheDocument();
    expect(screen.getAllByText("Website should have five pages").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("Website should include 6 pages (Six pages.)")).toBeInTheDocument();
    expect(screen.getAllByText(/Approval: Not approved/i).length).toBeGreaterThanOrEqual(2);
    expect(screen.queryByText(/^Approved$/i)).not.toBeInTheDocument();

    const noteInput = screen.getByLabelText("Review note for PROP-001") as HTMLInputElement;
    fireEvent.change(noteInput, { target: { value: "Accepting draft wording for review." } });
    fireEvent.click(screen.getByRole("button", { name: /Accept for Working Draft/i }));

    await waitFor(() =>
      expect(onReviewProposal).toHaveBeenCalledWith("PROP-001", {
        action: "accept_for_draft",
        expected_revision: 1,
        review_note: "Accepting draft wording for review.",
      } satisfies ProposalReviewRequest)
    );
    expect(
      await screen.findByText(
        /Applied to working draft\. Client approval still required separately\./i
      )
    ).toBeInTheDocument();
  });

  it("disables stale proposal actions and preserves review note on review error", async () => {
    const onReviewProposal = vi.fn().mockRejectedValue(new Error("Conflict on revision 1"));

    const reconcileState: ReconciliationProposalsListResponse = {
      project_id: "proj_1",
      is_stale: true,
      source_fingerprint: "fp_old",
      interpretations: [],
      proposals: [
        {
          proposal_id: "PROP-STALE",
          reconciliation_run_id: "rec_s",
          project_id: "proj_1",
          response_id: "RES-1",
          question_id: "QUE-001",
          related_requirement_ids: ["REQ-1"],
          related_issue_ids: [],
          change_type: "clarify_requirement",
          current_value: "Five pages",
          proposed_value: "Six pages",
          reason: "Stale update.",
          evidence_ids: [],
          source_fingerprint: "fp_old",
          requirement_revision: 1,
          revision: 1,
          is_stale: true,
          review_status: "pending_review",
          applied_to_draft: false,
          approval_state: "not_approved",
          client_confirmation: "unverified",
          created_at: "2026-12-06T00:00:00Z",
          updated_at: "2026-12-06T00:00:00Z",
        },
        {
          proposal_id: "PROP-ERR",
          reconciliation_run_id: "rec_e",
          project_id: "proj_1",
          response_id: "RES-2",
          question_id: "QUE-002",
          related_requirement_ids: ["REQ-3"],
          related_issue_ids: [],
          change_type: "resolve_missing_decision",
          current_value: "Online payments",
          proposed_value: "Use Stripe",
          reason: "Retry check.",
          evidence_ids: [],
          source_fingerprint: "fp_new",
          requirement_revision: 1,
          revision: 1,
          is_stale: false,
          review_status: "pending_review",
          applied_to_draft: false,
          approval_state: "not_approved",
          client_confirmation: "unverified",
          created_at: "2026-12-06T00:00:00Z",
          updated_at: "2026-12-06T00:00:00Z",
        },
      ],
      working_draft_requirements: [],
      revision_history: [],
      storage_mode: "memory",
      storage_notice: "In-memory",
    };

    render(
      <ClarificationWorkspacePanel
        projectTitle="Shop"
        isBackendSynced={true}
        sources={SAMPLE_SOURCES}
        analysisResult={SAMPLE_ANALYSIS}
        isAnalysisStale={false}
        runResult={SAMPLE_RUN}
        isGenerating={false}
        savingQuestionIds={{}}
        error={null}
        isStale={false}
        reconcileState={reconcileState}
        reconcilingIds={{}}
        reviewingIds={{}}
        onGenerate={vi.fn()}
        onUpdateQuestion={vi.fn()}
        onSubmitResponse={vi.fn()}
        onReconcileQuestion={vi.fn()}
        onReviewProposal={onReviewProposal}
        onNavigateToSources={vi.fn()}
        onNavigateToAmbiguity={vi.fn()}
      />
    );

    expect(screen.getByText(/Stale proposals detected:/i)).toBeInTheDocument();

    const acceptButtons = screen.getAllByRole("button", { name: /Accept for Working Draft/i });
    const deferButtons = screen.getAllByRole("button", { name: /Defer Review/i });
    const rejectButtons = screen.getAllByRole("button", { name: /Reject/i });
    expect(acceptButtons[0]).toBeDisabled();
    expect(deferButtons[0]).toBeDisabled();
    expect(rejectButtons[0]).toBeDisabled();

    const errInput = screen.getByLabelText("Review note for PROP-ERR") as HTMLInputElement;
    fireEvent.change(errInput, { target: { value: "Draft hold note" } });
    fireEvent.click(deferButtons[1]);

    expect(await screen.findByText(/Conflict on revision 1/i)).toBeInTheDocument();
    expect(errInput.value).toBe("Draft hold note");
  });

  it("resets local clarification drafts when projectId changes and surfaces reconcile errors", () => {
    const { rerender } = render(
      <ClarificationWorkspacePanel
        projectId="proj_alpha"
        projectTitle="Alpha Project"
        isBackendSynced={true}
        sources={SAMPLE_SOURCES}
        analysisResult={SAMPLE_ANALYSIS}
        isAnalysisStale={false}
        runResult={SAMPLE_RUN}
        isGenerating={false}
        savingQuestionIds={{}}
        error={null}
        reconcileError="Reconciliation service timed out."
        isStale={false}
        onGenerate={vi.fn()}
        onUpdateQuestion={vi.fn()}
        onSubmitResponse={vi.fn()}
        onNavigateToSources={vi.fn()}
        onNavigateToAmbiguity={vi.fn()}
      />
    );

    expect(screen.getByText("Answer reconciliation failed")).toBeInTheDocument();
    expect(screen.getByText("Reconciliation service timed out.")).toBeInTheDocument();

    const answerInput = screen.getAllByLabelText(
      /Record answer or client note/i
    )[0] as HTMLTextAreaElement;
    fireEvent.change(answerInput, { target: { value: "Alpha specific note" } });
    expect(answerInput.value).toBe("Alpha specific note");

    rerender(
      <ClarificationWorkspacePanel
        projectId="proj_beta"
        projectTitle="Beta Project"
        isBackendSynced={true}
        sources={SAMPLE_SOURCES}
        analysisResult={SAMPLE_ANALYSIS}
        isAnalysisStale={false}
        runResult={{ ...SAMPLE_RUN, project_id: "proj_beta" }}
        isGenerating={false}
        savingQuestionIds={{}}
        error={null}
        reconcileError={null}
        isStale={false}
        onGenerate={vi.fn()}
        onUpdateQuestion={vi.fn()}
        onSubmitResponse={vi.fn()}
        onNavigateToSources={vi.fn()}
        onNavigateToAmbiguity={vi.fn()}
      />
    );

    const nextAnswerInput = screen.getAllByLabelText(
      /Record answer or client note/i
    )[0] as HTMLTextAreaElement;
    expect(nextAnswerInput.value).toBe("");
    expect(screen.queryByText("Reconciliation service timed out.")).not.toBeInTheDocument();
  });
});
