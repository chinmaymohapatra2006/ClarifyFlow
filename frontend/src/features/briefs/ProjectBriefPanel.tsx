import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Copy,
  Download,
  Edit3,
  Eye,
  FileCheck2,
  FileText,
  FolderSearch,
  MessageSquareMore,
  RefreshCw,
  Save,
  ShieldAlert,
  Sparkles,
  Users,
  XCircle,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Badge } from "../../shared/components/Badge";
import { Button } from "../../shared/components/Button";
import { Card } from "../../shared/components/Card";
import { EmptyState, ErrorState, LoadingIndicator } from "../../shared/components/Feedback";
import { useToast } from "../../shared/components/ToastContext";
import {
  formatApprovalState,
  formatConfirmationState,
  formatDecisionOwner,
  formatSourceType,
  formatTimestamp,
} from "../../shared/utils/formatters";
import type {
  AmbiguityAnalysisResult,
  BriefEvidenceLink,
  BriefGenerateRequest,
  BriefListResponse,
  BriefQualityIssue,
  BriefUpdateRequest,
  BriefVersionComparison,
  DeliverableItem,
  ProjectBrief,
  ReviewStatus,
} from "../../types/contracts";
import { BriefQualityCard } from "./BriefQualityCard";
import { renderBriefAsMarkdown } from "./briefRenderers";
import { BriefVersionComparePanel } from "./BriefVersionComparePanel";
import { formatBriefForClipboard } from "./copyBrief";

export interface ProjectBriefPanelProps {
  projectTitle: string;
  resetKey?: string | number;
  isBackendSynced: boolean;
  analysisResult: AmbiguityAnalysisResult | null;
  isAnalysisStale: boolean;
  briefList: BriefListResponse | null;
  activeBrief: ProjectBrief | null;
  comparison?: BriefVersionComparison | null;
  isLoading: boolean;
  isGenerating: boolean;
  isSaving: boolean;
  isComparing?: boolean;
  error: string | null;
  compareError?: string | null;
  onSelectVersion?: (briefId: string) => void;
  onCompareVersions?: (
    baseVersion: number,
    targetVersion: number
  ) => Promise<BriefVersionComparison | null>;
  onClearComparison?: () => void;
  onGenerate: (opts?: BriefGenerateRequest) => Promise<ProjectBrief | null>;
  onSaveEdits: (briefId: string, payload: BriefUpdateRequest) => Promise<ProjectBrief>;
  onNavigateToSources: () => void;
  onNavigateToClarifications: () => void;
}

interface EditorDraftState {
  overview: string;
  objectivesText: string;
  targetUsers: string;
  timeline: string;
  overviewNote: string;
  reviewStatus: ReviewStatus;
}

function CollapsibleSection({
  id,
  title,
  badge,
  defaultOpen = true,
  children,
}: {
  id: string;
  title: string;
  badge?: ReactNode;
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);

  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h3 id={`${id}-heading`} className="text-sm font-semibold text-[var(--cf-text-primary)]">
            {title}
          </h3>
          {badge}
        </div>
        <Button
          variant="outline"
          size="sm"
          aria-expanded={open}
          aria-controls={`${id}-content`}
          onClick={() => setOpen((prev) => !prev)}
        >
          {open ? (
            <>
              <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Collapse</span>
            </>
          ) : (
            <>
              <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Expand</span>
            </>
          )}
        </Button>
      </div>
      {open && (
        <div id={`${id}-content`} role="region" aria-labelledby={`${id}-heading`}>
          {children}
        </div>
      )}
    </Card>
  );
}

