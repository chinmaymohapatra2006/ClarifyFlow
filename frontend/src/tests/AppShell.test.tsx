import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { AppShell } from "../shared/layout/AppShell";
import { ThemeProvider } from "../theme/ThemeContext";

function renderShell() {
  return render(
    <ThemeProvider>
      <MemoryRouter>
        <AppShell pageTitle="Overview">
          <div>Shell content</div>
        </AppShell>
      </MemoryRouter>
    </ThemeProvider>
  );
}

describe("AppShell", () => {
  it("renders ClarifyFlow branding, navigation, and children", () => {
    renderShell();

    expect(screen.getByText("ClarifyFlow")).toBeInTheDocument();
    expect(screen.getByText("Shell content")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Overview/i })).toBeInTheDocument();
  });

  it("toggles desktop sidebar collapse state and theme preference", () => {
    renderShell();

    const collapseBtn = screen.getByRole("button", { name: /Collapse sidebar/i });
    expect(collapseBtn).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(collapseBtn);
    expect(screen.getByRole("button", { name: /Expand sidebar/i })).toHaveAttribute(
      "aria-expanded",
      "false"
    );

    const themeBtn = screen.getByRole("button", { name: /Switch to dark theme/i });
    fireEvent.click(themeBtn);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(screen.getByRole("button", { name: /Switch to light theme/i })).toBeInTheDocument();
  });

  it("opens and closes the mobile navigation drawer", () => {
    renderShell();

    const openBtn = screen.getByRole("button", { name: /Open navigation menu/i });
    fireEvent.click(openBtn);
    expect(screen.getByRole("complementary", { name: /Mobile navigation/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Close navigation menu/i }));
    expect(
      screen.queryByRole("complementary", { name: /Mobile navigation/i })
    ).not.toBeInTheDocument();
  });
});
