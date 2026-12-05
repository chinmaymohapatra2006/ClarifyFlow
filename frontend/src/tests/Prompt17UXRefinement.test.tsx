import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AmbiguityAnalysisPanel } from "../features/ambiguity/AmbiguityAnalysisPanel";
import { AuthProvider } from "../features/auth/AuthContext";
import { ProjectBriefPanel } from "../features/briefs/ProjectBriefPanel";
import {
  ActiveProjectProvider,
  useOptionalActiveProject,
} from "../features/project-intake/ActiveProjectContext";
import { Button } from "../shared/components/Button";
import { Dialog } from "../shared/components/Dialog";
import { ToastProvider } from "../shared/components/ToastContext";
import { AppShell } from "../shared/layout/AppShell";
import { ThemeProvider } from "../theme/ThemeContext";
import type { AmbiguityAnalysisResult, ProjectBrief } from "../types/contracts";

describe("Prompt 17 UI/UX Refinement, Accessibility, and Project Context", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    try {
      window.sessionStorage.clear();
    } catch {
      // ignore
    }
  });

  it("traps Tab and Shift+Tab focus inside Dialog while open", () => {
    function TrapHarness() {
      const [open, setOpen] = useState(false);
      return (
        <div>
          <Button onClick={() => setOpen(true)}>Launch Modal</Button>
          <Dialog
            open={open}
            onClose={() => setOpen(false)}
            title="Accessible Modal"
            footer={
              <>
                <Button onClick={() => setOpen(false)}>First Action</Button>
                <Button onClick={() => setOpen(false)}>Last Action</Button>
              </>
            }
          >
            <p>Modal content</p>
          </Dialog>
        </div>
      );
    }

    render(<TrapHarness />);
    fireEvent.click(screen.getByRole("button", { name: "Launch Modal" }));

    const closeBtn = screen.getByRole("button", { name: "Close dialog" });
    const lastBtn = screen.getByRole("button", { name: "Last Action" });

    // Shift+Tab from first focusable wraps to last focusable
    closeBtn.focus();
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(lastBtn);

    // Tab from last focusable wraps back to first focusable
    fireEvent.keyDown(document, { key: "Tab", shiftKey: false });
    expect(document.activeElement).toBe(closeBtn);
  });

  it("preserves active project context across sidebar workflow links and supports collapsed tooltips", () => {
    function ActiveProjectSetter() {
      const ctx = useOptionalActiveProject();
      return (
        <button
          type="button"
          onClick={() =>
            ctx?.setActiveProject({
              projectId: "proj_ctx_1",
              title: "Clothing E-commerce Website",
              category: "website_development",
              workflowStatus: "analysis_completed",
              sourceCount: 3,
            })
          }
        >
          Set Active Project
        </button>
      );
    }

    render(
      <ThemeProvider>
        <ActiveProjectProvider>
          <MemoryRouter initialEntries={["/projects/new?projectId=proj_ctx_1&tab=capture"]}>
            <AppShell pageTitle="Clothing E-commerce Website">
              <ActiveProjectSetter />
            </AppShell>
          </MemoryRouter>
        </ActiveProjectProvider>
      </ThemeProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: "Set Active Project" }));

    // Sidebar workflow links preserve projectId and target stage tab
    const reqLink = screen.getByRole("link", { name: "Requirements" });
    const ambLink = screen.getByRole("link", { name: "Ambiguity Analysis" });
    const clrLink = screen.getByRole("link", { name: "Clarifications" });
    const brfLink = screen.getByRole("link", { name: "Project Brief" });

    expect(reqLink).toHaveAttribute("href", "/projects/new?projectId=proj_ctx_1&tab=extract");
    expect(ambLink).toHaveAttribute("href", "/projects/new?projectId=proj_ctx_1&tab=ambiguity");
    expect(clrLink).toHaveAttribute(
      "href",
      "/projects/new?projectId=proj_ctx_1&tab=clarifications"
    );
    expect(brfLink).toHaveAttribute("href", "/projects/new?projectId=proj_ctx_1&tab=brief");

    // Collapsed sidebar exposes accessible title tooltips
    fireEvent.click(screen.getByRole("button", { name: /Collapse sidebar/i }));
    expect(screen.getByRole("link", { name: "Requirements" })).toHaveAttribute(
      "title",
      "Requirements"
    );
  });

  it("renders real project status on Overview dashboard and filters Saved Projects cleanly", async () => {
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
        if (url.endsWith("/api/health")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ status: "ok", service: "clarifyflow-backend", version: "0.1.0" }),
          };
        }
        if (url.endsWith("/api/projects")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              items: [
                {
                  project_id: "proj_ecom",
                  title: "Clothing E-commerce Website",
                  description: "Online clothing storefront",
                  category: "website_development",
                  workflow_status: "analysis_completed",
                  source_count: 3,
                  created_at: "2026-12-06T00:00:00Z",
                  updated_at: "2026-12-06T01:00:00Z",
                },
                {
                  project_id: "proj_mob",
                  title: "Fitness Tracker App",
                  description: "iOS and Android workout log",
                  category: "mobile_app_development",
                  workflow_status: "input_added",
                  source_count: 1,
                  created_at: "2026-12-06T00:00:00Z",
                  updated_at: "2026-12-06T00:30:00Z",
                },
              ],
              total: 2,
              storage_mode: "in_memory_development",
            }),
          };
        }
        if (url.endsWith("/api/projects/proj_ecom/workflow")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              project_id: "proj_ecom",
              project_title: "Clothing E-commerce Website",
              workflow_version: 1,
              project_workflow_status: "analysis_completed",
              current_stage: "clarification_generation",
              source_count: 3,
              source_fingerprint: "fp_1",
              has_active_operation: false,
              active_stage: null,
              zero_issues_outcome: false,
              brief_approval_state: "not_approved",
              stages: [
                {
                  stage: "analysis",
                  label: "Ambiguity Analysis",
                  status: "completed",
                  ready: true,
                  is_running: false,
                  is_stale: false,
                  blocked_reasons: [],
                  prerequisite_stages: [],
                  prerequisite_run_ids: {},
                  item_count: 2,
                  notes: [],
                  next_actions: [],
                },
                {
                  stage: "clarification_generation",
                  label: "Clarification Questions",
                  status: "ready",
                  ready: true,
                  is_running: false,
                  is_stale: false,
                  blocked_reasons: [],
                  prerequisite_stages: [],
                  prerequisite_run_ids: {},
                  item_count: 0,
                  notes: [],
                  next_actions: [],
                },
                {
                  stage: "brief_generation",
                  label: "Project Brief Draft",
                  status: "ready",
                  ready: true,
                  is_running: false,
                  is_stale: false,
                  blocked_reasons: [],
                  prerequisite_stages: [],
                  prerequisite_run_ids: {},
                  item_count: 0,
                  notes: [],
                  next_actions: [],
                },
              ],
              recent_runs: [],
              next_actions: [
                {
                  action_id: "gen_clarifications",
                  label: "Generate Clarification Questions",
                  description: "Turn unresolved issues into prioritized client questions.",
                  target_stage: "clarification_generation",
                  tab_id: "clarifications",
                  endpoint: "/api/projects/proj_ecom/clarifications/generate",
                  method: "POST",
                  requires_ai: true,
                  is_recommended: true,
                },
              ],
              dependency_graph: {},
              invalidation_rules: {},
              evaluated_at: "2026-12-06T01:00:00Z",
            }),
          };
        }
        return { ok: false, status: 404, json: async () => ({}) };
      })
    );

    const { unmount } = render(
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider>
            <ActiveProjectProvider>
              <MemoryRouter initialEntries={["/"]}>
                <AppRoutes />
              </MemoryRouter>
            </ActiveProjectProvider>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    );

    expect(await screen.findByText("Clothing E-commerce Website")).toBeInTheDocument();
    expect(screen.getByText(/Approval: Not approved/i)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Generate Clarification Questions/i })
    ).toBeInTheDocument();
    unmount();

    render(
      <ThemeProvider>
        <ToastProvider>
          <AuthProvider>
            <ActiveProjectProvider>
              <MemoryRouter initialEntries={["/projects"]}>
                <AppRoutes />
              </MemoryRouter>
            </ActiveProjectProvider>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    );

    expect(await screen.findByText("Clothing E-commerce Website")).toBeInTheDocument();
    expect(screen.getByText("Fitness Tracker App")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Filter saved projects by title or description/i), {
      target: { value: "Fitness" },
    });
    expect(screen.queryByText("Clothing E-commerce Website")).not.toBeInTheDocument();
    expect(screen.getByText("Fitness Tracker App")).toBeInTheDocument();
  });

  it("validates non-empty brief overview before saving and supports interactive Engine 2 summary filters", async () => {
    const analysis: AmbiguityAnalysisResult = {
      analysis_id: "amb_p17",
      project_id: "proj_1",
      project_category: "website_development",
      extraction_run_id: "ext_1",
      analysis_status: "completed",
      source_fingerprint: "fp_1",
      source_revisions: {},
      is_stale: false,
      provider: "mock",
      model: "mock-v1",
      prompt_version: "v1",
      fallback_used: false,
      retry_count: 0,
      summary: {
        total_requirements: 1,
        confirmed_count: 1,
        unclear_count: 0,
        missing_count: 0,
        conflict_count: 0,
        blocking_count: 0,
        important_count: 1,
        preference_count: 0,
      },
      assessments: [
        {
          requirement_id: "REQ-1",
          project_id: "proj_1",
          title: "Browse catalog",
          description: "Customers browse clothing items.",
          extraction_category: "functional",
          scope_type: "positive_requirement",
          stated_actor: "client",
          classification: "confirmed",
          reason: "Explicitly stated.",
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
          source_ids: ["SRC-1"],
          has_valid_evidence: true,
          requires_human_review: false,
          evidence: [],
        },
      ],
      missing_decisions: [],
      conflicts: [],
      warnings: [],
      rejected_issues: [],
      storage_notice: "Memory",
      created_at: "2026-12-06T00:00:00Z",
    };

    const { unmount } = render(
      <AmbiguityAnalysisPanel
        isBackendSynced
        sources={[]}
        extractionResult={{
          run_id: "ext_1",
          project_id: "proj_1",
          extraction_status: "completed",
          source_fingerprint: "fp_1",
          is_stale: false,
          provider: "mock",
          model: "mock-v1",
          prompt_version: "v1",
          fallback_used: false,
          retry_count: 0,
          candidates: [
            {
              candidate_id: "REQ-1",
              project_id: "proj_1",
              title: "Browse catalog",
              description: "Customers browse clothing items.",
              extraction_category: "functional",
              scope_type: "positive_requirement",
              stated_actor: "client",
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
          storage_notice: "Memory",
          created_at: "2026-12-06T00:00:00Z",
        }}
        isExtractionStale={false}
        analysisResult={analysis}
        isProcessing={false}
        error={null}
        isStale={false}
        onRunAnalysis={vi.fn()}
        onNavigateToSources={vi.fn()}
        onNavigateToExtraction={vi.fn()}
      />
    );

    // Truthful empty missing-decisions message never claims entire project is approved
    expect(
      screen.getByText(/This does not mean the entire project is client-approved/i)
    ).toBeInTheDocument();

    // Clicking summary card toggles filter
    fireEvent.click(screen.getByRole("button", { name: /Missing Decisions/i }));
    expect(screen.queryByText("Browse catalog")).not.toBeInTheDocument();
    unmount();

    const brief: ProjectBrief = {
      brief_id: "brf_p17",
      project_id: "proj_1",
      version: 1,
      revision: 1,
      title: "Clothing Store",
      overview: "Initial overview.",
      confirmed_requirements: [],
      confirmed_deliverables: [],
      constraints: [],
      responsibilities: [],
      timeline: "To be confirmed.",
      explicit_exclusions: [],
      pending_decisions: [],
      clarification_questions: [],
      source_references: [],
      is_stale: false,
      review_status: "pending_review",
      approval_state: "not_approved",
      status: "draft_pending_review",
      storage_notice: "Memory",
    };

    const onSaveEdits = vi.fn();
    render(
      <ThemeProvider>
        <ToastProvider>
          <ProjectBriefPanel
            projectTitle="Clothing Store"
            isBackendSynced
            analysisResult={analysis}
            isAnalysisStale={false}
            briefList={null}
            activeBrief={brief}
            isLoading={false}
            isGenerating={false}
            isSaving={false}
            error={null}
            onGenerate={vi.fn()}
            onSaveEdits={onSaveEdits}
            onNavigateToSources={vi.fn()}
            onNavigateToClarifications={vi.fn()}
          />
        </ToastProvider>
      </ThemeProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: /Edit Brief/i }));
    fireEvent.change(screen.getByRole("textbox", { name: /Project Overview/i }), {
      target: { value: "   " },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Changes/i }));

    await waitFor(() => {
      expect(screen.getByText(/Project Overview cannot be empty/i)).toBeInTheDocument();
    });
    expect(onSaveEdits).not.toHaveBeenCalled();
  });
});
