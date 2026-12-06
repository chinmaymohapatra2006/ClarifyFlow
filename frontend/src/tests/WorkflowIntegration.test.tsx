import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProjectIntakeWorkspace } from "../features/project-intake/ProjectIntakeWorkspace";
import { WorkflowProgressBar } from "../features/workflow/WorkflowProgressBar";
import { ToastProvider } from "../shared/components/ToastContext";
import { ThemeProvider } from "../theme/ThemeContext";
import type { WorkflowStatusResponse } from "../types/contracts";

function makeSampleWorkflow(
  overrides: Partial<WorkflowStatusResponse> = {}
): WorkflowStatusResponse {
  return {
    project_id: "proj_wf_1",
    project_title: "Clothing E-commerce Website",
    workflow_version: 1,
    project_workflow_status: "analysis_completed",
    current_stage: "brief_generation",
    source_count: 3,
    source_fingerprint: "fp_abc",
    has_active_operation: false,
    active_stage: null,
    zero_issues_outcome: false,
    brief_approval_state: "not_approved",
    stages: [
      {
        stage: "intake",
        label: "Project Intake",
        status: "completed",
        ready: true,
        is_running: false,
        is_stale: false,
        blocked_reasons: [],
        prerequisite_stages: [],
        prerequisite_run_ids: {},
        item_count: 3,
        notes: [],
        next_actions: [],
      },
      {
        stage: "extraction",
        label: "Requirement Extraction",
        status: "completed",
        ready: true,
        is_running: false,
        is_stale: false,
        current_run_id: "EXT-001",
        blocked_reasons: [],
        prerequisite_stages: ["intake"],
        prerequisite_run_ids: {},
        item_count: 6,
        notes: [],
        next_actions: [],
      },
      {
        stage: "analysis",
        label: "Ambiguity Analysis",
        status: "failed",
        ready: true,
        is_running: false,
        is_stale: false,
        blocked_reasons: [],
        prerequisite_stages: ["extraction"],
        prerequisite_run_ids: { extraction: "EXT-001" },
        last_error_code: "PROVIDER_UNAVAILABLE",
        last_error_message: "AI provider timed out. Retry cleanly.",
        item_count: 0,
        notes: [],
        next_actions: [
          {
            action_id: "retry_analysis",
            label: "Retry Ambiguity Analysis",
            description: "Retry Engine 2 safely using current EXT-001 run.",
            target_stage: "analysis",
            tab_id: "ambiguity",
            endpoint: "/api/projects/proj_wf_1/analyze-ambiguity",
            method: "POST",
            requires_ai: true,
            is_recommended: true,
          },
        ],
      },
      {
        stage: "clarification_generation",
        label: "Clarification Questions",
        status: "blocked",
        ready: false,
        is_running: false,
        is_stale: false,
        blocked_reasons: ["Complete Ambiguity Analysis (Engine 2) first."],
        prerequisite_stages: ["analysis"],
        prerequisite_run_ids: {},
        item_count: 0,
        notes: [],
        next_actions: [],
      },
      {
        stage: "clarification_responses",
        label: "Responses & Review",
        status: "blocked",
        ready: false,
        is_running: false,
        is_stale: false,
        blocked_reasons: ["Generate clarification questions first."],
        prerequisite_stages: ["clarification_generation"],
        prerequisite_run_ids: {},
        item_count: 0,
        notes: [],
        next_actions: [],
      },
      {
        stage: "brief_generation",
        label: "Project Brief Draft",
        status: "blocked",
        ready: false,
        is_running: false,
        is_stale: false,
        blocked_reasons: ["Valid current Extraction and Ambiguity Analysis required."],
        prerequisite_stages: ["extraction", "analysis"],
        prerequisite_run_ids: {},
        item_count: 0,
        notes: [],
        next_actions: [],
      },
      {
        stage: "brief_review",
        label: "Brief Review & Edits",
        status: "not_started",
        ready: false,
        is_running: false,
        is_stale: false,
        blocked_reasons: [],
        prerequisite_stages: ["brief_generation"],
        prerequisite_run_ids: {},
        item_count: 0,
        notes: [],
        next_actions: [],
      },
    ],
    recent_runs: [],
    next_actions: [
      {
        action_id: "retry_analysis",
        label: "Retry Ambiguity Analysis",
        description: "Retry Engine 2 safely using current EXT-001 run.",
        target_stage: "analysis",
        tab_id: "ambiguity",
        endpoint: "/api/projects/proj_wf_1/analyze-ambiguity",
        method: "POST",
        requires_ai: true,
        is_recommended: true,
      },
    ],
    dependency_graph: {},
    invalidation_rules: {},
    evaluated_at: "2026-12-06T00:00:00Z",
    ...overrides,
  };
}

