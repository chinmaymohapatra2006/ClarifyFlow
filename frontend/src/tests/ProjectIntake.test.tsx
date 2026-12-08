import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../features/auth/AuthContext";
import { NewProjectPage } from "../pages/NewProjectPage";
import { ProjectIntakeWorkspace } from "../features/project-intake/ProjectIntakeWorkspace";
import { ToastProvider } from "../shared/components/ToastContext";
import { ThemeProvider } from "../theme/ThemeContext";

function renderIntake() {
  return render(
    <ThemeProvider>
      <ToastProvider>
        <MemoryRouter>
          <ProjectIntakeWorkspace />
        </MemoryRouter>
      </ToastProvider>
    </ThemeProvider>
  );
}

describe("ProjectIntakeWorkspace with backend API integration", () => {
  it("validates required project title before proceeding to review", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ items: [], total: 0, storage_mode: "in_memory_development" }),
      })
    );

    renderIntake();
    await screen.findByText(/No projects stored in this backend session yet/i);

    fireEvent.click(screen.getByRole("button", { name: "Review Information" }));
    expect(screen.getByText("Project title is required.")).toBeInTheDocument();
  });

  it("executes full backend project creation, source edit/delete, and intake completion", async () => {
    const serverProject = {
      project_id: "proj_server_001",
      title: "Clothing E-commerce Website",
      description: "",
      category: "website_development",
      created_at: "2026-12-05T12:00:00Z",
      updated_at: "2026-12-05T12:00:00Z",
      workflow_status: "input_added",
      sources: [
        {
          source_id: "src_server_001",
          project_id: "proj_server_001",
          source_type: "written_message",
          title: null,
          content: "I need an online clothing website.",
          entered_by: "freelancer",
          client_confirmation: "unverified",
          evidence_origin: "client_direct",
          source_date: null,
          created_at: "2026-12-05T12:00:00Z",
          updated_at: "2026-12-05T12:00:00Z",
          revision: 1,
          filename: null,
          page_number: null,
          section: null,
        },
        {
          source_id: "src_server_002",
          project_id: "proj_server_001",
          source_type: "phone_call_notes",
          title: "Intro Call",
          content: "Client will provide product photos.",
          entered_by: "freelancer",
          client_confirmation: "unverified",
          evidence_origin: "freelancer_meeting_notes",
          source_date: null,
          created_at: "2026-12-05T12:00:00Z",
          updated_at: "2026-12-05T12:00:00Z",
          revision: 1,
          filename: null,
          page_number: null,
          section: null,
        },
      ],
      requirements: [],
      evidence: [],
      questions: [],
      decisions: [],
      brief: null,
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";

      if (url.endsWith("/api/projects") && method === "GET") {
        return {
          ok: true,
          status: 200,
          json: async () => ({ items: [], total: 0, storage_mode: "in_memory_development" }),
        };
      }
      if (url.endsWith("/api/projects") && method === "POST") {
        return { ok: true, status: 201, json: async () => serverProject };
      }
      if (url.endsWith("/sources/src_server_002") && method === "PATCH") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            ...serverProject.sources[1],
            content: "Updated: Payment gateway undecided.",
            revision: 2,
          }),
        };
      }
      if (url.endsWith("/sources/src_server_001") && method === "DELETE") {
        return { ok: true, status: 204 };
      }
      if (url.endsWith("/api/projects/proj_server_001") && method === "GET") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            ...serverProject,
            sources: [
              {
                ...serverProject.sources[1],
                content: "Updated: Payment gateway undecided.",
                revision: 2,
              },
            ],
          }),
        };
      }
      if (url.endsWith("/intake/complete") && method === "POST") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            project_id: "proj_server_001",
            is_valid: true,
            workflow_status: "ready_for_analysis",
            source_count: 1,
            errors: [],
            message: "Project intake validated and ready for future AI analysis.",
            project: {
              ...serverProject,
              workflow_status: "ready_for_analysis",
              sources: [
                {
                  ...serverProject.sources[1],
                  content: "Updated: Payment gateway undecided.",
                  revision: 2,
                },
              ],
            },
          }),
        };
      }

      if (url.endsWith("/extract/latest") && method === "GET") {
        return {
          ok: false,
          status: 404,
          json: async () => ({ error: { code: "EXTRACTION_NOT_FOUND", message: "Not found" } }),
        };
      }

      if (url.endsWith("/analyze-ambiguity/latest") && method === "GET") {
        return {
          ok: false,
          status: 404,
          json: async () => ({
            error: { code: "AMBIGUITY_ANALYSIS_NOT_FOUND", message: "Not found" },
          }),
        };
      }

      return { ok: false, status: 500, json: async () => ({}) };
    });

    vi.stubGlobal("fetch", fetchMock);
    renderIntake();
    await screen.findByText(/No projects stored in this backend session yet/i);

    fireEvent.change(screen.getByLabelText(/Project Title/i), {
      target: { value: "Clothing E-commerce Website" },
    });

    fireEvent.change(screen.getByLabelText(/Client Written Request/i), {
      target: { value: "I need an online clothing website." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add Written Source/i }));

    fireEvent.click(screen.getByRole("tab", { name: "Call & Meeting Notes" }));
    fireEvent.change(screen.getByLabelText(/Meeting Title/i), {
      target: { value: "Intro Call" },
    });
    fireEvent.change(screen.getByRole("textbox", { name: /Meeting Notes/i }), {
      target: { value: "Client will provide product photos." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add Meeting Notes/i }));

    // Save project to backend -> assigns proj_server_001 and server source IDs
    fireEvent.click(screen.getByRole("button", { name: /Save Project Draft to Backend/i }));
    await screen.findByText(/Active Backend Project: proj_server_001/i);

    // Edit src_server_002 via PATCH endpoint
    fireEvent.click(screen.getByRole("button", { name: "Edit src_server_002" }));
    fireEvent.change(screen.getByRole("textbox", { name: /Meeting Notes/i }), {
      target: { value: "Updated: Payment gateway undecided." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Meeting Notes/i }));

    await waitFor(() => {
      expect(
        within(screen.getByRole("article", { name: "Source src_server_002" })).getByText(
          "Updated: Payment gateway undecided."
        )
      ).toBeInTheDocument();
    });

    // Delete src_server_001 via DELETE endpoint
    fireEvent.click(screen.getByRole("button", { name: "Remove src_server_001" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm Remove" }));

    await waitFor(() => {
      expect(
        screen.queryByRole("article", { name: "Source src_server_001" })
      ).not.toBeInTheDocument();
    });

    // Complete intake on Review tab
    fireEvent.click(screen.getByRole("button", { name: "Review Information" }));
    fireEvent.click(screen.getByRole("button", { name: "Complete Intake Validation" }));

    await screen.findByText(/Intake Completed · Ready for Requirement Extraction/i);
  });

  it("preserves user input and displays a clear error if backend creation fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
        if ((init?.method ?? "GET") === "GET") {
          return {
            ok: true,
            status: 200,
            json: async () => ({ items: [], total: 0, storage_mode: "in_memory_development" }),
          };
        }
        throw new Error("Network failure");
      })
    );

    renderIntake();
    await screen.findByText(/No projects stored in this backend session yet/i);

    fireEvent.change(screen.getByLabelText(/Project Title/i), {
      target: { value: "Offline Test Project" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Project Draft to Backend/i }));

    await screen.findByText(/Backend request failed/i);
    expect(screen.getByLabelText(/Project Title/i)).toHaveValue("Offline Test Project");
  });

  it("preserves unsaved source drafts across inner and outer tab switches", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ items: [], total: 0, storage_mode: "in_memory_development" }),
      })
    );

    renderIntake();
    await screen.findByText(/No projects stored in this backend session yet/i);

    fireEvent.change(screen.getByLabelText(/Client Written Request/i), {
      target: { value: "Unsaved written draft" },
    });
    fireEvent.click(screen.getByRole("tab", { name: "Call & Meeting Notes" }));
    fireEvent.change(screen.getByRole("textbox", { name: /Meeting Notes/i }), {
      target: { value: "Unsaved call notes draft" },
    });

    fireEvent.click(screen.getByRole("tab", { name: "3. Extract Requirements" }));
    fireEvent.click(screen.getByRole("tab", { name: "1. Capture Project & Sources" }));

    expect(screen.getByRole("textbox", { name: /Meeting Notes/i })).toHaveValue(
      "Unsaved call notes draft"
    );
    fireEvent.click(screen.getByRole("tab", { name: "Written Client Request" }));
    expect(screen.getByLabelText(/Client Written Request/i)).toHaveValue("Unsaved written draft");
  });

  it("resets synced project and unsaved drafts cleanly when opening explicit ?new=1", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/health")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ status: "ok", service: "clarifyflow-backend", version: "0.1.0" }),
          };
        }
        if (url.endsWith("/api/config/storage-mode")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ storage_mode: "memory", auth_required: false }),
          };
        }
        if (url.endsWith("/api/projects")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ items: [], total: 0, storage_mode: "memory" }),
          };
        }
        if (url.endsWith("/api/projects/proj_a")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              project_id: "proj_a",
              title: "Saved Project A",
              description: "",
              category: "website_development",
              created_at: "2026-12-06T00:00:00Z",
              updated_at: "2026-12-06T00:00:00Z",
              workflow_status: "new_project",
              sources: [],
            }),
          };
        }
        return { ok: false, status: 404, json: async () => ({ error: { message: "Not found" } }) };
      })
    );

    render(
      <ThemeProvider>
        <AuthProvider>
          <ToastProvider>
            <MemoryRouter initialEntries={["/projects/new?projectId=proj_a&tab=capture"]}>
              <Link to="/projects/new?new=1">Force New Draft</Link>
              <Routes>
                <Route path="/projects/new" element={<NewProjectPage />} />
              </Routes>
            </MemoryRouter>
          </ToastProvider>
        </AuthProvider>
      </ThemeProvider>
    );

    await screen.findByText(/Active Backend Project: proj_a/i);
    fireEvent.change(screen.getByLabelText(/Client Written Request/i), {
      target: { value: "Dirty text inside proj_a" },
    });

    fireEvent.click(screen.getByRole("link", { name: "Force New Draft" }));
    await screen.findByText(/Active: Unsaved Local Draft/i);
    expect(screen.getByLabelText(/Client Written Request/i)).toHaveValue("");
  });

  it("switches workspace tabs cleanly when URL query ?tab= changes while on /projects/new", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/health")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ status: "ok", service: "clarifyflow-backend", version: "0.1.0" }),
          };
        }
        if (url.endsWith("/api/config/storage-mode")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ storage_mode: "memory", auth_required: false }),
          };
        }
        if (url.endsWith("/api/projects")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ items: [], total: 0, storage_mode: "memory" }),
          };
        }
        if (url.endsWith("/api/projects/proj_a")) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              project_id: "proj_a",
              title: "Saved Project A",
              description: "",
              category: "website_development",
              created_at: "2026-12-06T00:00:00Z",
              updated_at: "2026-12-06T00:00:00Z",
              workflow_status: "new_project",
              sources: [],
            }),
          };
        }
        return { ok: false, status: 404, json: async () => ({ error: { message: "Not found" } }) };
      })
    );

    render(
      <ThemeProvider>
        <AuthProvider>
          <ToastProvider>
            <MemoryRouter initialEntries={["/projects/new?projectId=proj_a&tab=capture"]}>
              <Link to="/projects/new?projectId=proj_a&tab=extract">Go Extract Tab</Link>
              <Routes>
                <Route path="/projects/new" element={<NewProjectPage />} />
              </Routes>
            </MemoryRouter>
          </ToastProvider>
        </AuthProvider>
      </ThemeProvider>
    );

    await screen.findByText(/Active Backend Project: proj_a/i);
    expect(screen.getByRole("tab", { name: "1. Capture Project & Sources" })).toHaveAttribute(
      "aria-selected",
      "true"
    );

    fireEvent.click(screen.getByRole("link", { name: "Go Extract Tab" }));
    await waitFor(() => {
      expect(screen.getByRole("tab", { name: "3. Extract Requirements" })).toHaveAttribute(
        "aria-selected",
        "true"
      );
    });
  });
});
