import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  Edit3,
  GitPullRequest,
  Info,
  MessageSquarePlus,
  RefreshCw,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Badge } from "../../shared/components/Badge";
import { Button } from "../../shared/components/Button";
import { Card } from "../../shared/components/Card";
import { EmptyState, ErrorState, LoadingIndicator } from "../../shared/components/Feedback";
import {
  formatApprovalState,
  formatConfirmationState,
  formatDecisionOwner,
  formatDecisionStatus,
  formatSourceType,
} from "../../shared/utils/formatters";
import type {
  AmbiguityAnalysisResult,
  ClarificationQuestion,
  ClarificationQuestionUpdateRequest,
  ClarificationResponse,
  ClarificationResponseCreateRequest,
  ClarificationRunResult,
  DecisionDispositionOption,
  DecisionRecord,
  ExtractionEvidenceItem,
  PriorityLevel,
  ProposalReviewRequest,
  QuestionGroup,
  QuestionStatus,
  ReconciliationProposalsListResponse,
  SourceType,
} from "../../types/contracts";
import { EvidenceListView } from "../extraction/EvidenceViewer";
import type { IntakeSourceRecord } from "../project-intake/types";
import { copyQuestionsText, formatQuestionsForClipboard } from "./copyQuestions";
import { ReconciliationPanel } from "./ReconciliationPanel";

export type ClarificationFilter =
  "all" | "blocking" | "important" | "preference" | "pending" | "deferred" | "answered";

interface CardDraftState {
  decisionOption?: DecisionDispositionOption;
  responseText: string;
  explanatoryNote: string;
  proposalText: string;
  responseSourceType: SourceType;
  cardError: string | null;
  cardSuccess: string | null;
}

const PRIORITY_LABELS: Record<
  PriorityLevel,
  { label: string; tone: "error" | "warning" | "neutral" }
> = {
  blocking: { label: "Blocking", tone: "error" },
  important: { label: "Important", tone: "warning" },
  preference: { label: "Preference", tone: "neutral" },
};

const GROUP_LABELS: Record<QuestionGroup, string> = {
  project_scope: "Project Scope",
  design_preferences: "Design Preferences",
  technical_decisions: "Technical Decisions",
  content_and_responsibilities: "Content & Responsibilities",
  timeline: "Timeline",
  integrations: "Integrations",
  conflicting_requirements: "Conflicting Requirements",
  other: "Other",
};

const STATUS_DISPLAY: Record<QuestionStatus, { label: string; tone: "neutral" | "warning" }> = {
  pending: { label: "Unanswered", tone: "warning" },
  answered: { label: "Response recorded", tone: "neutral" },
  deferred: { label: "Deferred", tone: "neutral" },
  resolved: { label: "Resolved", tone: "neutral" },
  not_required: { label: "Not required (proposed)", tone: "warning" },
};

const OWNERSHIP_OPTIONS: {
  value: DecisionDispositionOption;
  label: string;
  description: string;
}[] = [
  {
    value: "client_specifies",
    label: "Client Will Specify",
    description: "The client will make or provide this decision.",
  },
  {
    value: "developer_proposes",
    label: "Developer Will Recommend",
    description: "The developer will propose an option for client approval.",
  },
  {
    value: "decide_later",
    label: "Decide Later",
    description: "This remains unresolved for now.",
  },
  {
    value: "not_required",
    label: "Not Required",
    description:
      "This is proposed as unnecessary for the project scope and may require client confirmation.",
  },
];

function formatDefaultDraft(
  q: ClarificationQuestion,
  decision: DecisionRecord | undefined
): CardDraftState {
  const existingOpt = (q.selected_decision_option ?? decision?.selected_option) as
    DecisionDispositionOption | undefined;
  return {
    decisionOption:
      existingOpt &&
      ["client_specifies", "developer_proposes", "decide_later", "not_required"].includes(
        existingOpt
      )
        ? existingOpt
        : undefined,
    responseText: "",
    explanatoryNote: "",
    proposalText: q.proposal_text ?? decision?.proposed_solution ?? "",
    responseSourceType: "written_message",
    cardError: null,
    cardSuccess: null,
  };
}

interface ClarificationWorkspacePanelProps {
  projectId?: string;
  resetKey?: string | number;
  projectTitle: string;
  isBackendSynced: boolean;
  sources: IntakeSourceRecord[];
  analysisResult: AmbiguityAnalysisResult | null;
  isAnalysisStale: boolean;
  runResult: ClarificationRunResult | null;
  isGenerating: boolean;
  savingQuestionIds: Record<string, boolean>;
  error: string | null;
  reconcileError?: string | null;
  isStale: boolean;
  onGenerate: (options?: {
    max_questions?: number;
    force_regenerate?: boolean;
  }) => Promise<unknown>;
  onUpdateQuestion: (
    questionId: string,
    payload: ClarificationQuestionUpdateRequest
  ) => Promise<unknown>;
  onSubmitResponse: (
    questionId: string,
    payload: ClarificationResponseCreateRequest
  ) => Promise<unknown>;
  onNavigateToSources: () => void;
  onNavigateToAmbiguity: () => void;
  reconcileState?: ReconciliationProposalsListResponse | null;
  reconcilingIds?: Record<string, boolean>;
  reviewingIds?: Record<string, boolean>;
  onReconcileQuestion?: (questionId: string) => Promise<unknown>;
  onReviewProposal?: (proposalId: string, payload: ProposalReviewRequest) => Promise<unknown>;
}

