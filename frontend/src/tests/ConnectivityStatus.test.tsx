import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConnectivityPanel } from "../features/connectivity/ConnectivityStatus";

describe("ConnectivityPanel", () => {
  it("renders connected status with service version", () => {
    render(
      <ConnectivityPanel
        state={{
          status: "connected",
          data: { status: "ok", service: "clarifyflow-backend", version: "0.1.0" },
        }}
        onRetry={vi.fn()}
      />
    );

    expect(screen.getByText(/Backend connected \(v0\.1\.0\)/i)).toBeInTheDocument();
    expect(screen.getByText("clarifyflow-backend")).toBeInTheDocument();
  });

  it("renders controlled error message when backend is unreachable", () => {
    render(
      <ConnectivityPanel
        state={{
          status: "error",
          message: "Unable to reach the backend service.",
        }}
        onRetry={vi.fn()}
      />
    );

    expect(screen.getByText(/Backend unreachable/i)).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Unable to reach the backend service.");
  });
});
