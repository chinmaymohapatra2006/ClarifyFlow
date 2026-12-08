import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { configureApiAuth } from "../api/client";
import { listProjects } from "../api/projects";
import { AppRoutes } from "../App";
import { AuthProvider } from "../features/auth/AuthContext";
import * as supabaseLib from "../lib/supabase";
import { ToastProvider } from "../shared/components/ToastContext";
import { ThemeProvider } from "../theme/ThemeContext";

function renderApp(route: string) {
  return render(
    <ThemeProvider>
      <ToastProvider>
        <AuthProvider>
          <MemoryRouter initialEntries={[route]}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </ToastProvider>
    </ThemeProvider>
  );
}

describe("Saved Projects & Authentication Integration", () => {
  it("attaches Bearer access token to API requests and triggers unauthorized callback on 401", async () => {
    const onUnauthorized = vi.fn();
    configureApiAuth({
      getAccessToken: () => "jwt-access-token-user-a",
      onUnauthorized,
    });

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({ items: [], total: 0, storage_mode: "supabase_postgresql" }),
      })
      .mockResolvedValueOnce({
        ok: false,
        status: 401,
        json: async () => ({
          error: { code: "UNAUTHORIZED", message: "Expired token", details: {} },
        }),
      });

    vi.stubGlobal("fetch", fetchMock);

    await listProjects();
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/projects"),
      expect.objectContaining({
        headers: expect.objectContaining({
          Authorization: "Bearer jwt-access-token-user-a",
        }),
      })
    );

    await expect(listProjects()).rejects.toThrow("Expired token");
    expect(onUnauthorized).toHaveBeenCalledTimes(1);

    configureApiAuth({ getAccessToken: () => null });
  });

  it("gates /projects behind authentication when backend reports supabase storage mode", async () => {
    const supabaseSpy = vi.spyOn(supabaseLib, "getSupabaseClient").mockReturnValue(null);
    try {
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

      renderApp("/projects");

      await screen.findByText(/Sign in to access your private saved projects\./i);
      expect(screen.getByText(/Authentication Configuration Required/i)).toBeInTheDocument();
    } finally {
      supabaseSpy.mockRestore();
      vi.unstubAllGlobals();
    }
  });

  it("renders empty state and saved project actions in memory mode", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";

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
      if (url.endsWith("/api/projects") && method === "GET") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            items: [
              {
                project_id: "proj_saved_1",
                title: "Clothing Store",
                description: "Online clothing shop",
                category: "website_development",
                workflow_status: "ready_for_analysis",
                source_count: 2,
                created_at: "2026-12-05T12:00:00Z",
                updated_at: "2026-12-05T12:05:00Z",
              },
            ],
            total: 1,
            storage_mode: "in_memory_development",
          }),
        };
      }
      if (url.endsWith("/api/projects/proj_saved_1") && method === "DELETE") {
        return { ok: true, status: 204 };
      }
      return { ok: false, status: 404, json: async () => ({}) };
    });

    vi.stubGlobal("fetch", fetchMock);
    renderApp("/projects");

    await screen.findByText("Clothing Store");
    expect(screen.getByText("Development Memory Storage")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Delete Clothing Store" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm Delete" }));

    await waitFor(() => {
      expect(
        screen.getByText("No projects yet. Create your first ClarifyFlow project.")
      ).toBeInTheDocument();
    });
  });
});
