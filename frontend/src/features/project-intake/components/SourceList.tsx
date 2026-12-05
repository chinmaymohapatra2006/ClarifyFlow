import {
  ArrowDown,
  ArrowUp,
  ChevronDown,
  ChevronUp,
  FileText,
  Pencil,
  PhoneCall,
  Trash2,
} from "lucide-react";
import { useState } from "react";
import { Badge } from "../../../shared/components/Badge";
import { Button } from "../../../shared/components/Button";
import { Card } from "../../../shared/components/Card";
import { Dialog } from "../../../shared/components/Dialog";
import { EmptyState } from "../../../shared/components/Feedback";
import { formatSourceType, formatTimestamp } from "../../../shared/utils/formatters";
import type { IntakeSourceRecord } from "../types";

interface SourceListProps {
  sources: IntakeSourceRecord[];
  isBusy?: boolean;
  hasDownstreamResults?: boolean;
  onEdit: (source: IntakeSourceRecord) => void;
  onRemove: (sourceId: string) => Promise<boolean> | boolean;
  onMove: (sourceId: string, direction: "up" | "down") => void;
}

export function SourceList({
  sources,
  isBusy = false,
  hasDownstreamResults = false,
  onEdit,
  onRemove,
  onMove,
}: SourceListProps) {
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});
  const [pendingDelete, setPendingDelete] = useState<IntakeSourceRecord | null>(null);

  const toggleExpand = (sourceId: string) => {
    setExpandedIds((prev) => ({ ...prev, [sourceId]: !prev[sourceId] }));
  };

  if (sources.length === 0) {
    return (
      <Card title="Added Sources (0)">
        <EmptyState
          title="No client sources added yet"
          description="Add a written client request or manual call/meeting notes above to start building this project draft."
        />
      </Card>
    );
  }

  return (
    <Card
      title={`Added Sources (${sources.length})`}
      subtitle="Each source preserves its channel type, original wording, revision, and unverified confirmation status."
    >
      <div className="space-y-3">
        {sources.map((src, index) => {
          const isExpanded = Boolean(expandedIds[src.source_id]);
          const isLong = src.content.length > 240;
          const previewText =
            isLong && !isExpanded ? `${src.content.slice(0, 240)}…` : src.content;
          const isMeetingNote = src.evidence_origin === "freelancer_meeting_notes";

          return (
            <article
              key={src.source_id}
              aria-label={`Source ${src.source_id}`}
              className={`rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] border-l-4 bg-[var(--cf-surface-muted)]/35 p-4 space-y-3 ${
                isMeetingNote
                  ? "border-l-[var(--cf-warning-border)]"
                  : "border-l-[var(--cf-primary)]"
              }`}
            >
              <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface)] px-2 py-0.5 text-xs font-mono font-semibold text-[var(--cf-text-primary)]">
                      {src.source_id}
                    </span>
                    <Badge tone={isMeetingNote ? "warning" : "neutral"}>
                      {isMeetingNote ? (
                        <PhoneCall className="h-3 w-3" aria-hidden="true" />
                      ) : (
                        <FileText className="h-3 w-3" aria-hidden="true" />
                      )}
                      <span>{formatSourceType(src.source_type)}</span>
                    </Badge>
                    <Badge tone={isMeetingNote ? "warning" : "neutral"}>
                      {isMeetingNote
                        ? "Freelancer Note · Unverified"
                        : "Written Source · Unapproved"}
                    </Badge>
                    {src.revision && src.revision > 1 && (
                      <Badge tone="neutral">rev. {src.revision}</Badge>
                    )}
                  </div>
                  {src.title && (
                    <h3 className="break-words text-sm font-semibold text-[var(--cf-text-primary)]">
                      {src.title}
                    </h3>
                  )}
                  <p className="text-xs text-[var(--cf-text-muted)]">
                    Entered by {src.entered_by}
                    {src.source_date ? ` · Discussion date: ${src.source_date}` : ""}
                    {src.created_at ? ` · Added ${formatTimestamp(src.created_at)}` : ""}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label={`Move ${src.source_id} up`}
                    title="Move up"
                    disabled={isBusy || index === 0}
                    onClick={() => onMove(src.source_id, "up")}
                  >
                    <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label={`Move ${src.source_id} down`}
                    title="Move down"
                    disabled={isBusy || index === sources.length - 1}
                    onClick={() => onMove(src.source_id, "down")}
                  >
                    <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    aria-label={`Edit ${src.source_id}`}
                    disabled={isBusy}
                    onClick={() => onEdit(src)}
                  >
                    <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Edit</span>
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    aria-label={`Remove ${src.source_id}`}
                    disabled={isBusy}
                    onClick={() => setPendingDelete(src)}
                  >
                    <Trash2 className="h-3.5 w-3.5 text-[var(--cf-danger)]" aria-hidden="true" />
                    <span>Remove</span>
                  </Button>
                </div>
              </div>

              <p className="whitespace-pre-wrap break-words [overflow-wrap:anywhere] rounded-[var(--cf-radius-sm)] border border-[var(--cf-border)] bg-[var(--cf-surface)] p-3 text-sm leading-relaxed text-[var(--cf-text-primary)]">
                {previewText}
              </p>

              {isLong && (
                <div>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => toggleExpand(src.source_id)}
                  >
                    {isExpanded ? (
                      <>
                        <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Collapse text</span>
                      </>
                    ) : (
                      <>
                        <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Expand full text</span>
                      </>
                    )}
                  </Button>
                </div>
              )}
            </article>
          );
        })}
      </div>

      <Dialog
        open={pendingDelete !== null}
        onClose={() => setPendingDelete(null)}
        title="Remove Source"
        description={
          pendingDelete
            ? `Are you sure you want to remove ${pendingDelete.source_id} (${formatSourceType(pendingDelete.source_type)}) from this project?`
            : undefined
        }
        footer={
          <>
            <Button variant="outline" disabled={isBusy} onClick={() => setPendingDelete(null)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              isLoading={isBusy}
              onClick={async () => {
                if (pendingDelete) {
                  const ok = await onRemove(pendingDelete.source_id);
                  if (ok) {
                    setPendingDelete(null);
                  }
                }
              }}
            >
              Confirm Remove
            </Button>
          </>
        }
      >
        <div className="space-y-2">
          <p>This action removes the selected source while preserving all other sources.</p>
          {hasDownstreamResults && (
            <p className="rounded-[var(--cf-radius-sm)] border border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] p-2.5 text-xs text-[var(--cf-warning-text)]">
              Removing a source will mark existing extraction, ambiguity analysis, clarification,
              and brief results as stale until you re-run them.
            </p>
          )}
        </div>
      </Dialog>
    </Card>
  );
}
