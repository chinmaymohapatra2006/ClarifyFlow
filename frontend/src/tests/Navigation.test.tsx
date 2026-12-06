import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../features/auth/AuthContext";
import { ActiveProjectProvider } from "../features/project-intake/ActiveProjectContext";
import { ToastProvider } from "../shared/components/ToastContext";
import { ThemeProvider } from "../theme/ThemeContext";

function renderAtRoute(route: string) {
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
          json: async () => ({ items: [], total: 0, storage_mode: "in_memory_development" }),
        };
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({ status: "ok", service: "clarifyflow-backend", version: "0.1.0" }),
      };
    })
  );

  return render(
    <ThemeProvider>
      <ToastProvider>
        <AuthProvider>
          <ActiveProjectProvider>
            <MemoryRouter initialEntries={[route]}>
              <AppRoutes />
            </MemoryRouter>
          </ActiveProjectProvider>
        </AuthProvider>
      </ToastProvider>
    </ThemeProvider>
  );
}

describe("Navigation and Routes", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });
  it("renders Overview page at / with planned workflow stages and truthful stage notice", async () => {
    renderAtRoute("/");

    expect(
      screen.getByText("Turn unclear client requests into clear project requirements.")
    ).toBeInTheDocument();
    expect(screen.getByText("Capture the request")).toBeInTheDocument();
    const badges = await screen.findAllByText(/Backend connected \(v0\.1\.0\)/i);
    expect(badges.length).toBeGreaterThanOrEqual(1);
  });

  it("renders Development Component Showcase at /dev/components", async () => {
    renderAtRoute("/dev/components");

    expect(await screen.findByText("Development Component Showcase")).toBeInTheDocument();
    expect(screen.getByText("Development Testing Only")).toBeInTheDocument();
  });

  it("renders New Project Intake page at /projects/new", async () => {
    renderAtRoute("/projects/new");

    expect(screen.getByText("New Project Intake")).toBeInTheDocument();
    expect(await screen.findByLabelText(/Project Title/i)).toBeInTheDocument();
    expect(await screen.findByText(/Backend connected \(v0\.1\.0\)/i)).toBeInTheDocument();
  });

  it("renders NotFoundPage for unknown routes", async () => {
    renderAtRoute("/nonexistent-route");

    expect(await screen.findByText("Page not found")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Return to Overview/i })).toBeInTheDocument();
  });

  it("displays an explicit ErrorState on OverviewPage when project listing fails", async () => {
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
            ok: false,
            status: 500,
            json: async () => ({ error: { code: "DB_ERROR", message: "Database unreachable" } }),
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
            <ActiveProjectProvider>
              <MemoryRouter initialEntries={["/"]}>
                <AppRoutes />
              </MemoryRouter>
            </ActiveProjectProvider>
          </AuthProvider>
        </ToastProvider>
      </ThemeProvider>
    );

    expect(await screen.findByText("Unable to load dashboard projects")).toBeInTheDocument();
    expect(screen.getByText(/Database unreachable/i)).toBeInTheDocument();
  });

  it("displays Sign In CTA on OverviewPage when Supabase auth is required without a session", async () => {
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

    expect(
      await screen.findByText(/Sign in required for persistent workspace projects/i)
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Sign In/i })).toBeInTheDocument();
  });
});
