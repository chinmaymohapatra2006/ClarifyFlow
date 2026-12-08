import { AlertTriangle, ExternalLink } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Badge } from "../../shared/components/Badge";
import { formatSourceType, formatVerificationStatus } from "../../shared/utils/formatters";
import type { ExtractionEvidenceItem } from "../../types/contracts";
import type { IntakeSourceRecord } from "../project-intake/types";
import { resolveEvidenceAnchor } from "./evidenceAnchor";

export function AnchoredQuoteView({
  sourceContent,
  evItem,
}: {
  sourceContent: string;
  evItem: ExtractionEvidenceItem;
}) {
  const resolved = resolveEvidenceAnchor(sourceContent, evItem);

  if (resolved.anchored) {
    return (
      <p className="max-h-60 overflow-y-auto whitespace-pre-wrap break-words [overflow-wrap:anywhere] text-xs leading-relaxed text-[var(--cf-text-secondary)]">
        {resolved.before}
        <mark className="rounded bg-[var(--cf-highlight-bg)] px-1 py-0.5 font-medium text-[var(--cf-highlight-text)]">
          {resolved.match}
        </mark>
        {resolved.after}
      </p>
    );
  }

  return (
    <div className="space-y-1.5">
      {resolved.warning && (
        <p
          role="status"
          className="flex items-start gap-1.5 text-[11px] font-medium text-[var(--cf-warning-text)]"
        >
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>{resolved.warning}</span>
        </p>
      )}
      <blockquote className="rounded border-l-2 border-[var(--cf-border-strong)] bg-[var(--cf-surface)] px-2.5 py-1.5 text-xs italic text-[var(--cf-text-secondary)]">
        &ldquo;{resolved.match}&rdquo;
      </blockquote>
    </div>
  );
}

export function EvidenceListView({
  itemId,
  evidence,
  sourcesById,
  onOpenSources,
}: {
  itemId: string;
  evidence: ExtractionEvidenceItem[];
  sourcesById: Map<string, IntakeSourceRecord>;
  onOpenSources?: () => void;
}) {
  const distinctSources = useMemo(() => {
    const map = new Map<string, { sourceId: string; sourceType: string }>();
    for (const ev of evidence) {
      if (!map.has(ev.evidence.source_id)) {
        map.set(ev.evidence.source_id, {
          sourceId: ev.evidence.source_id,
          sourceType: ev.source_type,
        });
      }
    }
    return Array.from(map.values());
  }, [evidence]);

  const [selectedSourceId, setSelectedSourceId] = useState<string>("__all__");

  useEffect(() => {
    if (
      selectedSourceId !== "__all__" &&
      !distinctSources.some((src) => src.sourceId === selectedSourceId)
    ) {
      setSelectedSourceId("__all__");
    }
  }, [distinctSources, selectedSourceId]);

  const visibleEvidence =
    selectedSourceId === "__all__"
      ? evidence
      : evidence.filter((ev) => ev.evidence.source_id === selectedSourceId);

  return (
    <div className="space-y-2.5 border-t border-[var(--cf-border)] pt-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-xs font-semibold text-[var(--cf-text-primary)]">
            Supporting Source Evidence ({evidence.length})
          </p>
          {onOpenSources && (
            <button
              type="button"
              onClick={onOpenSources}
              className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--cf-primary)] hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--cf-focus-ring)]"
            >
              <ExternalLink className="h-3 w-3" aria-hidden="true" />
              <span>View in Sources</span>
            </button>
          )}
        </div>

        {distinctSources.length > 1 && (
          <div
            role="group"
            aria-label={`Filter evidence sources for ${itemId}`}
            className="flex flex-wrap items-center gap-1.5"
          >
            <button
              type="button"
              aria-pressed={selectedSourceId === "__all__"}
              onClick={() => setSelectedSourceId("__all__")}
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--cf-focus-ring)] ${
                selectedSourceId === "__all__"
                  ? "border-[var(--cf-primary)] bg-[var(--cf-primary)]/10 text-[var(--cf-text-primary)]"
                  : "border-[var(--cf-border)] bg-[var(--cf-surface)] text-[var(--cf-text-muted)] hover:text-[var(--cf-text-primary)]"
              }`}
            >
              All sources ({evidence.length})
            </button>
            {distinctSources.map((src) => (
              <button
                key={src.sourceId}
                type="button"
                aria-pressed={selectedSourceId === src.sourceId}
                onClick={() => setSelectedSourceId(src.sourceId)}
                className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--cf-focus-ring)] ${
                  selectedSourceId === src.sourceId
                    ? "border-[var(--cf-primary)] bg-[var(--cf-primary)]/10 text-[var(--cf-text-primary)]"
                    : "border-[var(--cf-border)] bg-[var(--cf-surface)] text-[var(--cf-text-muted)] hover:text-[var(--cf-text-primary)]"
                }`}
              >
                {src.sourceId} ({src.sourceType})
              </button>
            ))}
          </div>
        )}
      </div>

      {visibleEvidence.map((evItem) => {
        const matchingSource = sourcesById.get(evItem.evidence.source_id);
        return (
          <div
            key={evItem.evidence.evidence_id}
            className="space-y-1.5 rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/40 p-3"
          >
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-mono font-semibold text-[var(--cf-text-primary)]">
                {matchingSource?.title || evItem.evidence.source_id}
              </span>
              <span className="font-mono text-[11px] text-[var(--cf-text-muted)]">
                {evItem.evidence.source_id} · Rev {evItem.source_revision}
              </span>
              <Badge
                tone={evItem.evidence_origin === "freelancer_meeting_notes" ? "warning" : "neutral"}
              >
                {formatSourceType(evItem.source_type)}
              </Badge>
              <Badge tone={evItem.is_ambiguous_occurrence ? "warning" : "success"}>
                {evItem.is_ambiguous_occurrence
                  ? "Evidence needs review"
                  : formatVerificationStatus(evItem.evidence.verification_status)}
              </Badge>
              {evItem.evidence_origin === "freelancer_meeting_notes" && (
                <span className="text-[var(--cf-warning-text)]">
                  Freelancer meeting notes (unverified)
                </span>
              )}
            </div>

            {matchingSource ? (
              <AnchoredQuoteView sourceContent={matchingSource.content} evItem={evItem} />
            ) : (
              <p className="text-xs italic text-[var(--cf-text-secondary)]">
                &ldquo;{evItem.evidence.quoted_text}&rdquo;
              </p>
            )}

            {evItem.verification_reasons.length > 0 && (
              <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-[var(--cf-warning-text)]">
                {evItem.verification_reasons.map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
            )}
          </div>
        );
      })}
    </div>
  );
}