export function ClarificationWorkspacePanel({
  projectId,
  resetKey,
  projectTitle,
  isBackendSynced,
  sources,
  analysisResult,
  isAnalysisStale,
  runResult,
  isGenerating,
  savingQuestionIds,
  error,
  reconcileError = null,
  isStale,
  onGenerate,
  onUpdateQuestion,
  onSubmitResponse,
  onNavigateToSources,
  onNavigateToAmbiguity,
  reconcileState = null,
  reconcilingIds = {},
  reviewingIds = {},
  onReconcileQuestion,
  onReviewProposal,
}: ClarificationWorkspacePanelProps) {
  const [filter, setFilter] = useState<ClarificationFilter>("all");
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});
  const [selectedIds, setSelectedIds] = useState<Record<string, boolean>>({});
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingText, setEditingText] = useState("");
  const [draftsById, setDraftsById] = useState<Record<string, CardDraftState>>({});
  const [copyFeedback, setCopyFeedback] = useState<{
    tone: "success" | "error";
    message: string;
  } | null>(null);
  const prevProjectIdRef = useRef<string | undefined>(projectId);
  const prevResetKeyRef = useRef<string | number | undefined>(resetKey);
  const prevRunIdRef = useRef<string | undefined>(runResult?.clarification_run_id);

  useEffect(() => {
    if (prevProjectIdRef.current !== projectId || prevResetKeyRef.current !== resetKey) {
      prevProjectIdRef.current = projectId;
      prevResetKeyRef.current = resetKey;
      prevRunIdRef.current = runResult?.clarification_run_id;
      setFilter("all");
      setExpandedIds({});
      setSelectedIds({});
      setEditingId(null);
      setEditingText("");
      setDraftsById({});
      setCopyFeedback(null);
    }
  }, [projectId, resetKey, runResult?.clarification_run_id]);

  useEffect(() => {
    const nextRunId = runResult?.clarification_run_id;
    if (prevRunIdRef.current && nextRunId && prevRunIdRef.current !== nextRunId) {
      setEditingId(null);
      setEditingText("");
      setDraftsById({});
    }
    prevRunIdRef.current = nextRunId;
  }, [runResult?.clarification_run_id]);

  const sourcesById = useMemo(() => {
    const map = new Map<string, IntakeSourceRecord>();
    sources.forEach((src) => map.set(src.source_id, src));
    return map;
  }, [sources]);

  const evidenceByReqId = useMemo(() => {
    const map = new Map<string, ExtractionEvidenceItem[]>();
    if (!analysisResult) return map;
    for (const a of analysisResult.assessments) {
      map.set(a.requirement_id, a.evidence);
    }
    return map;
  }, [analysisResult]);

  const decisionsByQuestionId = useMemo(() => {
    const map = new Map<string, DecisionRecord>();
    if (!runResult) return map;
    for (const d of runResult.decisions) {
      if (d.related_question_id) {
        map.set(d.related_question_id, d);
      }
    }
    return map;
  }, [runResult]);

  const responsesByQuestionId = useMemo(() => {
    const map = new Map<string, ClarificationResponse[]>();
    if (!runResult) return map;
    for (const r of runResult.responses) {
      const list = map.get(r.question_id) ?? [];
      list.push(r);
      map.set(r.question_id, list);
    }
    return map;
  }, [runResult]);

  const questions = useMemo(() => runResult?.questions ?? [], [runResult]);

  const counts = useMemo(
    () => ({
      all: questions.length,
      blocking: questions.filter((q) => q.priority === "blocking").length,
      important: questions.filter((q) => q.priority === "important").length,
      preference: questions.filter((q) => q.priority === "preference").length,
      pending: questions.filter((q) => q.status === "pending").length,
      deferred: questions.filter((q) => q.status === "deferred").length,
      answered: questions.filter(
        (q) => q.status === "answered" || (q.response_count && q.response_count > 0)
      ).length,
    }),
    [questions]
  );

  const filteredQuestions = useMemo(() => {
    switch (filter) {
      case "blocking":
      case "important":
      case "preference":
        return questions.filter((q) => q.priority === filter);
      case "pending":
        return questions.filter((q) => q.status === "pending");
      case "deferred":
        return questions.filter((q) => q.status === "deferred");
      case "answered":
        return questions.filter((q) => q.status === "answered" || (q.response_count ?? 0) > 0);
      default:
        return questions;
    }
  }, [questions, filter]);

  const selectedVisibleQuestions = useMemo(
    () => questions.filter((q) => selectedIds[q.question_id]),
    [questions, selectedIds]
  );

  const getDraft = (q: ClarificationQuestion): CardDraftState => {
    return (
      draftsById[q.question_id] ?? formatDefaultDraft(q, decisionsByQuestionId.get(q.question_id))
    );
  };

  const updateDraft = (q: ClarificationQuestion, patch: Partial<CardDraftState>) => {
    setDraftsById((prev) => {
      const current =
        prev[q.question_id] ?? formatDefaultDraft(q, decisionsByQuestionId.get(q.question_id));
      return {
        ...prev,
        [q.question_id]: { ...current, ...patch },
      };
    });
  };

  const handleCopy = async (targetQuestions: ClarificationQuestion[], label: string) => {
    setCopyFeedback(null);
    if (targetQuestions.length === 0) {
      setCopyFeedback({
        tone: "error",
        message: "Select at least one clarification question before copying.",
      });
      return;
    }
    try {
      const formatted = formatQuestionsForClipboard(projectTitle, targetQuestions);
      await copyQuestionsText(formatted);
      setCopyFeedback({
        tone: "success",
        message: `Copied ${targetQuestions.length} ${label} to clipboard. Copying does not send them or imply client approval.`,
      });
    } catch (err) {
      setCopyFeedback({
        tone: "error",
        message:
          err instanceof Error
            ? err.message
            : "Clipboard permission was denied. You can still select and copy text manually.",
      });
    }
  };

  const handleSaveWording = async (q: ClarificationQuestion) => {
    const trimmed = editingText.trim();
    if (trimmed.length < 5) {
      updateDraft(q, {
        cardError: "Question text must be at least 5 characters before saving.",
        cardSuccess: null,
      });
      return;
    }
    try {
      const updated = await onUpdateQuestion(q.question_id, { question_text: trimmed });
      if (updated === null) return;
      setEditingId(null);
      updateDraft(q, {
        cardError: null,
        cardSuccess: "Question wording updated for review.",
      });
    } catch (err) {
      updateDraft(q, {
        cardError: err instanceof Error ? err.message : "Failed to save question wording.",
        cardSuccess: null,
      });
    }
  };

  const handleSaveResponse = async (q: ClarificationQuestion) => {
    const draft = getDraft(q);
    updateDraft(q, { cardError: null, cardSuccess: null });
    try {
      const saved = await onSubmitResponse(q.question_id, {
        decision_option: draft.decisionOption,
        response_text: draft.responseText.trim() || undefined,
        explanatory_note: draft.explanatoryNote.trim() || undefined,
        proposal_text:
          draft.decisionOption === "developer_proposes"
            ? draft.proposalText.trim() || undefined
            : undefined,
        response_source_type: draft.responseSourceType,
        provided_by_client_directly: false,
      });
      if (saved === null) return;
      // Clear submitted answer text while retaining ownership choice cleanly
      updateDraft(q, {
        responseText: "",
        explanatoryNote: "",
        cardError: null,
        cardSuccess:
          "Saved with unverified provenance. Underlying scope approval remains unchanged.",
      });
    } catch (err) {
      // Preserve typed text on save failure so freelancer never loses work
      updateDraft(q, {
        cardError:
          err instanceof Error
            ? err.message
            : "Unable to save decision or response. Your typed text was preserved.",
        cardSuccess: null,
      });
    }
  };

  const filterButtons: { id: ClarificationFilter; label: string; count: number }[] = [
    { id: "all", label: "All Questions", count: counts.all },
    { id: "blocking", label: "Blocking", count: counts.blocking },
    { id: "important", label: "Important", count: counts.important },
    { id: "preference", label: "Preference", count: counts.preference },
    { id: "pending", label: "Unanswered", count: counts.pending },
    { id: "deferred", label: "Deferred", count: counts.deferred },
    { id: "answered", label: "Response Recorded", count: counts.answered },
  ];

  const canGenerate = isBackendSynced && Boolean(analysisResult) && !isAnalysisStale;

  return (
    <div className="space-y-5">
      <Card>
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-semibold text-[var(--cf-text-primary)]">
                Clarification Questions &amp; Decision Ownership
              </h2>
              <Badge tone="neutral">Human Review Required</Badge>
            </div>
            <p className="text-sm text-[var(--cf-text-secondary)]">
              Turn open gaps and conflicts into clear client questions, assign decision owners, and
              record responses without auto-approving scope.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {!analysisResult ? (
              <Button variant="outline" onClick={onNavigateToAmbiguity}>
                Go to Ambiguity Analysis
              </Button>
            ) : (
              <Button
                variant="primary"
                isLoading={isGenerating}
                disabled={!canGenerate || isGenerating}
                onClick={() => void onGenerate(runResult ? { force_regenerate: true } : undefined)}
              >
                {runResult ? (
                  <>
                    <RefreshCw className="h-4 w-4" aria-hidden="true" />
                    <span>Regenerate Questions</span>
                  </>
                ) : (
                  <>
                    <Sparkles className="h-4 w-4" aria-hidden="true" />
                    <span>Generate Clarification Questions</span>
                  </>
                )}
              </Button>
            )}
          </div>
        </div>
      </Card>

      {isBackendSynced && isAnalysisStale && (
        <div
          role="alert"
          className="flex flex-col gap-2 rounded-[var(--cf-radius-lg)] border border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] p-4 text-xs text-[var(--cf-warning-text)] sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="flex items-start gap-2.5">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <p>
              Ambiguity results are out of date because sources changed. Refresh extraction and
              ambiguity analysis before regenerating clarification questions.
            </p>
          </div>
          <Button variant="outline" size="sm" onClick={onNavigateToAmbiguity}>
            Review Ambiguity
          </Button>
        </div>
      )}

      {runResult && isStale && (
        <div
          role="alert"
          className="flex flex-col gap-2 rounded-[var(--cf-radius-lg)] border border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] p-4 text-xs text-[var(--cf-warning-text)] sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="flex items-start gap-2.5">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <p>
              <strong>Stale Clarifications:</strong> Sources or ambiguity analysis changed since
              these questions were generated. Recorded responses and wording edits remain preserved.
            </p>
          </div>
          {canGenerate && (
            <Button
              variant="outline"
              size="sm"
              disabled={isGenerating}
              onClick={() => void onGenerate({ force_regenerate: true })}
            >
              Regenerate Questions
            </Button>
          )}
        </div>
      )}

      {error && (
        <ErrorState
          title="Clarification generation failed"
          message={error}
          onRetry={canGenerate ? () => void onGenerate({ force_regenerate: true }) : undefined}
        />
      )}

      {reconcileError && (
        <ErrorState title="Answer reconciliation failed" message={reconcileError} />
      )}

      {isGenerating && (
        <Card>
          <LoadingIndicator label="Generating prioritized clarification questions and initializing decision ownership…" />
        </Card>
      )}

      {!isGenerating && !runResult && !error && (
        <Card>
          <EmptyState
            title={
              analysisResult
                ? "Ready to generate clarification questions"
                : "Ambiguity analysis required first"
            }
            description={
              analysisResult
                ? "Click Generate Clarification Questions to turn open gaps and conflicts into clear client questions."
                : "Run requirement extraction and ambiguity analysis before generating questions."
            }
            action={
              analysisResult ? (
                <Button variant="primary" disabled={!canGenerate} onClick={() => void onGenerate()}>
                  Generate Clarification Questions
                </Button>
              ) : (
                <Button variant="outline" onClick={onNavigateToAmbiguity}>
                  Open Ambiguity Analysis
                </Button>
              )
            }
          />
        </Card>
      )}

      {runResult && (
        <div className="space-y-4">
          {/* Overview Stats & Metadata */}
          <Card className="space-y-4">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
              <div className="rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/40 p-3">
                <p className="text-xs text-[var(--cf-text-muted)]">Generated questions</p>
                <p className="text-lg font-bold text-[var(--cf-text-primary)]">{counts.all}</p>
              </div>
              <div className="rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/40 p-3">
                <p className="text-xs text-[var(--cf-text-muted)]">Unanswered</p>
                <p className="text-lg font-bold text-[var(--cf-warning-text)]">{counts.pending}</p>
              </div>
              <div className="rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/40 p-3">
                <p className="text-xs text-[var(--cf-text-muted)]">Response recorded</p>
                <p className="text-lg font-bold text-[var(--cf-info-text)]">{counts.answered}</p>
              </div>
              <div className="rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/40 p-3">
                <p className="text-xs text-[var(--cf-text-muted)]">Deferred</p>
                <p className="text-lg font-bold text-[var(--cf-text-primary)]">{counts.deferred}</p>
              </div>
              <div className="rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/40 p-3">
                <p className="text-xs text-[var(--cf-text-muted)]">Unresolved issues</p>
                <p className="text-lg font-bold text-[var(--cf-text-primary)]">
                  {runResult.total_unresolved_issues}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--cf-text-muted)]">
              <span>
                Provider: <strong>{runResult.provider}</strong> ({runResult.model}) · Prompt:{" "}
                <code>{runResult.prompt_version}</code>
                {runResult.fallback_used ? " · Fallback used" : ""}
              </span>
              <span>Analysis Ref: {runResult.analysis_run_id}</span>
            </div>

            {runResult.remaining_unresolved_issue_ids.length > 0 && (
              <div className="flex items-start gap-2 rounded-[var(--cf-radius-md)] border border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] p-3 text-xs text-[var(--cf-info-text)]">
                <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>
                  Additional unresolved issues remain outside the prioritized top{" "}
                  {runResult.max_questions_limit}:{" "}
                  {runResult.remaining_unresolved_issue_ids.join(", ")}.
                </span>
              </div>
            )}

            {runResult.warnings.length > 0 && (
              <div className="rounded-[var(--cf-radius-md)] border border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] p-3 text-xs text-[var(--cf-warning-text)]">
                <ul className="list-disc space-y-0.5 pl-4">
                  {runResult.warnings.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              </div>
            )}
          </Card>

          {/* Copy Toolbar & Filters */}
          {questions.length > 0 && (
            <Card className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      const allSelected =
                        filteredQuestions.length > 0 &&
                        filteredQuestions.every((q) => selectedIds[q.question_id]);
                      setSelectedIds((prev) => {
                        const next = { ...prev };
                        filteredQuestions.forEach((q) => {
                          next[q.question_id] = !allSelected;
                        });
                        return next;
                      });
                    }}
                  >
                    <Check className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Select all visible</span>
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() =>
                      void handleCopy(selectedVisibleQuestions, "selected question(s)")
                    }
                  >
                    <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Copy Selected ({selectedVisibleQuestions.length})</span>
                  </Button>
                  <Button
                    variant="primary"
                    size="sm"
                    onClick={() => void handleCopy(questions, "prioritized question(s)")}
                  >
                    <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Copy All Prioritized</span>
                  </Button>
                </div>
              </div>

              {copyFeedback && (
                <div
                  role="status"
                  className={`rounded-[var(--cf-radius-md)] border px-3 py-2 text-xs ${
                    copyFeedback.tone === "success"
                      ? "border-[var(--cf-success-border)] bg-[var(--cf-success-bg)] text-[var(--cf-success-text)]"
                      : "border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)] text-[var(--cf-danger-text)]"
                  }`}
                >
                  {copyFeedback.message}
                </div>
              )}

              <div
                className="flex flex-wrap items-center gap-2"
                role="tablist"
                aria-label="Filter clarification questions"
              >
                {filterButtons.map((btn) => {
                  const active = filter === btn.id;
                  return (
                    <button
                      key={btn.id}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      onClick={() => setFilter(btn.id)}
                      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors ${
                        active
                          ? "border-[var(--cf-primary)] bg-[var(--cf-primary-subtle)] text-[var(--cf-primary)]"
                          : "border-[var(--cf-border)] bg-[var(--cf-surface)] text-[var(--cf-text-secondary)] hover:bg-[var(--cf-surface-muted)]"
                      }`}
                    >
                      <span>{btn.label}</span>
                      <span className="rounded-full bg-[var(--cf-surface-muted)] px-1.5 py-0.25 text-[11px]">
                        {btn.count}
                      </span>
                    </button>
                  );
                })}
              </div>
            </Card>
          )}

          {/* Question Cards */}
          {questions.length === 0 ? (
            <Card>
              <EmptyState
                title="No clarification questions needed"
                description="All extracted requirements passed clarity checks with zero open unresolved issues."
              />
            </Card>
          ) : filteredQuestions.length === 0 ? (
            <Card>
              <EmptyState
                title="No questions match the active filter"
                description="Switch to All Questions or another priority/status filter. Any unsaved draft answers remain preserved."
              />
            </Card>
          ) : (
            <div className="space-y-4">
              {filteredQuestions.map((q) => {
                const priMeta = PRIORITY_LABELS[q.priority];
                const groupLabel = GROUP_LABELS[q.question_group ?? "other"];
                const statusMeta = STATUS_DISPLAY[q.status];
                const decision = decisionsByQuestionId.get(q.question_id);
                const responses = responsesByQuestionId.get(q.question_id) ?? [];
                const draft = getDraft(q);
                const isExpanded = Boolean(expandedIds[q.question_id]);
                const isSaving = Boolean(savingQuestionIds[q.question_id]);
                const isEditingWording = editingId === q.question_id;
                const linkedEvidence = (
                  q.related_requirement_ids ?? [q.related_requirement_id]
                ).flatMap((rid) => evidenceByReqId.get(rid) ?? []);
                const allowedOpts = q.decision_ownership_options ?? [];

                return (
                  <article
                    key={q.question_id}
                    aria-label={`Clarification question ${q.question_id}`}
                    className="space-y-4 rounded-[var(--cf-radius-lg)] border border-[var(--cf-border)] bg-[var(--cf-surface)] p-4 shadow-[var(--cf-shadow-xs)] sm:p-5"
                  >
                    {/* Header Row */}
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                      <div className="min-w-0 flex-1 space-y-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-[var(--cf-text-secondary)]">
                            <input
                              type="checkbox"
                              checked={Boolean(selectedIds[q.question_id])}
                              onChange={(e) =>
                                setSelectedIds((prev) => ({
                                  ...prev,
                                  [q.question_id]: e.target.checked,
                                }))
                              }
                              aria-label={`Select question ${q.question_id} for copying`}
                              className="h-4 w-4 rounded border-[var(--cf-border)]"
                            />
                            <span className="font-mono font-semibold text-[var(--cf-text-primary)]">
                              {q.question_id}
                            </span>
                          </label>

                          <Badge tone={priMeta.tone}>{priMeta.label}</Badge>
                          <Badge tone="neutral">{groupLabel}</Badge>
                          <Badge tone={statusMeta.tone}>{statusMeta.label}</Badge>
                          <Badge tone="neutral">
                            Approval: {formatApprovalState(q.approval_state)}
                          </Badge>
                          {q.decision_owner === "developer_proposes" && (
                            <Badge tone="warning">
                              <ShieldAlert className="h-3 w-3" aria-hidden="true" />
                              <span>Proposal pending client approval</span>
                            </Badge>
                          )}
                          {q.ready_to_share && <Badge tone="success">Ready to share</Badge>}
                        </div>

                        {isEditingWording ? (
                          <div className="space-y-2 pt-1">
                            <label
                              htmlFor={`edit-${q.question_id}`}
                              className="block text-xs font-medium text-[var(--cf-text-primary)]"
                            >
                              Edit question wording for client communication
                            </label>
                            <textarea
                              id={`edit-${q.question_id}`}
                              rows={2}
                              value={editingText}
                              onChange={(e) => setEditingText(e.target.value)}
                              className="w-full rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface)] px-3 py-2 text-sm text-[var(--cf-text-primary)]"
                            />
                            <div className="flex flex-wrap gap-2">
                              <Button
                                variant="primary"
                                size="sm"
                                disabled={isSaving}
                                onClick={() => void handleSaveWording(q)}
                              >
                                Save wording
                              </Button>
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => setEditingId(null)}
                              >
                                Cancel
                              </Button>
                            </div>
                          </div>
                        ) : (
                          <div className="space-y-1.5 pt-1">
                            <h3 className="cf-prose-width break-words text-base sm:text-lg font-semibold leading-snug text-[var(--cf-text-primary)]">
                              {q.question_text}
                            </h3>
                            {q.original_question_text &&
                              q.original_question_text !== q.question_text && (
                                <p className="text-xs italic text-[var(--cf-text-muted)]">
                                  Edited wording (original preserved on backend).
                                </p>
                              )}
                          </div>
                        )}

                        <p className="text-xs text-[var(--cf-text-secondary)]">
                          <span className="font-semibold">Why ask:</span> {q.reason}
                        </p>
                        {q.priority_reason && (
                          <p className="text-xs text-[var(--cf-text-muted)]">
                            <span className="font-semibold">Priority rationale:</span>{" "}
                            {q.priority_reason}
                          </p>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-2 shrink-0">
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => void handleCopy([q], "question")}
                        >
                          <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Copy</span>
                        </Button>
                        {!isEditingWording && (
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={isSaving || isGenerating}
                            onClick={() => {
                              setEditingId(q.question_id);
                              setEditingText(q.question_text);
                            }}
                          >
                            <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>Edit</span>
                          </Button>
                        )}
                        <Button
                          variant="outline"
                          size="sm"
                          aria-expanded={isExpanded}
                          onClick={() =>
                            setExpandedIds((prev) => ({
                              ...prev,
                              [q.question_id]: !prev[q.question_id],
                            }))
                          }
                        >
                          {isExpanded ? (
                            <>
                              <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                              <span>Hide Details</span>
                            </>
                          ) : (
                            <>
                              <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                              <span>Details &amp; Evidence</span>
                            </>
                          )}
                        </Button>
                      </div>
                    </div>

                    {/* Metadata Line */}
                    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--cf-border)] pt-2.5 text-xs text-[var(--cf-text-muted)]">
                      <span>
                        Requirements:{" "}
                        {(q.related_requirement_ids ?? [q.related_requirement_id]).join(", ")} ·
                        Issues: {(q.related_issue_ids ?? []).join(", ") || "None"}
                      </span>
                      <span>
                        Owner: <strong>{formatDecisionOwner(q.decision_owner)}</strong> · Status:{" "}
                        {formatDecisionStatus(decision?.decision_status)} · Confirmation:{" "}
                        {formatConfirmationState(q.client_confirmation)} · Responses:{" "}
                        {responses.length}
                      </span>
                    </div>

                    {/* Decision Ownership + Response Capture */}
                    <div className="space-y-3 rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 p-3.5 sm:p-4">
                      <fieldset className="space-y-2">
                        <legend className="text-xs font-semibold text-[var(--cf-text-primary)]">
                          Decision Ownership
                        </legend>
                        <div className="grid gap-2 sm:grid-cols-2">
                          {OWNERSHIP_OPTIONS.map((opt) => {
                            const permitted =
                              allowedOpts.length === 0 || allowedOpts.includes(opt.value);
                            const selected = draft.decisionOption === opt.value;
                            return (
                              <label
                                key={opt.value}
                                className={`flex items-start gap-2.5 rounded-[var(--cf-radius-md)] border p-2.5 text-xs transition-colors ${
                                  !permitted
                                    ? "cursor-not-allowed border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/50 opacity-55"
                                    : selected
                                      ? "cursor-pointer border-[var(--cf-primary)] bg-[var(--cf-primary-subtle)]"
                                      : "cursor-pointer border-[var(--cf-border)] bg-[var(--cf-surface)] hover:bg-[var(--cf-surface-muted)]"
                                }`}
                              >
                                <input
                                  type="radio"
                                  name={`ownership-${q.question_id}`}
                                  value={opt.value}
                                  disabled={!permitted || isSaving}
                                  checked={selected}
                                  onChange={() =>
                                    updateDraft(q, { decisionOption: opt.value, cardError: null })
                                  }
                                  className="mt-0.5 h-4 w-4 shrink-0"
                                />
                                <span>
                                  <span className="block font-semibold text-[var(--cf-text-primary)]">
                                    {opt.label}
                                  </span>
                                  <span className="block text-[var(--cf-text-secondary)]">
                                    {permitted
                                      ? opt.description
                                      : "Client-owned decision (not delegatable to developer)."}
                                  </span>
                                </span>
                              </label>
                            );
                          })}
                        </div>
                      </fieldset>

                      {draft.decisionOption === "developer_proposes" && (
                        <div>
                          <label
                            htmlFor={`proposal-${q.question_id}`}
                            className="mb-1 block text-xs font-medium text-[var(--cf-text-primary)]"
                          >
                            Developer recommendation (remains awaiting client approval)
                          </label>
                          <input
                            id={`proposal-${q.question_id}`}
                            type="text"
                            placeholder="e.g., Recommend Stripe or Razorpay for your approval"
                            value={draft.proposalText}
                            onChange={(e) => updateDraft(q, { proposalText: e.target.value })}
                            className="w-full rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface)] px-3 py-2 text-sm text-[var(--cf-text-primary)]"
                          />
                        </div>
                      )}

                      <div className="grid gap-3 sm:grid-cols-2">
                        <div>
                          <label
                            htmlFor={`answer-${q.question_id}`}
                            className="mb-1 block text-xs font-medium text-[var(--cf-text-primary)]"
                          >
                            Record answer or client note
                          </label>
                          <textarea
                            id={`answer-${q.question_id}`}
                            rows={2}
                            placeholder="e.g., The client mentioned that they prefer six pages."
                            value={draft.responseText}
                            onChange={(e) => updateDraft(q, { responseText: e.target.value })}
                            className="w-full rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface)] px-3 py-2 text-sm text-[var(--cf-text-primary)]"
                          />
                        </div>

                        <div className="space-y-2">
                          <div>
                            <label
                              htmlFor={`source-type-${q.question_id}`}
                              className="mb-1 block text-xs font-medium text-[var(--cf-text-primary)]"
                            >
                              Response provenance channel
                            </label>
                            <select
                              id={`source-type-${q.question_id}`}
                              value={draft.responseSourceType}
                              onChange={(e) =>
                                updateDraft(q, {
                                  responseSourceType: e.target.value as SourceType,
                                })
                              }
                              className="w-full rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface)] px-3 py-2 text-sm text-[var(--cf-text-primary)]"
                            >
                              <option value="written_message">Freelancer note from message</option>
                              <option value="email">Freelancer note from email</option>
                              <option value="phone_call_notes">Phone call follow-up note</option>
                              <option value="virtual_meeting_notes">Meeting follow-up note</option>
                            </select>
                          </div>

                          <div>
                            <label
                              htmlFor={`note-${q.question_id}`}
                              className="mb-1 block text-xs font-medium text-[var(--cf-text-primary)]"
                            >
                              Explanatory note (optional)
                            </label>
                            <input
                              id={`note-${q.question_id}`}
                              type="text"
                              placeholder="Optional context for later reconciliation"
                              value={draft.explanatoryNote}
                              onChange={(e) => updateDraft(q, { explanatoryNote: e.target.value })}
                              className="w-full rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface)] px-3 py-2 text-sm text-[var(--cf-text-primary)]"
                            />
                          </div>
                        </div>
                      </div>

                      {draft.cardError && (
                        <div
                          role="alert"
                          className="rounded-[var(--cf-radius-md)] border border-[var(--cf-danger-border)] bg-[var(--cf-danger-bg)] px-3 py-2 text-xs text-[var(--cf-danger-text)]"
                        >
                          {draft.cardError}
                        </div>
                      )}

                      {draft.cardSuccess && (
                        <div
                          role="status"
                          className="rounded-[var(--cf-radius-md)] border border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] px-3 py-2 text-xs text-[var(--cf-info-text)]"
                        >
                          {draft.cardSuccess}
                        </div>
                      )}

                      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                        <span className="text-xs text-[var(--cf-text-muted)]">
                          Recorded notes remain unverified and never auto-approve requirements.
                        </span>
                        <div className="flex flex-wrap items-center gap-2">
                          {onReconcileQuestion && responses.length > 0 && (
                            <Button
                              variant="outline"
                              size="sm"
                              isLoading={Boolean(reconcilingIds[q.question_id])}
                              disabled={
                                Boolean(reconcilingIds[q.question_id]) ||
                                isStale ||
                                isSaving ||
                                isGenerating
                              }
                              onClick={() => {
                                updateDraft(q, { cardError: null, cardSuccess: null });
                                void onReconcileQuestion(q.question_id)
                                  .then((res) => {
                                    if (res === null) return;
                                    updateDraft(q, {
                                      cardSuccess:
                                        "Answer interpreted and reconciliation proposals generated below.",
                                    });
                                  })
                                  .catch((err) => {
                                    updateDraft(q, {
                                      cardError:
                                        err instanceof Error
                                          ? err.message
                                          : "Failed to reconcile response.",
                                    });
                                  });
                              }}
                            >
                              <GitPullRequest className="h-3.5 w-3.5" aria-hidden="true" />
                              <span>Reconcile Answer</span>
                            </Button>
                          )}
                          <Button
                            variant="primary"
                            size="sm"
                            isLoading={isSaving}
                            disabled={isSaving}
                            onClick={() => void handleSaveResponse(q)}
                          >
                            <MessageSquarePlus className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>Save Decision &amp; Response</span>
                          </Button>
                        </div>
                      </div>
                    </div>

                    {/* Expanded Details: Response History & Source Evidence */}
                    {isExpanded && (
                      <div className="space-y-3 border-t border-[var(--cf-border)] pt-3">
                        <div className="space-y-2">
                          <h4 className="text-xs font-semibold uppercase tracking-wide text-[var(--cf-text-muted)]">
                            Recorded Response History ({responses.length})
                          </h4>
                          {responses.length === 0 ? (
                            <p className="text-xs text-[var(--cf-text-muted)]">
                              No responses recorded for this question yet.
                            </p>
                          ) : (
                            <ul className="space-y-2">
                              {responses.map((resp) => (
                                <li
                                  key={resp.response_id}
                                  className="rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/30 p-3 text-xs"
                                >
                                  <div className="flex flex-wrap items-center justify-between gap-2 font-medium text-[var(--cf-text-primary)]">
                                    <span>
                                      {resp.response_id} · By: {resp.responded_by} · Channel:{" "}
                                      {formatSourceType(
                                        resp.response_source_type ?? "written_message"
                                      )}
                                    </span>
                                    <span>
                                      Confirmation:{" "}
                                      {formatConfirmationState(resp.client_confirmation)} ·
                                      Approval: {formatApprovalState(resp.approval_state)}
                                    </span>
                                  </div>
                                  {resp.selected_option && (
                                    <p className="mt-1 text-[var(--cf-text-secondary)]">
                                      Option: {resp.selected_option.replace(/_/g, " ")} (Owner:{" "}
                                      {formatDecisionOwner(resp.decision_owner)})
                                    </p>
                                  )}
                                  {resp.proposal_text && (
                                    <p className="mt-1 text-[var(--cf-text-primary)]">
                                      Proposal: {resp.proposal_text}
                                    </p>
                                  )}
                                  {resp.response_text && (
                                    <p className="mt-1 text-[var(--cf-text-primary)]">
                                      Answer/Note: {resp.response_text}
                                    </p>
                                  )}
                                  {resp.explanatory_note && (
                                    <p className="mt-1 text-[var(--cf-text-muted)]">
                                      Note: {resp.explanatory_note}
                                    </p>
                                  )}
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>

                        <div className="space-y-2">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <h4 className="text-xs font-semibold uppercase tracking-wide text-[var(--cf-text-muted)]">
                              Linked Source Evidence ({linkedEvidence.length})
                            </h4>
                            <Button variant="outline" size="sm" onClick={onNavigateToSources}>
                              Open Sources
                            </Button>
                          </div>
                          {linkedEvidence.length > 0 ? (
                            <EvidenceListView
                              itemId={q.question_id}
                              evidence={linkedEvidence}
                              sourcesById={sourcesById}
                              onOpenSources={onNavigateToSources}
                            />
                          ) : (
                            <p className="text-xs text-[var(--cf-text-muted)]">
                              Missing-decision question generated from category analysis of linked
                              requirements ({q.related_requirement_id}). No fabricated client quote
                              is attached.
                            </p>
                          )}
                        </div>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}

          {onReviewProposal && (
            <ReconciliationPanel
              resetKey={resetKey ?? projectId}
              reconcileState={reconcileState}
              reviewingIds={reviewingIds}
              onReviewProposal={onReviewProposal}
              onNavigateToSources={onNavigateToSources}
            />
          )}
        </div>
      )}
    </div>
  );
}
