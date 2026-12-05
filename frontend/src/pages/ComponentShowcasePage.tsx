import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge } from "../shared/components/Badge";
import { Button } from "../shared/components/Button";
import { Card } from "../shared/components/Card";
import { Dialog } from "../shared/components/Dialog";
import { Dropdown } from "../shared/components/Dropdown";
import {
  EmptyState,
  ErrorState,
  LoadingIndicator,
  Skeleton,
} from "../shared/components/Feedback";
import {
  Checkbox,
  FormField,
  Input,
  RadioGroup,
  Select,
  Switch,
  Textarea,
} from "../shared/components/FormControls";
import { StatusBadge, type DomainStatusKind } from "../shared/components/StatusBadge";
import { Tabs } from "../shared/components/Tabs";
import { useToast } from "../shared/components/ToastContext";
import { AppShell } from "../shared/layout/AppShell";

const STATUS_KINDS: DomainStatusKind[] = [
  "confirmed",
  "unclear",
  "missing",
  "conflict",
  "pending_review",
  "awaiting_approval",
  "approved",
  "rejected",
];

export function ComponentShowcasePage() {
  const { notify } = useToast();
  const [dialogOpen, setDialogOpen] = useState(false);
  const [dropdownValue, setDropdownValue] = useState("gemini");
  const [textValue, setTextValue] = useState("");
  const [notesValue, setNotesValue] = useState("");
  const [channel, setChannel] = useState("written_message");
  const [checked, setChecked] = useState(false);
  const [radioValue, setRadioValue] = useState("client_decides");
  const [switchValue, setSwitchValue] = useState(true);

  return (
    <AppShell
      pageTitle="UI Component Showcase (Dev)"
      headerStatus={<Badge tone="warning">Development Testing Only</Badge>}
      headerActions={
        <Link to="/">
          <Button variant="outline" size="sm">
            Back to Overview
          </Button>
        </Link>
      }
    >
      <div className="space-y-6">
        <Card
          title="Development Component Showcase"
          subtitle="Internal verification surface for ClarifyFlow's reusable UI primitives. Not a live client workflow."
        >
          <p className="text-sm text-[var(--cf-text-secondary)]">
            Use this page to verify keyboard navigation, light/dark theme tokens, dialogs,
            dropdowns, form controls, status badges, and toast notifications.
          </p>
        </Card>

        <Card title="Buttons & Notifications">
          <div className="flex flex-wrap gap-2">
            <Button
              variant="primary"
              onClick={() =>
                notify({ tone: "success", title: "Action triggered", message: "Primary clicked." })
              }
            >
              Primary
            </Button>
            <Button variant="secondary">Secondary</Button>
            <Button variant="outline">Outline</Button>
            <Button variant="ghost">Ghost</Button>
            <Button
              variant="destructive"
              onClick={() =>
                notify({ tone: "error", title: "Destructive test", message: "Error toast shown." })
              }
            >
              Destructive
            </Button>
            <Button variant="primary" isLoading>
              Loading
            </Button>
            <Button variant="outline" disabled>
              Disabled
            </Button>
          </div>
        </Card>

        <Card title="Domain Status Indicators">
          <div className="flex flex-wrap gap-2">
            {STATUS_KINDS.map((kind) => (
              <StatusBadge key={kind} status={kind} />
            ))}
          </div>
        </Card>

        <Card title="Tabs, Dropdown & Dialog">
          <Tabs
            ariaLabel="Showcase sections"
            items={[
              {
                id: "controls",
                label: "Interactive Controls",
                content: (
                  <div className="flex flex-wrap items-center gap-3 pt-2">
                    <Dropdown
                      label="Provider preference"
                      selectedValue={dropdownValue}
                      onSelect={setDropdownValue}
                      options={[
                        { value: "gemini", label: "Gemini (Primary)" },
                        { value: "groq", label: "Groq (Alternative)" },
                        { value: "mock", label: "Mock (Testing)" },
                      ]}
                    />
                    <Button variant="primary" onClick={() => setDialogOpen(true)}>
                      Open Confirmation Dialog
                    </Button>
                  </div>
                ),
              },
              {
                id: "feedback",
                label: "Feedback States",
                content: (
                  <div className="space-y-4 pt-2">
                    <LoadingIndicator label="Verifying sample state…" />
                    <Skeleton className="h-5 w-2/3" />
                    <EmptyState
                      title="No records yet"
                      description="Empty states clearly explain what to do next."
                    />
                    <ErrorState
                      message="Example recoverable error state."
                      onRetry={() =>
                        notify({ tone: "info", title: "Retry clicked", message: "Callback ran." })
                      }
                    />
                  </div>
                ),
              },
            ]}
          />
        </Card>

        <Card title="Form Controls">
          <div className="grid gap-4 sm:grid-cols-2">
            <FormField label="Project title" description="Short descriptive name">
              {({ id, describedBy, hasError }) => (
                <Input
                  id={id}
                  aria-describedby={describedBy}
                  hasError={hasError}
                  value={textValue}
                  onChange={(e) => setTextValue(e.target.value)}
                  placeholder="e.g. Client Portal MVP"
                />
              )}
            </FormField>

            <FormField label="Source channel">
              {({ id }) => (
                <Select
                  id={id}
                  value={channel}
                  onChange={(e) => setChannel(e.target.value)}
                  options={[
                    { value: "written_message", label: "Written message" },
                    { value: "phone_call_notes", label: "Phone call notes" },
                  ]}
                />
              )}
            </FormField>

            <div className="sm:col-span-2">
              <FormField label="Sample notes" description="Supports character counting">
                {({ id, describedBy }) => (
                  <Textarea
                    id={id}
                    aria-describedby={describedBy}
                    value={notesValue}
                    onChange={(e) => setNotesValue(e.target.value)}
                    maxLength={500}
                    showCount
                    placeholder="Enter sample notes…"
                  />
                )}
              </FormField>
            </div>

            <Checkbox
              label="Client-confirmed source"
              description="Distinguishes verified input from unverified notes"
              checked={checked}
              onChange={(e) => setChecked(e.target.checked)}
            />

            <Switch
              label="Strict provenance mode"
              description="Keep AI proposals separate from confirmed scope"
              checked={switchValue}
              onCheckedChange={setSwitchValue}
            />

            <RadioGroup
              name="showcase-owner"
              legend="Decision ownership"
              value={radioValue}
              onChange={setRadioValue}
              options={[
                { value: "client_decides", label: "Client decides" },
                { value: "developer_proposes", label: "Developer proposes" },
              ]}
            />
          </div>
        </Card>

        <Dialog
          open={dialogOpen}
          onClose={() => setDialogOpen(false)}
          title="Sample Confirmation Dialog"
          description="Supports Escape dismissal, backdrop click, and focus restoration."
          footer={
            <>
              <Button variant="outline" onClick={() => setDialogOpen(false)}>
                Cancel
              </Button>
              <Button
                variant="primary"
                onClick={() => {
                  setDialogOpen(false);
                  notify({ tone: "info", title: "Dialog confirmed" });
                }}
              >
                Confirm
              </Button>
            </>
          }
        >
          <p>Dialog content adapts cleanly to desktop and mobile viewports.</p>
        </Dialog>
      </div>
    </AppShell>
  );
}