describe("Prompt 16 WorkflowProgressBar & Cross-Engine Integration", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders accessible stage states, approval separation, blocked explanations, and failed retry recovery", () => {
    const onSelectTab = vi.fn();
    const onExecuteAction = vi.fn();
    const wf = makeSampleWorkflow({ current_stage: "analysis" });

    render(
      <WorkflowProgressBar
        workflow={wf}
        isLoading={false}
        isRunningStep={false}
        error={null}
        activeTab="extract"
        onSelectTab={onSelectTab}
        onExecuteAction={onExecuteAction}
        onRetryWorkflowStatus={vi.fn()}
      />
    );

    expect(
      screen.getByRole("navigation", { name: "Project Workflow Progress" })
    ).toBeInTheDocument();
    expect(screen.getByText(/Approval: not approved/i)).toBeInTheDocument();
    expect(screen.queryByText(/% complete/i)).not.toBeInTheDocument();

    // Blocked reason displayed accessibly
    expect(screen.getByText("Complete Ambiguity Analysis (Engine 2) first.")).toBeInTheDocument();

    // Failed stage banner with retry action
    expect(screen.getByText(/AI provider timed out/i)).toBeInTheDocument();
    const retryButtons = screen.getAllByRole("button", { name: /Retry Ambiguity Analysis/i });
    fireEvent.click(retryButtons[0]);
    expect(onExecuteAction).toHaveBeenCalledTimes(1);

    // Stage click navigates cleanly without running inference
    const clarificationStep = screen.getByRole("button", {
      name: /4\. Clarification Questions — Blocked/i,
    });
    fireEvent.click(clarificationStep);
    expect(onSelectTab).toHaveBeenCalledWith("clarifications");
  });

  it("restores saved project state cleanly without triggering automatic AI calls on load or navigation", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";

      // Guard: ZERO automatic POST AI calls on load or navigation
      if (
        method === "POST" &&
        (url.includes("/extract") ||
          url.includes("/analyze-ambiguity") ||
          url.includes("/clarifications/generate") ||
          url.includes("/briefs/generate"))
      ) {
        throw new Error(`Unexpected automatic AI call on navigation/load: ${url}`);
      }

      if (url.endsWith("/api/projects")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ items: [], total: 0, storage_mode: "memory" }),
        };
      }
      if (url.endsWith("/api/projects/proj_wf_1")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            project_id: "proj_wf_1",
            title: "Clothing E-commerce Website",
            description: "Online store",
            category: "website_development",
            workflow_status: "draft_brief_available",
            revision: 1,
            analysis_stale: false,
            sources: [
              {
                source_id: "SRC-1",
                project_id: "proj_wf_1",
                source_type: "written_message",
                title: "Client Request",
                content: "Customers browse clothing and pay online.",
                entered_by: "client",
                client_confirmation: "client_stated",
                evidence_origin: "client_direct",
                revision: 1,
                created_at: "2026-12-06T00:00:00Z",
              },
            ],
            created_at: "2026-12-06T00:00:00Z",
            updated_at: "2026-12-06T00:00:00Z",
          }),
        };
      }
      if (url.endsWith("/api/projects/proj_wf_1/workflow")) {
        return {
          ok: true,
          status: 200,
          json: async () =>
            makeSampleWorkflow({
              zero_issues_outcome: true,
              next_actions: [
                {
                  action_id: "generate_brief",
                  label: "Generate Project Brief",
                  description: "Initial draft ready even with open clarifications.",
                  target_stage: "brief_generation",
                  tab_id: "brief",
                  endpoint: "/api/projects/proj_wf_1/briefs/generate",
                  method: "POST",
                  requires_ai: false,
                  is_recommended: true,
                },
              ],
            }),
        };
      }
      return {
        ok: false,
        status: 404,
        json: async () => ({ error: { code: "NOT_FOUND", message: "Not generated yet" } }),
      };
    });

    vi.stubGlobal("fetch", fetchMock);

    render(
      <ThemeProvider>
        <ToastProvider>
          <MemoryRouter>
            <ProjectIntakeWorkspace initialProjectId="proj_wf_1" />
          </MemoryRouter>
        </ToastProvider>
      </ThemeProvider>
    );

    expect(await screen.findByText(/Discovery & Clarification Workflow/i)).toBeInTheDocument();
    expect(screen.getByText("Zero Unresolved Issues")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Generate Project Brief/i })).toBeInTheDocument();

    // Switch through tabs; still zero automatic AI inference POSTs
    fireEvent.click(screen.getByRole("button", { name: /3\. Ambiguity Analysis — Failed/i }));
    await waitFor(() => {
      const postCalls = fetchMock.mock.calls.filter(
        ([, opts]) => (opts?.method ?? "GET") === "POST"
      );
      expect(postCalls).toHaveLength(0);
    });
  });
});
