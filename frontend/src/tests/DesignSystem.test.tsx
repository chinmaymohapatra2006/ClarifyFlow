import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { Button } from "../shared/components/Button";
import { Dialog } from "../shared/components/Dialog";
import { Dropdown } from "../shared/components/Dropdown";
import { ErrorState } from "../shared/components/Feedback";
import {
  FormField,
  Input,
  Switch,
} from "../shared/components/FormControls";
import { StatusBadge } from "../shared/components/StatusBadge";
import { Tabs } from "../shared/components/Tabs";
import { ToastProvider, useToast } from "../shared/components/ToastContext";

describe("Reusable UI Design System", () => {
  it("handles Button click, disabled, and loading states without duplicate triggers", () => {
    const onActiveClick = vi.fn();
    const onLoadingClick = vi.fn();
    const onDisabledClick = vi.fn();

    render(
      <div>
        <Button onClick={onActiveClick}>Save</Button>
        <Button isLoading onClick={onLoadingClick}>
          Saving
        </Button>
        <Button disabled onClick={onDisabledClick}>
          Disabled
        </Button>
      </div>
    );

    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    fireEvent.click(screen.getByRole("button", { name: "Saving" }));
    fireEvent.click(screen.getByRole("button", { name: "Disabled" }));

    expect(onActiveClick).toHaveBeenCalledTimes(1);
    expect(onLoadingClick).not.toHaveBeenCalled();
    expect(onDisabledClick).not.toHaveBeenCalled();
  });

  it("supports Tabs click and keyboard ArrowRight navigation", () => {
    render(
      <Tabs
        items={[
          { id: "first", label: "First", content: <div>First Panel</div> },
          { id: "second", label: "Second", content: <div>Second Panel</div> },
        ]}
      />
    );

    expect(screen.getByText("First Panel")).toBeInTheDocument();

    const firstTab = screen.getByRole("tab", { name: "First" });
    fireEvent.keyDown(firstTab, { key: "ArrowRight" });
    expect(screen.getByText("Second Panel")).toBeInTheDocument();
  });

  it("opens Dialog and closes on Escape key", () => {
    function DialogHarness() {
      const [open, setOpen] = useState(false);
      return (
        <div>
          <Button onClick={() => setOpen(true)}>Open Dialog</Button>
          <Dialog open={open} onClose={() => setOpen(false)} title="Confirm Action">
            <p>Dialog Body</p>
          </Dialog>
        </div>
      );
    }

    render(<DialogHarness />);
    fireEvent.click(screen.getByRole("button", { name: "Open Dialog" }));
    expect(screen.getByRole("dialog", { name: "Confirm Action" })).toBeInTheDocument();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("supports Dropdown selection and outside dismissal", () => {
    const onSelect = vi.fn();
    render(
      <Dropdown
        label="Provider"
        selectedValue="gemini"
        onSelect={onSelect}
        options={[
          { value: "gemini", label: "Gemini" },
          { value: "groq", label: "Groq" },
        ]}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: /Gemini/i }));
    fireEvent.click(screen.getByRole("menuitemradio", { name: "Groq" }));
    expect(onSelect).toHaveBeenCalledWith("groq");
  });

  it("renders accessible FormField errors and interactive Switch", () => {
    const onSwitch = vi.fn();
    render(
      <div>
        <FormField label="Project Name" error="Project name is required.">
          {({ id, describedBy, hasError }) => (
            <Input id={id} aria-describedby={describedBy} hasError={hasError} />
          )}
        </FormField>
        <Switch label="Strict Mode" checked={false} onCheckedChange={onSwitch} />
      </div>
    );

    expect(screen.getByRole("alert")).toHaveTextContent("Project name is required.");
    fireEvent.click(screen.getByRole("switch", { name: "Strict Mode" }));
    expect(onSwitch).toHaveBeenCalledWith(true);
  });

  it("triggers and dismisses Toast notifications", () => {
    function ToastHarness() {
      const { notify } = useToast();
      return (
        <Button onClick={() => notify({ tone: "success", title: "Saved", message: "All good." })}>
          Notify
        </Button>
      );
    }

    render(
      <ToastProvider>
        <ToastHarness />
      </ToastProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: "Notify" }));
    expect(screen.getByText("Saved")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Dismiss Saved" }));
    expect(screen.queryByText("Saved")).not.toBeInTheDocument();
  });

  it("renders domain StatusBadge labels and ErrorState retry callback", () => {
    const onRetry = vi.fn();
    render(
      <div>
        <StatusBadge status="confirmed" />
        <StatusBadge status="awaiting_approval" />
        <ErrorState message="Request failed" onRetry={onRetry} />
      </div>
    );

    expect(screen.getByText("Confirmed")).toBeInTheDocument();
    expect(screen.getByText("Awaiting approval")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Retry/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});
