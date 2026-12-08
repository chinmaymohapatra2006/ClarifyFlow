import { GitCompare, AlertTriangle, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Badge } from "../../shared/components/Badge";
import { Button } from "../../shared/components/Button";
import { Card } from "../../shared/components/Card";
import type { BriefVersionComparison, ProjectBrief } from "../../types/contracts";

export interface BriefVersionComparePanelProps {
  versions: ProjectBrief[];
  comparison: BriefVersionComparison | null;
  isComparing: boolean;
  compareError: string | null;
  onCompare: (baseVersion: number, targetVersion: number) => Promise<BriefVersionComparison | null>;
  onClearComparison: () => void;
}

export function BriefVersionComparePanel({
  versions,
  comparison,
  isComparing,
  compareError,
  onCompare,
  onClearComparison,
}: BriefVersionComparePanelProps) {
  const sorted = [...versions].sort((a, b) => (a.version ?? 1) - (b.version ?? 1));
  const defaultBase = sorted[0]?.version ?? 1;
  const defaultTarget = sorted[sorted.length - 1]?.version ?? defaultBase;

  const [baseVersion, setBaseVersion] = useState<number>(defaultBase);
  const [targetVersion, setTargetVersion] = useState<number>(defaultTarget);
  const prevDefaultTargetRef = useRef<number>(defaultTarget);

  useEffect(() => {
    const validVersions = new Set(sorted.map((v) => v.version ?? 1));
    if (!validVersions.has(baseVersion)) {
      setBaseVersion(defaultBase);
    }
    if (!validVersions.has(targetVersion) || prevDefaultTargetRef.current !== defaultTarget) {
      setTargetVersion(defaultTarget);
    }
    prevDefaultTargetRef.current = defaultTarget;
  }, [sorted, defaultBase, defaultTarget, baseVersion, targetVersion]);

  if (sorted.length < 2) {
    return null;
  }

  return (
    <Card className="space-y-3" aria-labelledby="brief-compare-heading">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <GitCompare className="h-4 w-4 text-[var(--cf-primary)]" aria-hidden="true" />
          <h3
            id="brief-compare-heading"
            className="text-sm font-semibold text-[var(--cf-text-primary)]"
          >
            Compare Brief Versions
          </h3>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <label className="flex items-center gap-1">
            <span className="text-[var(--cf-text-secondary)]">Base:</span>
            <select
              aria-label="Base brief version"
              value={baseVersion}
              onChange={(e) => setBaseVersion(Number(e.target.value))}
              className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface)] px-2 py-1 text-xs text-[var(--cf-text-primary)]"
            >
              {sorted.map((item) => {
                const ver = item.version ?? 1;
                return (
                  <option key={item.brief_id ?? ver} value={ver}>
                    v{ver} (Rev {item.revision ?? 1})
                  </option>
                );
              })}
            </select>
          </label>
          <label className="flex items-center gap-1">
            <span className="text-[var(--cf-text-secondary)]">Target:</span>
            <select
              aria-label="Target brief version"
              value={targetVersion}
              onChange={(e) => setTargetVersion(Number(e.target.value))}
              className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface)] px-2 py-1 text-xs text-[var(--cf-text-primary)]"
            >
              {sorted.map((item) => {
                const ver = item.version ?? 1;
                return (
                  <option key={item.brief_id ?? ver} value={ver}>
                    v{ver} (Rev {item.revision ?? 1})
                  </option>
                );
              })}
            </select>
          </label>
          <Button
            variant="outline"
            size="sm"
            isLoading={isComparing}
            disabled={isComparing || baseVersion === targetVersion}
            onClick={() => void onCompare(baseVersion, targetVersion)}
          >
            Compare Versions
          </Button>
          {comparison && (
            <Button variant="outline" size="sm" onClick={onClearComparison}>
              <X className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Close Diff</span>
            </Button>
          )}
        </div>
      </div>

      {compareError && (
        <p role="alert" className="text-xs text-[var(--cf-danger-text)]">
          {compareError}
        </p>
      )}

      {comparison && (
        <div className="space-y-3 border-t border-[var(--cf-border)] pt-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="neutral">
              v{comparison.old_version} → v{comparison.new_version}
            </Badge>
            <Badge tone="neutral">{comparison.changed_sections.length} changed section(s)</Badge>
            {comparison.affected_manual_edits.length > 0 && (
              <Badge tone="warning">
                {comparison.affected_manual_edits.length} manually edited field(s) in prior version
              </Badge>
            )}
          </div>

          <p className="text-[var(--cf-text-secondary)]">{comparison.summary_note}</p>

          {comparison.affected_manual_edits.length > 0 && (
            <div className="flex items-start gap-2 rounded border border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)]/40 p-2.5 text-[var(--cf-warning-text)]">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>
                Manually edited fields preserved in v{comparison.old_version}:{" "}
                <strong>{comparison.affected_manual_edits.join(", ")}</strong>. Review section diffs
                below before discarding previous wording.
              </span>
            </div>
          )}

          {comparison.section_diffs.filter((d) => d.changed).length === 0 ? (
            <p className="text-[var(--cf-text-muted)]">
              No text differences across tracked sections between v{comparison.old_version} and v
              {comparison.new_version}.
            </p>
          ) : (
            <ul className="space-y-2">
              {comparison.section_diffs
                .filter((d) => d.changed)
                .map((diff) => (
                  <li
                    key={diff.section_key}
                    className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/20 p-2.5"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-[var(--cf-text-primary)]">
                        {diff.section_title}
                      </span>
                      {diff.manual_edit_affected && (
                        <Badge tone="warning">Manual edit in prior version</Badge>
                      )}
                    </div>
                    <div className="mt-2 grid gap-2 sm:grid-cols-2">
                      <div className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface)] p-2">
                        <div className="mb-1 text-[11px] font-medium text-[var(--cf-text-muted)]">
                          v{comparison.old_version}
                        </div>
                        <pre className="whitespace-pre-wrap font-sans text-xs text-[var(--cf-text-secondary)]">
                          {diff.previous_text}
                        </pre>
                      </div>
                      <div className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface)] p-2">
                        <div className="mb-1 text-[11px] font-medium text-[var(--cf-text-muted)]">
                          v{comparison.new_version}
                        </div>
                        <pre className="whitespace-pre-wrap font-sans text-xs text-[var(--cf-text-primary)]">
                          {diff.updated_text}
                        </pre>
                      </div>
                    </div>
                  </li>
                ))}
            </ul>
          )}
        </div>
      )}
    </Card>
  );
}