export function ProjectBriefPanel({
  projectTitle,
  resetKey,
  isBackendSynced,
  analysisResult,
  isAnalysisStale,
  briefList,
  activeBrief,
  comparison = null,
  isLoading,
  isGenerating,
  isSaving,
  isComparing = false,
  error,
  compareError = null,
  onSelectVersion,
  onCompareVersions,
  onClearComparison,
  onGenerate,
  onSaveEdits,
  onNavigateToSources,
  onNavigateToClarifications,
}: ProjectBriefPanelProps) {
  const { notify } = useToast();
  const [useAiWording, setUseAiWording] = useState(false);
  const [viewMode, setViewMode] = useState<"structured" | "markdown">("structured");
  const [isEditing, setIsEditing] = useState(false);
  const [editorDraft, setEditorDraft] = useState<EditorDraftState | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = useState<string | null>(null);
  const [copyStatus, setCopyStatus] = useState<{ tone: "info" | "error"; text: string } | null>(
    null
  );
  const [inspectedEvidence, setInspectedEvidence] = useState<BriefEvidenceLink[]>([]);
  const prevResetKeyRef = useRef<string | number | undefined>(resetKey);
  const prevActiveBriefIdRef = useRef<string | undefined>(activeBrief?.brief_id);

  useEffect(() => {
    if (prevResetKeyRef.current !== resetKey) {
      prevResetKeyRef.current = resetKey;
      setUseAiWording(false);
      setViewMode("structured");
      setIsEditing(false);
      setEditorDraft(null);
      setSaveError(null);
      setSaveSuccess(null);
      setCopyStatus(null);
      setInspectedEvidence([]);
    }
  }, [resetKey]);

  useEffect(() => {
    const nextBriefId = activeBrief?.brief_id;
    if (prevActiveBriefIdRef.current !== nextBriefId) {
      prevActiveBriefIdRef.current = nextBriefId;
      setIsEditing(false);
      setEditorDraft(null);
      setSaveError(null);
      setSaveSuccess(null);
      setInspectedEvidence([]);
    }
  }, [activeBrief?.brief_id]);

  const handleCopyMarkdown = async () => {
    if (!activeBrief) return;
    const md = renderBriefAsMarkdown(activeBrief);
    try {
      if (typeof navigator === "undefined" || !navigator.clipboard?.writeText) {
        throw new Error("Clipboard API unavailable in this browser.");
      }
      await navigator.clipboard.writeText(md);
      setCopyStatus({ tone: "info", text: "Markdown brief copied to clipboard." });
      notify({ tone: "info", title: "Markdown brief copied" });
    } catch (err) {
      setCopyStatus({
        tone: "error",
        text:
          err instanceof Error
            ? `${err.message} Switch to Markdown Preview to copy manually.`
            : "Clipboard access failed; switch to Markdown Preview to copy manually.",
      });
    }
  };

  const handleDownloadMarkdown = () => {
    if (!activeBrief) return;
    const md = renderBriefAsMarkdown(activeBrief);
    const slug = (projectTitle || "clarifyflow-project")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "");
    const filename = `${slug || "clarifyflow-project"}-brief-v${activeBrief.version ?? 1}.md`;
    try {
      if (typeof URL === "undefined" || typeof URL.createObjectURL !== "function") {
        throw new Error("File download unavailable in this environment.");
      }
      const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(url);
      setCopyStatus({ tone: "info", text: `Downloaded Markdown brief (${filename}).` });
    } catch {
      setCopyStatus({
        tone: "error",
        text: "Unable to download file automatically; open Markdown Preview to copy manually.",
      });
    }
  };

  const handleQualityAction = (issue: BriefQualityIssue) => {
    if (issue.action_target === "clarifications") {
      onNavigateToClarifications();
    } else if (issue.action_target === "sources") {
      onNavigateToSources();
    } else if (issue.action_target === "editor" && activeBrief) {
      if (activeBrief.is_stale) {
        setSaveError("This brief is stale. Regenerate a fresh version before editing.");
        return;
      }
      setViewMode("structured");
      enterEditMode(activeBrief);
    } else if (issue.action_target === "regenerate") {
      void onGenerate({ use_ai_wording: useAiWording, force_regenerate: true });
    } else if (issue.action_target === "deliverables") {
      setViewMode("structured");
      window.setTimeout(() => {
        const el =
          typeof document !== "undefined"
            ? document.getElementById("brief-deliverables-heading")
            : null;
        el?.scrollIntoView?.({ behavior: "smooth", block: "start" });
      }, 0);
    }
  };

  if (!isBackendSynced) {
    return (
      <Card>
        <EmptyState
          title="Save project before generating a Project Brief"
          description="Save your project sources and run Extraction + Ambiguity Analysis first."
          action={
            <Button variant="primary" onClick={onNavigateToSources}>
              Go to Capture Sources
            </Button>
          }
        />
      </Card>
    );
  }

  const upstreamMissing = !analysisResult;
  const upstreamStale = isAnalysisStale;

  const enterEditMode = (brief: ProjectBrief) => {
    setSaveError(null);
    setSaveSuccess(null);
    setEditorDraft({
      overview: brief.overview,
      objectivesText: (brief.project_objectives ?? []).join("\n"),
      targetUsers: brief.target_users ?? "To be confirmed.",
      timeline: brief.timeline ?? "To be confirmed.",
      overviewNote: brief.section_notes?.project_overview ?? "",
      reviewStatus: brief.review_status,
    });
    setIsEditing(true);
  };

  const cancelEdit = () => {
    setIsEditing(false);
    setEditorDraft(null);
    setSaveError(null);
  };

  const handleSave = async () => {
    if (!activeBrief || !editorDraft) return;
    setSaveError(null);
    setSaveSuccess(null);

    if (!editorDraft.overview.trim()) {
      setSaveError("Project Overview cannot be empty. Your edits have been preserved.");
      return;
    }

    const briefId = activeBrief.brief_id ?? "brf_draft";
    const revision = activeBrief.revision ?? 1;
    const objectives = editorDraft.objectivesText
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);

    const nextSectionNotes = { ...(activeBrief.section_notes ?? {}) };
    if (editorDraft.overviewNote.trim()) {
      nextSectionNotes.project_overview = editorDraft.overviewNote.trim();
    } else {
      delete nextSectionNotes.project_overview;
    }

    try {
      const updated = await onSaveEdits(briefId, {
        expected_revision: revision,
        overview: editorDraft.overview,
        project_objectives: objectives,
        target_users: editorDraft.targetUsers,
        timeline: editorDraft.timeline,
        section_notes: nextSectionNotes,
        review_status: editorDraft.reviewStatus,
      });
      setIsEditing(false);
      setEditorDraft(null);
      setSaveSuccess(`Saved draft revision ${updated.revision ?? revision + 1}.`);
      notify({
        tone: "success",
        title: "Brief draft saved",
        message: `Updated to revision ${updated.revision ?? revision + 1} (approval state unchanged).`,
      });
    } catch (err) {
      // Preserve unsaved user input cleanly on failure!
      setSaveError(
        err instanceof Error
          ? err.message
          : "Unable to save changes. Your edits have been preserved in the editor."
      );
    }
  };

  const handleCopyBrief = async () => {
    if (!activeBrief) return;
    setCopyStatus(null);
    const text = formatBriefForClipboard(activeBrief);
    try {
      if (!navigator.clipboard || typeof navigator.clipboard.writeText !== "function") {
        throw new Error("Clipboard API unavailable in this browser.");
      }
      await navigator.clipboard.writeText(text);
      setCopyStatus({ tone: "info", text: "Project brief copied to clipboard cleanly." });
      notify({ tone: "success", title: "Copied project brief" });
    } catch (err) {
      setCopyStatus({
        tone: "error",
        text: err instanceof Error ? err.message : "Failed to copy brief to clipboard.",
      });
    }
  };

  const openEvidenceForIds = (evidenceIds: string[]) => {
    if (!activeBrief) return;
    const links = activeBrief.evidence_links ?? [];
    const matched = links.filter((link) => evidenceIds.includes(link.evidence_id));
    setInspectedEvidence(matched);
  };

  return (
    <div className="space-y-5">
      {/* Header Card */}
      <Card className="space-y-4">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <FileCheck2 className="h-4 w-4 text-[var(--cf-primary)]" aria-hidden="true" />
              <h2 className="text-base font-semibold text-[var(--cf-text-primary)]">
                Project Brief — {projectTitle || "Project"}
              </h2>
              {activeBrief && (
                <>
                  <Badge tone={activeBrief.is_stale ? "error" : "warning"}>
                    {activeBrief.is_stale ? "Stale draft" : "Draft — Pending Review"}
                  </Badge>
                  <Badge tone="neutral">
                    v{activeBrief.version ?? 1} · Rev {activeBrief.revision ?? 1}
                  </Badge>
                  <Badge tone={activeBrief.approval_state === "approved" ? "success" : "neutral"}>
                    Approval: {formatApprovalState(activeBrief.approval_state)}
                  </Badge>
                </>
              )}
            </div>
            <p className="cf-prose-width text-xs text-[var(--cf-text-secondary)]">
              Compiled from your verified requirements, clarifications, and working drafts.
              Requirements remain unapproved until explicit client sign-off is recorded.
            </p>
            {activeBrief?.generated_at && (
              <p className="text-xs text-[var(--cf-text-muted)]">
                Generated {formatTimestamp(activeBrief.generated_at)}
                {activeBrief.updated_at
                  ? ` · Updated ${formatTimestamp(activeBrief.updated_at)}`
                  : ""}
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-1.5 rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] px-2.5 py-1.5 text-xs text-[var(--cf-text-secondary)]">
              <input
                type="checkbox"
                checked={useAiWording}
                onChange={(e) => setUseAiWording(e.target.checked)}
              />
              <Sparkles className="h-3.5 w-3.5 text-[var(--cf-primary)]" aria-hidden="true" />
              <span>AI wording polish</span>
            </label>

            <Button
              variant="primary"
              size="sm"
              isLoading={isGenerating}
              disabled={isGenerating || upstreamMissing || upstreamStale}
              onClick={() =>
                void onGenerate({
                  use_ai_wording: useAiWording,
                  force_regenerate: Boolean(activeBrief),
                })
              }
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{activeBrief ? "Regenerate Brief" : "Generate Project Brief"}</span>
            </Button>

            {activeBrief && (
              <>
                {!isEditing && (
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={Boolean(activeBrief.is_stale) || isGenerating}
                    onClick={() => enterEditMode(activeBrief)}
                  >
                    <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Edit Brief</span>
                  </Button>
                )}
                <Button variant="outline" size="sm" onClick={() => void handleCopyBrief()}>
                  <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Copy Brief</span>
                </Button>
                <Button variant="outline" size="sm" onClick={() => void handleCopyMarkdown()}>
                  <FileText className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Copy Markdown</span>
                </Button>
                <Button variant="outline" size="sm" onClick={handleDownloadMarkdown}>
                  <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Download .md</span>
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    setViewMode((prev) => (prev === "structured" ? "markdown" : "structured"))
                  }
                >
                  <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{viewMode === "structured" ? "Markdown Preview" : "Structured View"}</span>
                </Button>
              </>
            )}
          </div>
        </div>

        {/* Version switcher if multiple saved versions exist */}
        {briefList && briefList.items.length > 1 && onSelectVersion && (
          <div className="flex flex-wrap items-center gap-2 border-t border-[var(--cf-border)] pt-3 text-xs">
            <span className="font-medium text-[var(--cf-text-secondary)]">Saved versions:</span>
            {briefList.items.map((item) => (
              <Button
                key={item.brief_id ?? item.version}
                variant={item.brief_id === activeBrief?.brief_id ? "primary" : "outline"}
                size="sm"
                onClick={() => item.brief_id && onSelectVersion(item.brief_id)}
              >
                v{item.version ?? 1} (Rev {item.revision ?? 1})
              </Button>
            ))}
          </div>
        )}

        {error && <ErrorState title="Brief generation error" message={error} />}

        {saveSuccess && (
          <div
            role="status"
            className="rounded border border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] px-3 py-2 text-xs text-[var(--cf-info-text)]"
          >
            {saveSuccess}
          </div>
        )}

        {copyStatus && (
          <div
            role={copyStatus.tone === "error" ? "alert" : "status"}
            className={`rounded border px-3 py-2 text-xs ${
              copyStatus.tone === "error"
                ? "border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)] text-[var(--cf-danger-text)]"
                : "border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] text-[var(--cf-info-text)]"
            }`}
          >
            {copyStatus.text}
          </div>
        )}

        {activeBrief?.is_stale && (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--cf-radius-md)] border border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] p-3 text-xs text-[var(--cf-warning-text)]"
          >
            <div className="flex items-start gap-2">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <p>
                <strong>Stale Project Brief:</strong>{" "}
                {activeBrief.stale_reason ||
                  "Sources or reviewed clarifications changed after generation. Regenerate to refresh."}
              </p>
            </div>
            {!upstreamStale && !upstreamMissing && (
              <Button
                variant="outline"
                size="sm"
                isLoading={isGenerating}
                disabled={isGenerating}
                onClick={() =>
                  void onGenerate({ use_ai_wording: useAiWording, force_regenerate: true })
                }
              >
                Regenerate Fresh Version
              </Button>
            )}
          </div>
        )}
      </Card>

      {isLoading && (
        <Card>
          <LoadingIndicator label="Loading saved project brief…" />
        </Card>
      )}

      {!isLoading && !activeBrief && (
        <Card>
          <EmptyState
            title={
              upstreamMissing
                ? "Complete Extraction & Ambiguity Analysis first"
                : "No project brief generated yet"
            }
            description={
              upstreamMissing
                ? "Run Engine 1 (Extract) and Engine 2 (Ambiguity Analysis) before composing a draft brief. You do NOT need to finish all clarifications first."
                : "Generate a draft brief now even if clarification questions are still open; unresolved items stay clearly marked 'To be confirmed'."
            }
            action={
              !upstreamMissing && !upstreamStale ? (
                <Button
                  variant="primary"
                  disabled={isGenerating}
                  isLoading={isGenerating}
                  onClick={() => void onGenerate({ use_ai_wording: useAiWording })}
                >
                  Generate Project Brief
                </Button>
              ) : undefined
            }
          />
        </Card>
      )}

      {activeBrief && (
        <div className="space-y-4">
          {(activeBrief.regeneration_notices ?? []).length > 0 && (
            <div
              role="status"
              className="rounded-[var(--cf-radius-md)] border border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] p-3 text-xs text-[var(--cf-info-text)]"
            >
              <p className="font-semibold">Regeneration &amp; Manual Edit Preservation</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-4">
                {(activeBrief.regeneration_notices ?? []).map((notice, idx) => (
                  <li key={idx}>{notice}</li>
                ))}
              </ul>
            </div>
          )}

          <BriefQualityCard brief={activeBrief} onAction={handleQualityAction} />

          {briefList && briefList.items.length > 1 && onCompareVersions && (
            <BriefVersionComparePanel
              versions={briefList.items}
              comparison={comparison}
              isComparing={isComparing}
              compareError={compareError}
              onCompare={onCompareVersions}
              onClearComparison={onClearComparison ?? (() => {})}
            />
          )}

          {/* Structured Brief Editor Mode */}
          {isEditing && editorDraft && (
            <Card className="space-y-4 border-2 border-[var(--cf-primary)]/40">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold text-[var(--cf-text-primary)]">
                    Edit Permitted Brief Narrative (Rev {activeBrief.revision ?? 1})
                  </h3>
                  <p className="text-xs text-[var(--cf-text-secondary)]">
                    Narrative fields are editable. Protected scope records, deliverables checklist,
                    evidence links, exclusions, and approval status cannot be altered here.
                  </p>
                </div>
                <Badge tone="warning">
                  Approval remains {formatApprovalState(activeBrief.approval_state)}
                </Badge>
              </div>

              {saveError && (
                <div
                  role="alert"
                  className="rounded border border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)] px-3 py-2 text-xs text-[var(--cf-danger-text)]"
                >
                  {saveError}
                </div>
              )}

              <div className="space-y-3">
                <div>
                  <label
                    htmlFor="brief-overview-editor"
                    className="mb-1 block text-xs font-medium text-[var(--cf-text-primary)]"
                  >
                    Project Overview
                  </label>
                  <textarea
                    id="brief-overview-editor"
                    rows={3}
                    value={editorDraft.overview}
                    onChange={(e) =>
                      setEditorDraft((prev) =>
                        prev ? { ...prev, overview: e.target.value } : prev
                      )
                    }
                    className="w-full rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface)] px-3 py-2 text-sm text-[var(--cf-text-primary)]"
                  />
                </div>

                <div>
                  <label
                    htmlFor="brief-objectives-editor"
                    className="mb-1 block text-xs font-medium text-[var(--cf-text-primary)]"
                  >
                    Project Objectives (one per line)
                  </label>
                  <textarea
                    id="brief-objectives-editor"
                    rows={3}
                    value={editorDraft.objectivesText}
                    onChange={(e) =>
                      setEditorDraft((prev) =>
                        prev ? { ...prev, objectivesText: e.target.value } : prev
                      )
                    }
                    className="w-full rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface)] px-3 py-2 text-sm text-[var(--cf-text-primary)]"
                  />
                </div>

                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="brief-users-editor"
                      className="mb-1 block text-xs font-medium text-[var(--cf-text-primary)]"
                    >
                      Target Users
                    </label>
                    <input
                      id="brief-users-editor"
                      type="text"
                      value={editorDraft.targetUsers}
                      onChange={(e) =>
                        setEditorDraft((prev) =>
                          prev ? { ...prev, targetUsers: e.target.value } : prev
                        )
                      }
                      className="w-full rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface)] px-3 py-1.5 text-sm text-[var(--cf-text-primary)]"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="brief-timeline-editor"
                      className="mb-1 block text-xs font-medium text-[var(--cf-text-primary)]"
                    >
                      Timeline Statement
                    </label>
                    <input
                      id="brief-timeline-editor"
                      type="text"
                      value={editorDraft.timeline}
                      onChange={(e) =>
                        setEditorDraft((prev) =>
                          prev ? { ...prev, timeline: e.target.value } : prev
                        )
                      }
                      className="w-full rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface)] px-3 py-1.5 text-sm text-[var(--cf-text-primary)]"
                    />
                  </div>
                </div>

                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="brief-notes-editor"
                      className="mb-1 block text-xs font-medium text-[var(--cf-text-primary)]"
                    >
                      Overview Review Note
                    </label>
                    <input
                      id="brief-notes-editor"
                      type="text"
                      value={editorDraft.overviewNote}
                      onChange={(e) =>
                        setEditorDraft((prev) =>
                          prev ? { ...prev, overviewNote: e.target.value } : prev
                        )
                      }
                      placeholder="Internal note preserved across regenerations"
                      className="w-full rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface)] px-3 py-1.5 text-sm text-[var(--cf-text-primary)]"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="brief-review-status-select"
                      className="mb-1 block text-xs font-medium text-[var(--cf-text-primary)]"
                    >
                      Internal Review Status
                    </label>
                    <select
                      id="brief-review-status-select"
                      value={editorDraft.reviewStatus}
                      onChange={(e) =>
                        setEditorDraft((prev) =>
                          prev ? { ...prev, reviewStatus: e.target.value as ReviewStatus } : prev
                        )
                      }
                      className="w-full rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface)] px-3 py-1.5 text-sm text-[var(--cf-text-primary)]"
                    >
                      <option value="pending_review">Pending review</option>
                      <option value="reviewed">Reviewed internally (unapproved draft)</option>
                      <option value="needs_correction">Needs correction</option>
                    </select>
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap justify-end gap-2">
                <Button variant="outline" size="sm" disabled={isSaving} onClick={cancelEdit}>
                  Cancel
                </Button>
                <Button
                  variant="primary"
                  size="sm"
                  isLoading={isSaving}
                  disabled={isSaving}
                  onClick={() => void handleSave()}
                >
                  <Save className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Save Changes</span>
                </Button>
              </div>
            </Card>
          )}

          {viewMode === "markdown" ? (
            <Card className="space-y-3" aria-labelledby="brief-markdown-preview-heading">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3
                  id="brief-markdown-preview-heading"
                  className="text-sm font-semibold text-[var(--cf-text-primary)]"
                >
                  Export-Ready Markdown Preview
                </h3>
                <div className="flex items-center gap-2">
                  <Button variant="outline" size="sm" onClick={() => void handleCopyMarkdown()}>
                    <FileText className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Copy Markdown</span>
                  </Button>
                  <Button variant="outline" size="sm" onClick={handleDownloadMarkdown}>
                    <Download className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Download .md</span>
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => setViewMode("structured")}>
                    Back to Structured View
                  </Button>
                </div>
              </div>
              <pre className="max-h-[36rem] overflow-auto whitespace-pre-wrap rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 p-3 font-mono text-xs text-[var(--cf-text-primary)]">
                {renderBriefAsMarkdown(activeBrief)}
              </pre>
            </Card>
          ) : (
            <>
              {/* Overview, Objectives, Target Users & Timeline */}
              <CollapsibleSection
                id="brief-overview"
                title="Project Overview, Objectives & Timeline"
                badge={
                  activeBrief.ai_wording_used ? (
                    <Badge tone="neutral">AI wording polish ({activeBrief.wording_provider})</Badge>
                  ) : (
                    <Badge tone="neutral">Deterministic composition</Badge>
                  )
                }
              >
                <div className="space-y-3 text-xs text-[var(--cf-text-secondary)]">
                  <p className="cf-prose-width text-sm leading-relaxed text-[var(--cf-text-primary)]">
                    {activeBrief.overview || "To be confirmed."}
                  </p>
                  {activeBrief.section_notes?.project_overview && (
                    <p className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/40 px-3 py-1.5 text-xs">
                      <strong>Saved review note:</strong>{" "}
                      {activeBrief.section_notes.project_overview}
                    </p>
                  )}
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div>
                      <p className="font-semibold text-[var(--cf-text-primary)]">
                        Project Objectives
                      </p>
                      {(activeBrief.project_objectives ?? []).length > 0 ? (
                        <ul className="mt-1 list-disc space-y-0.5 pl-4">
                          {(activeBrief.project_objectives ?? []).map((obj) => (
                            <li key={obj}>{obj}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="mt-1 text-[var(--cf-text-muted)]">To be confirmed.</p>
                      )}
                    </div>
                    <div className="space-y-2">
                      <div>
                        <p className="flex items-center gap-1 font-semibold text-[var(--cf-text-primary)]">
                          <Users className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Target Users</span>
                        </p>
                        <p className="mt-0.5">{activeBrief.target_users || "To be confirmed."}</p>
                      </div>
                      <div>
                        <p className="flex items-center gap-1 font-semibold text-[var(--cf-text-primary)]">
                          <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Timeline &amp; Deadlines</span>
                        </p>
                        <p className="mt-0.5">{activeBrief.timeline || "To be confirmed."}</p>
                      </div>
                    </div>
                  </div>
                </div>
              </CollapsibleSection>

              {/* Deliverables Checklist: Strict Confirmed-Only vs Preliminary */}
              <CollapsibleSection
                id="brief-deliverables"
                title="Deliverables Checklist (Client-Approved vs Preliminary)"
                badge={
                  <Badge
                    tone={activeBrief.confirmed_deliverables.length > 0 ? "success" : "warning"}
                  >
                    {activeBrief.confirmed_deliverables.length} client-approved ·{" "}
                    {(activeBrief.preliminary_deliverables ?? []).length} awaiting approval
                  </Badge>
                }
              >
                <div className="grid gap-4 lg:grid-cols-2">
                  <div className="space-y-2">
                    <h4 className="text-xs font-semibold uppercase tracking-wide text-[var(--cf-text-muted)]">
                      Client-Approved Deliverables ({activeBrief.confirmed_deliverables.length})
                    </h4>
                    {activeBrief.confirmed_deliverables.length === 0 ? (
                      <p className="rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 p-3 text-xs text-[var(--cf-text-secondary)]">
                        No client-approved deliverables yet. Clear requirements remain awaiting
                        explicit client approval.
                      </p>
                    ) : (
                      <ul className="space-y-2">
                        {activeBrief.confirmed_deliverables.map((item: DeliverableItem) => (
                          <li
                            key={item.requirement_id}
                            className="rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] p-3 text-xs"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-1">
                              <span className="flex items-center gap-1.5 font-semibold text-[var(--cf-text-primary)]">
                                <CheckCircle2
                                  className="h-3.5 w-3.5 text-[var(--cf-success)]"
                                  aria-hidden="true"
                                />
                                {item.title}
                              </span>
                              <Badge tone="success">Approved deliverable</Badge>
                            </div>
                            <p className="mt-1 text-[var(--cf-text-secondary)]">
                              {item.description}
                            </p>
                            {(item.evidence_ids ?? []).length > 0 && (
                              <button
                                type="button"
                                onClick={() => openEvidenceForIds(item.evidence_ids ?? [])}
                                className="mt-1 text-[11px] font-medium text-[var(--cf-primary)] underline"
                              >
                                Inspect evidence ({item.evidence_ids?.length})
                              </button>
                            )}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  <div className="space-y-2">
                    <h4 className="text-xs font-semibold uppercase tracking-wide text-[var(--cf-text-muted)]">
                      Preliminary Deliverables — Awaiting Approval (
                      {(activeBrief.preliminary_deliverables ?? []).length})
                    </h4>
                    {(activeBrief.preliminary_deliverables ?? []).length === 0 ? (
                      <p className="text-xs text-[var(--cf-text-muted)]">
                        No unapproved supported deliverables listed.
                      </p>
                    ) : (
                      <ul className="space-y-2">
                        {(activeBrief.preliminary_deliverables ?? []).map(
                          (item: DeliverableItem) => (
                            <li
                              key={item.requirement_id}
                              className="rounded-[var(--cf-radius-md)] border border-[var(--cf-warning-border)]/50 bg-[var(--cf-warning-bg)]/30 p-3 text-xs"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-1">
                                <span className="font-semibold text-[var(--cf-text-primary)]">
                                  {item.title}
                                </span>
                                <Badge tone="warning">
                                  {formatApprovalState(item.approval_state)} · Verification pending
                                </Badge>
                              </div>
                              <p className="mt-1 text-[var(--cf-text-secondary)]">
                                {item.description}
                              </p>
                              <p className="mt-1 text-[11px] text-[var(--cf-text-muted)]">
                                {item.provenance_note}
                              </p>
                              {(item.evidence_ids ?? []).length > 0 && (
                                <button
                                  type="button"
                                  onClick={() => openEvidenceForIds(item.evidence_ids ?? [])}
                                  className="mt-1 text-[11px] font-medium text-[var(--cf-primary)] underline"
                                >
                                  Inspect evidence ({item.evidence_ids?.length})
                                </button>
                              )}
                            </li>
                          )
                        )}
                      </ul>
                    )}
                  </div>
                </div>
              </CollapsibleSection>

              {/* Requirements & Pending Scope */}
              <CollapsibleSection
                id="brief-requirements"
                title="Supported Requirements, Constraints & Pending Scope"
                badge={
                  <Badge tone="neutral">
                    {(activeBrief.functional_requirements ?? []).length} functional ·{" "}
                    {(activeBrief.non_functional_requirements ?? []).length} quality ·{" "}
                    {(activeBrief.pending_scope ?? []).length} pending
                  </Badge>
                }
              >
                <div className="space-y-3 text-xs">
                  {(activeBrief.functional_requirements ?? []).length > 0 && (
                    <div>
                      <h4 className="mb-1.5 font-semibold text-[var(--cf-text-primary)]">
                        Functional Requirements
                      </h4>
                      <ul className="space-y-1.5">
                        {(activeBrief.functional_requirements ?? []).map((r) => (
                          <li
                            key={r.requirement_id}
                            className="flex flex-wrap items-start justify-between gap-2 rounded border border-[var(--cf-border)] p-2.5"
                          >
                            <div>
                              <span className="font-semibold text-[var(--cf-text-primary)]">
                                {r.title}:
                              </span>{" "}
                              <span className="text-[var(--cf-text-secondary)]">
                                {r.description}
                              </span>
                            </div>
                            <div className="flex flex-wrap items-center gap-1.5">
                              <Badge tone="neutral">{formatApprovalState(r.approval_state)}</Badge>
                              {r.evidence_ids.length > 0 && (
                                <Button
                                  variant="outline"
                                  size="sm"
                                  onClick={() => openEvidenceForIds(r.evidence_ids)}
                                >
                                  <FolderSearch className="h-3 w-3" aria-hidden="true" />
                                  <span>Evidence</span>
                                </Button>
                              )}
                            </div>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {(activeBrief.non_functional_requirements ?? []).length > 0 && (
                    <div>
                      <h4 className="mb-1.5 font-semibold text-[var(--cf-text-primary)]">
                        Non-Functional &amp; Quality Requirements
                      </h4>
                      <ul className="space-y-1.5">
                        {(activeBrief.non_functional_requirements ?? []).map((r) => (
                          <li
                            key={r.requirement_id}
                            className="flex flex-wrap items-start justify-between gap-2 rounded border border-[var(--cf-border)] p-2.5"
                          >
                            <div>
                              <span className="font-semibold text-[var(--cf-text-primary)]">
                                {r.title}:
                              </span>{" "}
                              <span className="text-[var(--cf-text-secondary)]">
                                {r.description}
                              </span>
                            </div>
                            <div className="flex flex-wrap items-center gap-1.5">
                              <Badge tone="neutral">{formatApprovalState(r.approval_state)}</Badge>
                              {r.evidence_ids.length > 0 && (
                                <Button
                                  variant="outline"
                                  size="sm"
                                  onClick={() => openEvidenceForIds(r.evidence_ids)}
                                >
                                  <FolderSearch className="h-3 w-3" aria-hidden="true" />
                                  <span>Evidence</span>
                                </Button>
                              )}
                            </div>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {(activeBrief.technical_constraints ?? []).length > 0 && (
                    <div>
                      <h4 className="mb-1.5 font-semibold text-[var(--cf-text-primary)]">
                        Non-Functional &amp; Technical / Budget Constraints
                      </h4>
                      <ul className="list-disc space-y-1 pl-4 text-[var(--cf-text-secondary)]">
                        {(activeBrief.technical_constraints ?? []).map((c) => (
                          <li key={c.constraint_id}>
                            <span className="font-medium text-[var(--cf-text-primary)]">
                              [{c.constraint_type}]
                            </span>{" "}
                            {c.statement}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {(activeBrief.pending_scope ?? []).length > 0 && (
                    <div>
                      <h4 className="mb-1.5 font-semibold text-[var(--cf-warning-text)]">
                        Unclear / Pending Verification Items
                      </h4>
                      <ul className="space-y-1">
                        {(activeBrief.pending_scope ?? []).map((r) => (
                          <li
                            key={r.requirement_id}
                            className="rounded border border-[var(--cf-warning-border)]/40 bg-[var(--cf-warning-bg)]/20 p-2"
                          >
                            <span className="font-semibold text-[var(--cf-text-primary)]">
                              {r.title}:
                            </span>{" "}
                            <span className="text-[var(--cf-text-secondary)]">{r.description}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              </CollapsibleSection>

              {/* Responsibilities & Exclusions */}
              <div className="grid gap-4 lg:grid-cols-2">
                <CollapsibleSection
                  id="brief-responsibilities"
                  title="Responsibilities (Client vs Developer)"
                >
                  <div className="space-y-3 text-xs">
                    <div>
                      <h4 className="font-semibold text-[var(--cf-text-primary)]">
                        Client Responsibilities
                      </h4>
                      {(activeBrief.client_responsibilities ?? []).length > 0 ? (
                        <ul className="mt-1 list-disc space-y-1 pl-4 text-[var(--cf-text-secondary)]">
                          {(activeBrief.client_responsibilities ?? []).map((r) => (
                            <li key={r.item_id}>{r.statement}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="mt-1 text-[var(--cf-text-muted)]">
                          No explicit client obligations listed.
                        </p>
                      )}
                    </div>

                    <div>
                      <h4 className="font-semibold text-[var(--cf-text-primary)]">
                        Developer Responsibilities
                      </h4>
                      {(activeBrief.developer_responsibilities ?? []).length > 0 ? (
                        <ul className="mt-1 list-disc space-y-1 pl-4 text-[var(--cf-text-secondary)]">
                          {(activeBrief.developer_responsibilities ?? []).map((r) => (
                            <li key={r.item_id}>{r.statement}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="mt-1 text-[var(--cf-text-muted)]">
                          Implementation tasks follow confirmed positive deliverables.
                        </p>
                      )}
                    </div>

                    {(activeBrief.unassigned_responsibilities ?? []).length > 0 && (
                      <div>
                        <h4 className="font-semibold text-[var(--cf-warning-text)]">
                          Ownership To Be Confirmed
                        </h4>
                        <ul className="mt-1 list-disc space-y-1 pl-4 text-[var(--cf-text-secondary)]">
                          {(activeBrief.unassigned_responsibilities ?? []).map((r) => (
                            <li key={r.item_id}>{r.statement}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                </CollapsibleSection>

                <CollapsibleSection
                  id="brief-exclusions-tentative"
                  title="Explicit Exclusions & Tentative Future Scope"
                >
                  <div className="space-y-3 text-xs">
                    <div>
                      <h4 className="flex items-center gap-1 font-semibold text-[var(--cf-danger-text)]">
                        <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>
                          Excluded Scope ({(activeBrief.explicit_exclusions ?? []).length})
                        </span>
                      </h4>
                      {(activeBrief.explicit_exclusions ?? []).length > 0 ? (
                        <ul className="mt-1 list-disc space-y-1 pl-4 text-[var(--cf-text-secondary)]">
                          {(activeBrief.explicit_exclusions ?? []).map((ex) => (
                            <li key={ex.requirement_id}>
                              <strong>{ex.title}:</strong> {ex.description}
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <p className="mt-1 text-[var(--cf-text-muted)]">
                          No explicit exclusions documented.
                        </p>
                      )}
                    </div>

                    <div>
                      <h4 className="font-semibold text-[var(--cf-text-primary)]">
                        Tentative / Future Ideas (
                        {(activeBrief.tentative_future_scope ?? []).length})
                      </h4>
                      {(activeBrief.tentative_future_scope ?? []).length > 0 ? (
                        <ul className="mt-1 list-disc space-y-1 pl-4 text-[var(--cf-text-secondary)]">
                          {(activeBrief.tentative_future_scope ?? []).map((t) => (
                            <li key={t.requirement_id}>
                              <strong>{t.title}:</strong> {t.description} (Tentative — not approved)
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <p className="mt-1 text-[var(--cf-text-muted)]">
                          No tentative items recorded.
                        </p>
                      )}
                    </div>
                  </div>
                </CollapsibleSection>
              </div>

              {/* Pending Decisions, Conflicts & Developer Proposals */}
              <CollapsibleSection
                id="brief-pending-decisions"
                title="Pending Decisions, Conflicts & Developer Proposals"
                badge={
                  <Badge tone="warning">
                    {(activeBrief.unresolved_decisions ?? []).length} pending decision(s)
                  </Badge>
                }
              >
                <div className="space-y-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-[var(--cf-text-secondary)]">
                      Unresolved items remain open even after generating this draft.
                    </p>
                    <Button variant="outline" size="sm" onClick={onNavigateToClarifications}>
                      <MessageSquareMore className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Open Clarifications</span>
                    </Button>
                  </div>

                  {(activeBrief.unresolved_decisions ?? []).length > 0 && (
                    <ul className="space-y-2">
                      {(activeBrief.unresolved_decisions ?? []).map((d) => (
                        <li
                          key={`${d.issue_id}-${d.related_question_id ?? "none"}`}
                          className="rounded border border-[var(--cf-border)] p-2.5"
                        >
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge tone={d.priority === "blocking" ? "error" : "warning"}>
                              {d.priority}
                            </Badge>
                            <span className="font-semibold text-[var(--cf-text-primary)]">
                              {d.title}
                            </span>
                            <Badge tone="neutral">{d.decision_status}</Badge>
                          </div>
                          <p className="mt-1 text-[var(--cf-text-secondary)]">{d.reason}</p>
                          <p className="mt-0.5 text-[11px] text-[var(--cf-text-muted)]">
                            Owner: {formatDecisionOwner(d.decision_owner)} · Approval:{" "}
                            {formatApprovalState(d.approval_state)}
                          </p>
                        </li>
                      ))}
                    </ul>
                  )}

                  {(activeBrief.conflicts ?? []).length > 0 && (
                    <div className="rounded border border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)]/40 p-3">
                      <h4 className="flex items-center gap-1 font-semibold text-[var(--cf-danger-text)]">
                        <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Conflicts Requiring Review</span>
                      </h4>
                      <ul className="mt-1 list-disc space-y-1 pl-4 text-[var(--cf-text-primary)]">
                        {(activeBrief.conflicts ?? []).map((c) => (
                          <li key={c.conflict_id}>
                            <strong>{c.title}:</strong> {c.description}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {(activeBrief.assumptions_and_proposals ?? []).length > 0 && (
                    <div>
                      <h4 className="font-semibold text-[var(--cf-text-primary)]">
                        Developer Proposals &amp; Unapproved Assumptions
                      </h4>
                      <ul className="mt-1 space-y-1">
                        {(activeBrief.assumptions_and_proposals ?? []).map((p) => (
                          <li
                            key={p.proposal_id}
                            className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 p-2"
                          >
                            <strong>{p.title}:</strong> {p.proposed_value} (
                            {formatApprovalState(p.approval_state)})
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              </CollapsibleSection>

              {/* Applied Revision Audit Trail */}
              {(activeBrief.revision_history ?? []).length > 0 && (
                <CollapsibleSection
                  id="brief-revisions"
                  title="Brief Revision History"
                  defaultOpen={false}
                  badge={
                    <Badge tone="neutral">
                      {(activeBrief.revision_history ?? []).length} entry
                      {(activeBrief.revision_history ?? []).length === 1 ? "" : " entries"}
                    </Badge>
                  }
                >
                  <ul className="space-y-2 text-xs">
                    {(activeBrief.revision_history ?? []).map((rev) => (
                      <li
                        key={`${rev.version}-${rev.revision}-${rev.created_at}`}
                        className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 p-2.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold text-[var(--cf-text-primary)]">
                            v{rev.version} · Rev {rev.revision} ({rev.event_type.replace(/_/g, " ")}
                            )
                          </span>
                          <span className="text-[11px] text-[var(--cf-text-muted)]">
                            {formatTimestamp(rev.created_at)} · By {rev.edited_by}
                          </span>
                        </div>
                        {rev.note && (
                          <p className="mt-1 text-[var(--cf-text-secondary)]">{rev.note}</p>
                        )}
                      </li>
                    ))}
                  </ul>
                </CollapsibleSection>
              )}

              {/* Evidence Inspection Panel (when user clicks Inspect Evidence) */}
              {inspectedEvidence.length > 0 && (
                <Card className="space-y-2 border border-[var(--cf-primary)]/40">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--cf-text-primary)]">
                      Linked Source Evidence ({inspectedEvidence.length})
                    </h3>
                    <Button variant="outline" size="sm" onClick={() => setInspectedEvidence([])}>
                      Close Evidence View
                    </Button>
                  </div>
                  <ul className="space-y-2 text-xs">
                    {inspectedEvidence.map((ev) => (
                      <li
                        key={ev.evidence_id}
                        className="rounded border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 p-2.5"
                      >
                        <p className="font-semibold text-[var(--cf-text-primary)]">
                          {ev.source_title || formatSourceType(ev.source_type)} (
                          {formatSourceType(ev.source_type)}) ·{" "}
                          {formatConfirmationState(ev.client_confirmation)}
                        </p>
                        <blockquote className="mt-1 border-l-2 border-[var(--cf-primary)] pl-2 italic text-[var(--cf-text-secondary)]">
                          &ldquo;{ev.quoted_text}&rdquo;
                        </blockquote>
                      </li>
                    ))}
                  </ul>
                </Card>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
