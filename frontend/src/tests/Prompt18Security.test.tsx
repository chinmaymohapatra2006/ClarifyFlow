import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { configureApiAuth } from "../api/client";
import { listProjects } from "../api/projects";
import { AuthProvider, useAuth } from "../features/auth/AuthContext";
import {
  renderBriefAsMarkdown,
  renderBriefAsPlainText,
} from "../features/briefs/briefRenderers";
import {
  ActiveProjectProvider,
  useOptionalActiveProject,
} from "../features/project-intake/ActiveProjectContext";
import type { ProjectBrief } from "../types/contracts";

function SessionBridgeHarness() {
  const auth = useAuth();
  const projectCtx = useOptionalActiveProject();

  return (
    <div>
      <span data-testid="auth-mode">{auth.storageMode}</span>
      <span data-testid="auth-loading">{String(auth.isLoading)}</span>
      <span data-testid="auth-required">{String(auth.authRequired)}</span>
      <span data-testid="active-project">{projectCtx?.activeProject?.title ?? "NONE"}</span>
      <button
        type="button"
        onClick={() =>
          projectCtx?.setActiveProject({
            projectId: "proj_secret_1",
            title: "Confidential Client Project",
            category: "website_development",
            workflowStatus: "analysis_completed",
            sourceCount: 2,
          })
        }
      >
        Set Active
      </button>
      <button type="button" onClick={() => void auth.signOut()}>
        Trigger SignOut
      </button>
    </div>
  );
}

describe("Prompt 18 Frontend Security & Session Safety", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("clears cached active project from sessionStorage on signOut", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/config/storage-mode")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ storage_backend: "supabase", auth_required: true }),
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
      <AuthProvider>
        <ActiveProjectProvider>
          <MemoryRouter>
            <SessionBridgeHarness />
          </MemoryRouter>
        </ActiveProjectProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId("auth-loading")).toHaveTextContent("false");
      expect(screen.getByTestId("auth-required")).toHaveTextContent("true");
    });

    fireEvent.click(screen.getByRole("button", { name: "Set Active" }));
    expect(screen.getByTestId("active-project")).toHaveTextContent("Confidential Client Project");
    expect(window.sessionStorage.getItem("clarifyflow_active_project_v1")).toContain(
      "Confidential Client Project"
    );

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Trigger SignOut" }));
    });

    await waitFor(() => {
      expect(screen.getByTestId("active-project")).toHaveTextContent("NONE");
    });
    expect(window.sessionStorage.getItem("clarifyflow_active_project_v1")).toBeNull();
  });

  it("clears cached active project from sessionStorage when API returns 401 unauthorized", async () => {
    window.sessionStorage.setItem(
      "clarifyflow_active_project_v1",
      JSON.stringify({
        projectId: "proj_stale_session",
        title: "Old User Project",
        category: "website_development",
        workflowStatus: "brief_generated",
        sourceCount: 1,
      })
    );

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/config/storage-mode")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({ storage_backend: "supabase", auth_required: true }),
        };
      }
      if (url.endsWith("/api/projects")) {
        return {
          ok: false,
          status: 401,
          json: async () => ({
            error: { code: "UNAUTHORIZED", message: "JWT expired", details: {} },
          }),
        };
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({}),
      };
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <AuthProvider>
        <ActiveProjectProvider>
          <MemoryRouter>
            <SessionBridgeHarness />
          </MemoryRouter>
        </ActiveProjectProvider>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId("auth-loading")).toHaveTextContent("false");
      expect(screen.getByTestId("auth-required")).toHaveTextContent("true");
    });

    await act(async () => {
      await expect(listProjects()).rejects.toThrow("JWT expired");
    });

    await waitFor(() => {
      expect(window.sessionStorage.getItem("clarifyflow_active_project_v1")).toBeNull();
      expect(screen.getByTestId("active-project")).toHaveTextContent("NONE");
    });

    configureApiAuth({ getAccessToken: () => null });
  });

  it("escapes HTML/script tags in brief markdown export and preserves unapproved state", () => {
    const brief = {
      brief_id: "brf_xss_1",
      project_id: "proj_xss",
      version: 1,
      revision: 1,
      title: '<script>alert("xss")</script> Store',
      project_category: "website_development",
      overview: 'Build shop <img src=x onerror="alert(1)"> cleanly.',
      project_objectives: ["Launch online catalog"],
      target_users: "Shoppers",
      confirmed_requirements: [],
      confirmed_deliverables: [],
      pending_verification_deliverables: [],
      functional_requirements: [],
      non_functional_requirements: [],
      constraints: [],
      technical_constraints: [],
      responsibilities: [],
      client_responsibilities: [],
      developer_responsibilities: [],
      unassigned_responsibilities: [],
      timeline: "To be confirmed.",
      explicit_exclusions: [],
      tentative_future_scope: [],
      pending_decisions: [],
      unresolved_decisions: [],
      clarification_questions: [],
      conflicts: [],
      assumptions_and_proposals: [],
      source_references: [],
      evidence_links: [],
      section_blocks: [],
      section_notes: {},
      template_id: "standard",
      template_version: "brief-template-v1",
      source_fingerprint: "fp_1",
      extraction_run_id: "ext_1",
      analysis_run_id: "amb_1",
      clarification_run_id: "clr_1",
      is_stale: false,
      stale_reason: null,
      reused_in_flight: false,
      status: "draft_pending_review",
      review_status: "pending_review",
      approval_state: "not_approved",
      ai_wording_used: false,
      wording_provider: null,
      wording_model: null,
      wording_prompt_version: null,
      warnings: [],
      rejected_wording_attempts: [],
      revision_history: [],
      manual_edit_fields: [],
      regeneration_notices: [],
      parent_brief_id: null,
      quality_report: null,
      traceability_report: null,
      storage_mode: "memory",
      storage_notice: "Development memory storage",
      generated_at: "2026-12-05T12:00:00Z",
      updated_at: "2026-12-05T12:00:00Z",
    } as ProjectBrief;

    const md = renderBriefAsMarkdown(brief);
    expect(md).not.toContain("<script>");
    expect(md).toContain("&lt;script&gt;alert(\"xss\")&lt;/script&gt;");
    expect(md).toContain("&lt;img src=x onerror=\"alert(1)\"&gt;");
    expect(md).toContain("`not_approved`");

    const plain = renderBriefAsPlainText(brief);
    expect(plain).toContain("Approval State: not_approved");
  });
});
