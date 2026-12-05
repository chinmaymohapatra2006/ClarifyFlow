import { CheckCircle2, ClipboardList, FileCheck2, MessageSquareText } from "lucide-react";
import { Link } from "react-router-dom";
import {
  ConnectivityBadge,
  ConnectivityPanel,
} from "../features/connectivity/ConnectivityStatus";
import { useBackendHealth } from "../features/connectivity/useBackendHealth";
import { Badge } from "../shared/components/Badge";
import { Button } from "../shared/components/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../shared/components/Card";
import { AppShell } from "../shared/layout/AppShell";

const WORKFLOW_STAGES = [
  {
    step: "1",
    title: "Capture the request",
    description:
      "Paste written client messages, emails, or manual call and meeting notes while preserving original provenance.",
    icon: ClipboardList,
  },
  {
    step: "2",
    title: "Review the requirements",
    description:
      "Inspect extracted requirements, exact source evidence, and clear Confirmed, Unclear, or Missing classifications.",
    icon: CheckCircle2,
  },
  {
    step: "3",
    title: "Clarify decisions",
    description:
      "Send prioritized, client-friendly questions and track whether choices belong to the client or are developer-recommended.",
    icon: MessageSquareText,
  },
  {
    step: "4",
    title: "Prepare the brief",
    description:
      "Assemble an editable project brief and confirmed-only deliverables checklist without turning AI assumptions into scope.",
    icon: FileCheck2,
  },
];

export function OverviewPage() {
  const { state, retry } = useBackendHealth();

  return (
    <AppShell pageTitle="Overview" headerStatus={<ConnectivityBadge state={state} />}>
      <div className="space-y-6">
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="success">Project Intake Ready</Badge>
            </div>
            <CardTitle className="text-xl sm:text-2xl">
              Turn unclear client requests into clear project requirements.
            </CardTitle>
            <CardDescription className="max-w-3xl text-sm sm:text-base">
              ClarifyFlow helps freelancers analyze requests, identify missing details, ask better
              questions, and prepare evidence-backed project briefs.
            </CardDescription>
            <div className="pt-2">
              <Link to="/projects/new">
                <Button variant="primary">Start New Project Intake</Button>
              </Link>
            </div>
          </CardHeader>
        </Card>

        <section aria-labelledby="workflow-heading" className="space-y-3">
          <h2
            id="workflow-heading"
            className="text-base font-semibold text-[var(--cf-text-primary)]"
          >
            Planned Four-Stage Discovery Workflow
          </h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {WORKFLOW_STAGES.map((stage) => {
              const Icon = stage.icon;
              return (
                <Card key={stage.step} className="flex flex-col justify-between p-4 sm:p-5">
                  <CardContent className="space-y-2.5">
                    <div className="flex items-center justify-between">
                      <span className="inline-flex h-7 w-7 items-center justify-center rounded-[var(--cf-radius-md)] bg-[var(--cf-primary-subtle)] text-xs font-semibold text-[var(--cf-primary)]">
                        {stage.step}
                      </span>
                      <Icon className="h-4 w-4 text-[var(--cf-text-muted)]" aria-hidden="true" />
                    </div>
                    <h3 className="text-sm font-semibold text-[var(--cf-text-primary)]">
                      {stage.title}
                    </h3>
                    <p className="text-xs leading-relaxed text-[var(--cf-text-secondary)]">
                      {stage.description}
                    </p>
                  </CardContent>
                </Card>
              );
            })}
          </div>
        </section>

        <ConnectivityPanel state={state} onRetry={() => void retry()} />

        <Card
          title="Current Development Stage"
          subtitle="Project creation, written client request intake, and manual meeting notes are active. AI extraction and brief generation are planned next."
        >
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-[var(--cf-text-secondary)]">
              AI requirement extraction, ambiguity detection, clarification workflows, and database
              persistence will be added in upcoming prompts and remain marked as unavailable in
              navigation.
            </p>
            <Link to="/dev/components" className="shrink-0">
              <Button variant="outline" size="sm">
                UI Component Showcase (Dev)
              </Button>
            </Link>
          </div>
        </Card>
      </div>
    </AppShell>
  );
}
