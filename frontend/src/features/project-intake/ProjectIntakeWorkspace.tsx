import {
  AlertTriangle,
  CheckCircle2,
  FolderOpen,
  Info,
  PlusCircle,
  RefreshCw,
  Save,
  Trash2,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useOptionalAuth } from "../auth/AuthContext";
import { useOptionalActiveProject } from "./ActiveProjectContext";
import { AmbiguityAnalysisPanel } from "../ambiguity/AmbiguityAnalysisPanel";
import { useAmbiguityAnalysis } from "../ambiguity/useAmbiguityAnalysis";
import { ProjectBriefPanel } from "../briefs/ProjectBriefPanel";
import { useProjectBrief } from "../briefs/useProjectBrief";
import { ClarificationWorkspacePanel } from "../clarifications/ClarificationWorkspacePanel";
import { useClarifications } from "../clarifications/useClarifications";
import { useReconciliation } from "../clarifications/useReconciliation";
import { ExtractionResultsPanel } from "../extraction/ExtractionResultsPanel";
import { useRequirementExtraction } from "../extraction/useRequirementExtraction";
import { WorkflowProgressBar } from "../workflow/WorkflowProgressBar";
import { useWorkflowStatus } from "../workflow/useWorkflowStatus";
import type { WorkflowNextAction, WorkflowStageId, WorkspaceTabId } from "../../types/contracts";
import { Badge } from "../../shared/components/Badge";
import { Button } from "../../shared/components/Button";
import { Card } from "../../shared/components/Card";
import { Dialog } from "../../shared/components/Dialog";
import { ErrorState, LoadingIndicator } from "../../shared/components/Feedback";
import { Tabs } from "../../shared/components/Tabs";
import { useToast } from "../../shared/components/ToastContext";
import { IntakeReviewPanel } from "./components/IntakeReviewPanel";
import { MeetingNotesEditor } from "./components/MeetingNotesEditor";
import { ProjectMetadataForm } from "./components/ProjectMetadataForm";
import { SourceList } from "./components/SourceList";
import { WrittenRequestEditor } from "./components/WrittenRequestEditor";
import type { IntakeSourceRecord } from "./types";
import { useProjectIntake } from "./useProjectIntake";
import { validateIntakeDraft, validateProjectMetadata } from "./validation";

export function ProjectIntakeWorkspace({
  initialProjectId = null,
  initialTab = null,
  isExplicitNew = false,
}: {
  initialProjectId?: string | null;
  initialTab?: string | null;
  isExplicitNew?: boolean;
}) {
  const { notify } = useToast();
  const auth = useOptionalAuth();
  const projectCtx = useOptionalActiveProject();
  const [searchParams, setSearchParams] = useSearchParams();
  const isSupabaseMode = auth?.storageMode === "supabase";
  const {
    draft,
    editingSource,
    isSubmitting,
    apiError,
    clearApiError,
    intakeResult,
    sessionProjects,
    sessionListLoading,
    sessionListError,
    refreshSessionProjects,
    updateMetadata,
    saveProjectToBackend,
    loadProjectFromBackend,
    deleteBackendProject,
    addWrittenSource,
    updateWrittenSource,
    addMeetingNotes,
    updateMeetingNotes,
    removeSource,
    moveSource,
    startEditingSource,
    runCompleteIntake,
    resetDraft,
  } = useProjectIntake({ initialProjectId });

  const resolvedInitialTab =
    initialTab === "brief" ||
    initialTab === "clarifications" ||
    initialTab === "ambiguity" ||
    initialTab === "extract" ||
    initialTab === "review"
      ? initialTab
      : "capture";

  const [mainTab, setMainTab] = useState<
    "capture" | "review" | "extract" | "ambiguity" | "clarifications" | "brief"
  >(resolvedInitialTab);
  const [sourceEditorTab, setSourceEditorTab] = useState<"written" | "meeting">("written");
  const [showProjectErrors, setShowProjectErrors] = useState(false);
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [workspaceEpoch, setWorkspaceEpoch] = useState(0);
  const pendingInitialLoadRef = useRef(Boolean(initialProjectId));
  const syncedProjectIdRef = useRef<string | null>(draft.isBackendSynced ? draft.project_id : null);

  useEffect(() => {
    const nextSyncedId = draft.isBackendSynced ? draft.project_id : null;
    if (
      (syncedProjectIdRef.current !== null &&
        nextSyncedId !== null &&
        syncedProjectIdRef.current !== nextSyncedId) ||
      (syncedProjectIdRef.current !== null && nextSyncedId === null)
    ) {
      setWorkspaceEpoch((n) => n + 1);
    }
    syncedProjectIdRef.current = nextSyncedId;
  }, [draft.isBackendSynced, draft.project_id]);

  useEffect(() => {
    setMainTab(resolvedInitialTab);
  }, [resolvedInitialTab]);

  useEffect(() => {
    if (draft.isBackendSynced && (!initialProjectId || draft.project_id === initialProjectId)) {
      pendingInitialLoadRef.current = false;
    } else if (!initialProjectId) {
      pendingInitialLoadRef.current = false;
    }
  }, [draft.isBackendSynced, draft.project_id, initialProjectId]);

  useEffect(() => {
    if (pendingInitialLoadRef.current || isExplicitNew) return;

    const next = new URLSearchParams(searchParams);
    let changed = false;

    if (draft.isBackendSynced && draft.project_id) {
      if (next.get("projectId") !== draft.project_id) {
        next.set("projectId", draft.project_id);
        changed = true;
      }
      if (next.get("tab") !== mainTab) {
        next.set("tab", mainTab);
        changed = true;
      }
      if (next.has("new")) {
        next.delete("new");
        changed = true;
      }
    } else if (mainTab !== "capture") {
      if (next.get("tab") !== mainTab) {
        next.set("tab", mainTab);
        changed = true;
      }
    }

    if (changed) {
      setSearchParams(next, { replace: true });
    }
  }, [
    draft.isBackendSynced,
    draft.project_id,
    isExplicitNew,
    mainTab,
    searchParams,
    setSearchParams,
  ]);

  useEffect(() => {
    if (isExplicitNew) {
      pendingInitialLoadRef.current = false;
      syncedProjectIdRef.current = null;
      resetDraft();
      projectCtx?.clearActiveProject();
      setShowProjectErrors(false);
      setMainTab("capture");
      setSourceEditorTab("written");
      setWorkspaceEpoch((n) => n + 1);
      const cleared = new URLSearchParams(searchParams);
      cleared.delete("projectId");
      cleared.delete("tab");
      cleared.delete("new");
      setSearchParams(cleared, { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isExplicitNew]);

  useEffect(() => {
    if (!projectCtx) return;
    if (draft.isBackendSynced) {
      projectCtx.setActiveProject({
        projectId: draft.project_id,
        title: draft.metadata.title || draft.project_id,
        category: draft.metadata.category,
        workflowStatus: draft.workflowStatus,
        sourceCount: draft.sources.length,
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    draft.isBackendSynced,
    draft.project_id,
    draft.metadata.title,
    draft.metadata.category,
    draft.workflowStatus,
    draft.sources.length,
  ]);

  const sourcesSignature = useMemo(
    () =>
      draft.sources
        .map((s) => `${s.source_id}:${s.revision ?? 1}:${s.content.length}:${s.content}`)
        .join("|"),
    [draft.sources]
  );

  const workflowState = useWorkflowStatus({
    projectId: draft.project_id,
    isBackendSynced: draft.isBackendSynced,
    sourcesSignature,
  });

  const hasWorkflowStageData = (stageId: WorkflowStageId) =>
    workflowState.workflow?.stages.some(
      (stage) =>
        stage.stage === stageId &&
        (stage.item_count > 0 || stage.status === "completed" || stage.status === "stale")
    ) ?? false;

  const extraction = useRequirementExtraction({
    projectId: draft.project_id,
    isBackendSynced: draft.isBackendSynced,
    sourcesSignature,
    enabled: mainTab === "extract" || hasWorkflowStageData("extraction"),
  });

  const ambiguity = useAmbiguityAnalysis({
    projectId: draft.project_id,
    isBackendSynced: draft.isBackendSynced,
    sourcesSignature,
    extractionResult: extraction.runResult,
    isExtractionStale: extraction.isStale,
    enabled: mainTab === "ambiguity" || hasWorkflowStageData("analysis"),
  });

  const clarifications = useClarifications({
    projectId: draft.project_id,
    isBackendSynced: draft.isBackendSynced,
    sourcesSignature,
    analysisResult: ambiguity.analysisResult,
    isAnalysisStale: ambiguity.isStale,
    enabled:
      mainTab === "clarifications" ||
      hasWorkflowStageData("clarification_generation") ||
      hasWorkflowStageData("clarification_responses"),
  });

  const reconciliation = useReconciliation({
    projectId: draft.project_id,
    isBackendSynced: draft.isBackendSynced,
    sourcesSignature,
    enabled:
      mainTab === "clarifications" ||
      hasWorkflowStageData("clarification_responses"),
  });

  const projectBrief = useProjectBrief({
    projectId: draft.project_id,
    isBackendSynced: draft.isBackendSynced,
    sourcesSignature,
    enabled:
      mainTab === "brief" ||
      hasWorkflowStageData("brief_generation") ||
      hasWorkflowStageData("brief_review"),
  });

  const titleInputRef = useRef<HTMLInputElement | null>(null);

  const projectErrors = showProjectErrors ? validateProjectMetadata(draft.metadata) : {};
  const draftValidation = validateIntakeDraft(draft);

  const handleEditSource = (source: IntakeSourceRecord) => {
    startEditingSource(source.source_id);
    setMainTab("capture");
    setSourceEditorTab(source.channel_kind === "meeting" ? "meeting" : "written");
  };

  const handleSaveProject = async () => {
    const errors = validateProjectMetadata(draft.metadata);
    if (Object.keys(errors).length > 0) {
      setShowProjectErrors(true);
      titleInputRef.current?.focus();
      notify({
        tone: "warning",
        title: "Project information is incomplete",
        message: "Provide a valid project title and category first.",
      });
      return;
    }

    const wasSynced = draft.isBackendSynced;
    const saved = await saveProjectToBackend();
    if (saved) {
      void workflowState.refreshWorkflow();
      notify({
        tone: "success",
        title: wasSynced ? "Project updated successfully." : "Project draft created successfully.",
        message: `Backend ID: ${saved.project_id}`,
      });
    }
  };

  const handleWorkflowAction = async (action: WorkflowNextAction) => {
    setMainTab(action.tab_id);
    if (action.method !== "POST") {
      return;
    }
    if (action.action_id === "complete_intake") {
      const result = await runCompleteIntake();
      if (result) {
        await workflowState.refreshWorkflow();
        notify({
          tone: "success",
          title: "Project intake completed",
          message: `Status: ${result.workflow_status}`,
        });
      }
      return;
    }
    if (action.target_stage === "extraction") {
      const res = await extraction.runExtraction();
      await workflowState.refreshWorkflow();
      if (res) {
        notify({
          tone: "success",
          title: `Extracted ${res.candidates.length} candidate requirement(s)`,
          message: `Provider: ${res.provider} (${res.model})`,
        });
      }
      return;
    }
    if (action.target_stage === "analysis") {
      const res = await ambiguity.runAnalysis();
      await workflowState.refreshWorkflow();
      if (res) {
        notify({
          tone: "success",
          title: `Analyzed ${res.summary.total_requirements} requirement(s)`,
          message: `${res.summary.missing_count} missing decision(s), ${res.summary.conflict_count} conflict(s)`,
        });
      }
      return;
    }
    if (action.target_stage === "clarification_generation") {
      const res = await clarifications.generateQuestions();
      await workflowState.refreshWorkflow();
      if (res) {
        notify({
          tone: "success",
          title: `Generated ${res.questions.length} clarification question(s)`,
          message: `Provider: ${res.provider} (${res.model})`,
        });
      }
      return;
    }
    if (action.target_stage === "brief_generation") {
      const created = await projectBrief.generate({
        force_regenerate: Boolean(projectBrief.activeBrief),
      });
      await workflowState.refreshWorkflow();
      if (created) {
        notify({
          tone: "success",
          title: `Generated Project Brief v${created.version ?? 1}`,
          message: `${created.confirmed_deliverables.length} client-approved deliverable(s), ${(created.preliminary_deliverables ?? []).length} preliminary.`,
        });
      }
    }
  };

  const handleContinueToReview = () => {
    const errors = validateProjectMetadata(draft.metadata);
    if (Object.keys(errors).length > 0) {
      setShowProjectErrors(true);
      titleInputRef.current?.focus();
      notify({
        tone: "warning",
        title: "Project information is incomplete",
        message: "Enter a valid project title and category before reviewing.",
      });
      return;
    }
    setMainTab("review");
  };

  return (
    <div className="space-y-6">
      <div
        className={`flex flex-col gap-3 rounded-[var(--cf-radius-lg)] border px-4 py-3 text-xs sm:flex-row sm:items-center sm:justify-between ${
          isSupabaseMode
            ? "border-[var(--cf-success-border)] bg-[var(--cf-success-bg)] text-[var(--cf-success-text)]"
            : "border-[var(--cf-warning-border)] bg-[var(--cf-warning-bg)] text-[var(--cf-warning-text)]"
        }`}
      >
        <div className="flex items-start gap-2.5">
          {isSupabaseMode ? (
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          ) : (
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          )}
          <div className="space-y-0.5">
            <p className="font-semibold">
              {isSupabaseMode
                ? "Supabase Persistence Mode: projects and sources are stored in PostgreSQL under your account."
                : "Development storage: project drafts are available only while the backend is running."}
            </p>
            <p>
              {isSupabaseMode
                ? "Row Level Security enforces project and source ownership on the server."
                : "Records are stored in the backend's temporary in-memory repository and will clear when the backend restarts."}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <Button
            variant="outline"
            size="sm"
            disabled={isSubmitting}
            onClick={() => {
              pendingInitialLoadRef.current = false;
              syncedProjectIdRef.current = null;
              resetDraft();
              projectCtx?.clearActiveProject();
              setShowProjectErrors(false);
              setMainTab("capture");
              setSourceEditorTab("written");
              setWorkspaceEpoch((n) => n + 1);
              const cleared = new URLSearchParams(searchParams);
              cleared.delete("projectId");
              cleared.delete("tab");
              cleared.delete("new");
              setSearchParams(cleared, { replace: true });
            }}
          >
            <PlusCircle className="h-3.5 w-3.5" aria-hidden="true" />
            <span>New Draft</span>
          </Button>
          {draft.isBackendSynced && (
            <Button
              variant="outline"
              size="sm"
              disabled={isSubmitting}
              onClick={() => setDeleteDialogOpen(true)}
            >
              <Trash2 className="h-3.5 w-3.5 text-[var(--cf-danger)]" aria-hidden="true" />
              <span>Delete Project</span>
            </Button>
          )}
        </div>
      </div>

      {/* Active Project & Switcher */}
      <Card
        title={
          draft.isBackendSynced ? draft.metadata.title || "Active Project" : "New Project Workspace"
        }
        subtitle="Switch between saved backend projects or save your current draft to start running discovery engines."
      >
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={draft.isBackendSynced ? "success" : "neutral"}>
                {draft.isBackendSynced
                  ? `Active Backend Project: ${draft.project_id}`
                  : "Active: Unsaved Local Draft"}
              </Badge>
              {draft.isBackendSynced && (
                <Badge tone="neutral">
                  {draft.sources.length} source{draft.sources.length === 1 ? "" : "s"}
                </Badge>
              )}
            </div>
            <Button
              variant="outline"
              size="sm"
              disabled={sessionListLoading}
              onClick={() => void refreshSessionProjects()}
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Refresh List</span>
            </Button>
          </div>

          {sessionListLoading && <LoadingIndicator label="Loading saved projects…" />}
          {sessionListError && (
            <ErrorState
              title="Unable to reach the backend"
              message={sessionListError}
              onRetry={() => void refreshSessionProjects()}
            />
          )}
          {!sessionListLoading && !sessionListError && sessionProjects.length === 0 && (
            <p className="text-xs text-[var(--cf-text-muted)]">
              No projects stored in this backend session yet. Create and save one below.
            </p>
          )}
          {sessionProjects.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {sessionProjects.map((item) => {
                const isActive = draft.isBackendSynced && draft.project_id === item.project_id;
                return (
                  <Button
                    key={item.project_id}
                    variant={isActive ? "primary" : "outline"}
                    size="sm"
                    disabled={isSubmitting}
                    onClick={async () => {
                      const loaded = await loadProjectFromBackend(item.project_id);
                      if (loaded) {
                        setShowProjectErrors(false);
                        notify({
                          tone: "info",
                          title: "Project loaded from backend",
                          message: loaded.title,
                        });
                      }
                    }}
                  >
                    <FolderOpen className="h-3.5 w-3.5" aria-hidden="true" />
                    <span className="max-w-[16rem] truncate">
                      {item.title} ({item.source_count})
                    </span>
                  </Button>
                );
              })}
            </div>
          )}
        </div>
      </Card>

      {apiError && (
        <ErrorState
          title="Backend request failed"
          message={apiError}
          onRetry={clearApiError}
          retryLabel="Dismiss"
        />
      )}

      {draft.isBackendSynced && (
        <WorkflowProgressBar
          workflow={workflowState.workflow}
          isLoading={workflowState.isLoading}
          isRunningStep={
            workflowState.isRunningStep ||
            extraction.isProcessing ||
            ambiguity.isProcessing ||
            clarifications.isGenerating ||
            projectBrief.isGenerating ||
            isSubmitting
          }
          error={workflowState.error}
          activeTab={mainTab}
          onSelectTab={(tabId) => setMainTab(tabId)}
          onExecuteAction={handleWorkflowAction}
          onRetryWorkflowStatus={() => void workflowState.refreshWorkflow()}
        />
      )}

      <Tabs
        ariaLabel="Project intake stages"
        activeTabId={mainTab}
        keepMounted
        onTabChange={(id) => {
          if (id === "review") {
            setShowProjectErrors(true);
          }
          setMainTab(id as WorkspaceTabId);
        }}
        items={[
          {
            id: "capture",
            label: "1. Capture Project & Sources",
            content: (
              <div className="space-y-6 pt-2">
                <ProjectMetadataForm
                  metadata={draft.metadata}
                  createdAt={draft.created_at}
                  errors={projectErrors}
                  titleInputRef={titleInputRef}
                  onChange={(patch) => {
                    updateMetadata(patch);
                    if (showProjectErrors && patch.title !== undefined && patch.title.trim()) {
                      setShowProjectErrors(false);
                    }
                  }}
                />

                <div className="flex flex-wrap items-center justify-end gap-2">
                  <Button
                    variant="primary"
                    isLoading={isSubmitting}
                    onClick={() => void handleSaveProject()}
                  >
                    <Save className="h-4 w-4" aria-hidden="true" />
                    <span>
                      {draft.isBackendSynced
                        ? "Save Project Changes"
                        : "Save Project Draft to Backend"}
                    </span>
                  </Button>
                </div>

                <section aria-label="Client information sources" className="space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-base font-semibold text-[var(--cf-text-primary)]">
                      Client Information Sources
                    </h2>
                    <Badge tone="neutral">
                      {draft.sources.length} source{draft.sources.length === 1 ? "" : "s"} added
                    </Badge>
                  </div>

                  <Tabs
                    ariaLabel="Source entry mode"
                    activeTabId={sourceEditorTab}
                    keepMounted
                    onTabChange={(tabId) => setSourceEditorTab(tabId as "written" | "meeting")}
                    items={[
                      {
                        id: "written",
                        label: "Written Client Request",
                        content: (
                          <div className="pt-2">
                            <WrittenRequestEditor
                              editingSource={editingSource}
                              isBusy={isSubmitting}
                              resetKey={workspaceEpoch}
                              onAdd={async (input) => {
                                const ok = await addWrittenSource(input);
                                if (ok) {
                                  notify({
                                    tone: "success",
                                    title: draft.isBackendSynced
                                      ? "Written source saved to backend."
                                      : "Written source added to draft.",
                                  });
                                }
                                return ok;
                              }}
                              onUpdate={async (sourceId, input) => {
                                const ok = await updateWrittenSource(sourceId, input);
                                if (ok) {
                                  notify({
                                    tone: "success",
                                    title: "Source updated successfully.",
                                  });
                                }
                                return ok;
                              }}
                              onCancelEdit={() => startEditingSource(null)}
                            />
                          </div>
                        ),
                      },
                      {
                        id: "meeting",
                        label: "Call & Meeting Notes",
                        content: (
                          <div className="pt-2">
                            <MeetingNotesEditor
                              editingSource={editingSource}
                              isBusy={isSubmitting}
                              resetKey={workspaceEpoch}
                              onAdd={async (input) => {
                                const ok = await addMeetingNotes(input);
                                if (ok) {
                                  notify({
                                    tone: "success",
                                    title: draft.isBackendSynced
                                      ? "Meeting notes saved to backend."
                                      : "Meeting notes added to draft.",
                                    message: "Marked as freelancer-entered (unverified).",
                                  });
                                }
                                return ok;
                              }}
                              onUpdate={async (sourceId, input) => {
                                const ok = await updateMeetingNotes(sourceId, input);
                                if (ok) {
                                  notify({
                                    tone: "success",
                                    title: "Source updated successfully.",
                                  });
                                }
                                return ok;
                              }}
                              onCancelEdit={() => startEditingSource(null)}
                            />
                          </div>
                        ),
                      },
                    ]}
                  />
                </section>

                <SourceList
                  sources={draft.sources}
                  isBusy={isSubmitting}
                  hasDownstreamResults={Boolean(
                    extraction.runResult ||
                    ambiguity.analysisResult ||
                    clarifications.runResult ||
                    projectBrief.activeBrief
                  )}
                  onEdit={handleEditSource}
                  onRemove={async (sourceId) => {
                    const ok = await removeSource(sourceId);
                    if (ok) {
                      notify({ tone: "info", title: "Source removed." });
                    }
                    return ok;
                  }}
                  onMove={moveSource}
                />

                {draft.isBackendSynced &&
                  (extraction.runResult ||
                    ambiguity.analysisResult ||
                    clarifications.runResult ||
                    projectBrief.activeBrief) && (
                    <div className="flex items-start gap-2.5 rounded-[var(--cf-radius-md)] border border-[var(--cf-info-border)] bg-[var(--cf-info-bg)] p-3.5 text-xs text-[var(--cf-info-text)]">
                      <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                      <p>
                        Editing or removing saved sources preserves your input and automatically
                        marks existing extraction, analysis, clarification, and brief results as
                        stale so you can refresh them when ready.
                      </p>
                    </div>
                  )}

                <div className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--cf-radius-lg)] border border-[var(--cf-border)] bg-[var(--cf-surface)] p-4">
                  <div className="text-xs text-[var(--cf-text-secondary)]">
                    {draftValidation.isValid
                      ? "Project metadata and sources are valid. Proceed to review and complete intake."
                      : "Enter a project title and at least one source to prepare this draft for review."}
                  </div>
                  <Button variant="primary" onClick={handleContinueToReview}>
                    Review Information
                  </Button>
                </div>
              </div>
            ),
          },
          {
            id: "review",
            label: `2. Review Information (${draft.sources.length})`,
            keepMounted: false,
            content: (
              <div className="pt-2">
                <IntakeReviewPanel
                  draft={draft}
                  isSubmitting={isSubmitting}
                  intakeResult={intakeResult}
                  onReturnToEdit={() => setMainTab("capture")}
                  onRefreshFromBackend={async () => {
                    if (draft.isBackendSynced) {
                      const refreshed = await loadProjectFromBackend(draft.project_id);
                      if (refreshed) {
                        notify({ tone: "info", title: "Refreshed from backend" });
                      }
                    }
                  }}
                  onCompleteIntake={async () => {
                    const result = await runCompleteIntake();
                    if (result) {
                      await workflowState.refreshWorkflow();
                      notify({
                        tone: "success",
                        title: "Project intake completed",
                        message: `Status: ${result.workflow_status}`,
                      });
                    }
                  }}
                />
              </div>
            ),
          },
          {
            id: "extract",
            label: "3. Extract Requirements",
            content: (
              <div className="pt-2">
                <ExtractionResultsPanel
                  isBackendSynced={draft.isBackendSynced}
                  sources={draft.sources}
                  runResult={extraction.runResult}
                  isProcessing={extraction.isProcessing}
                  error={extraction.error}
                  isStale={extraction.isStale}
                  onRunExtraction={async () => {
                    const res = await extraction.runExtraction();
                    await workflowState.refreshWorkflow();
                    if (res) {
                      notify({
                        tone: "success",
                        title: `Extracted ${res.candidates.length} candidate requirement(s)`,
                        message: `Provider: ${res.provider} (${res.model})`,
                      });
                    }
                    return res;
                  }}
                  onNavigateToSources={() => setMainTab("capture")}
                  onNavigateToAmbiguity={() => setMainTab("ambiguity")}
                />
              </div>
            ),
          },
          {
            id: "ambiguity",
            label: "4. Analyze Ambiguity",
            content: (
              <div className="pt-2">
                <AmbiguityAnalysisPanel
                  isBackendSynced={draft.isBackendSynced}
                  sources={draft.sources}
                  extractionResult={extraction.runResult}
                  isExtractionStale={extraction.isStale}
                  analysisResult={ambiguity.analysisResult}
                  isProcessing={ambiguity.isProcessing}
                  error={ambiguity.error}
                  isStale={ambiguity.isStale}
                  onRunAnalysis={async () => {
                    const res = await ambiguity.runAnalysis();
                    await workflowState.refreshWorkflow();
                    if (res) {
                      notify({
                        tone: "success",
                        title: `Analyzed ${res.summary.total_requirements} requirement(s)`,
                        message: `${res.summary.missing_count} missing decision(s), ${res.summary.conflict_count} conflict(s)`,
                      });
                    }
                    return res;
                  }}
                  onNavigateToSources={() => setMainTab("capture")}
                  onNavigateToExtraction={() => setMainTab("extract")}
                  onNavigateToClarifications={() => setMainTab("clarifications")}
                />
              </div>
            ),
          },
          {
            id: "clarifications",
            label: "5. Clarify Decisions",
            content: (
              <div className="pt-2">
                <ClarificationWorkspacePanel
                  projectId={draft.isBackendSynced ? draft.project_id : undefined}
                  resetKey={workspaceEpoch}
                  projectTitle={draft.metadata.title}
                  isBackendSynced={draft.isBackendSynced}
                  sources={draft.sources}
                  analysisResult={ambiguity.analysisResult}
                  isAnalysisStale={ambiguity.isStale}
                  runResult={clarifications.runResult}
                  isGenerating={clarifications.isGenerating}
                  savingQuestionIds={clarifications.savingQuestionIds}
                  error={clarifications.error}
                  reconcileError={reconciliation.reconcileError}
                  isStale={clarifications.isStale}
                  onGenerate={async (opts) => {
                    const res = await clarifications.generateQuestions(opts);
                    await workflowState.refreshWorkflow();
                    if (res) {
                      notify({
                        tone: "success",
                        title: `Generated ${res.questions.length} clarification question(s)`,
                        message: `Provider: ${res.provider} (${res.model})`,
                      });
                    }
                    return res;
                  }}
                  onUpdateQuestion={clarifications.patchQuestion}
                  onSubmitResponse={async (questionId, payload) => {
                    const res = await clarifications.recordResponse(questionId, payload);
                    await workflowState.refreshWorkflow();
                    await projectBrief.refreshBriefs();
                    return res;
                  }}
                  onNavigateToSources={() => setMainTab("capture")}
                  onNavigateToAmbiguity={() => setMainTab("ambiguity")}
                  reconcileState={reconciliation.reconcileState}
                  reconcilingIds={reconciliation.reconcilingIds}
                  reviewingIds={reconciliation.reviewingIds}
                  onReconcileQuestion={async (qid) => {
                    const res = await reconciliation.reconcileQuestion(qid);
                    await Promise.all([
                      clarifications.refreshClarifications(),
                      workflowState.refreshWorkflow(),
                    ]);
                    if (res) {
                      notify({
                        tone: "info",
                        title: `Answer interpreted (${res.interpretation.completeness})`,
                        message: `${res.proposals.length} draft proposal(s) generated for human review.`,
                      });
                    }
                    return res;
                  }}
                  onReviewProposal={async (propId, payload) => {
                    const res = await reconciliation.submitProposalReview(propId, payload);
                    await Promise.all([
                      clarifications.refreshClarifications(),
                      workflowState.refreshWorkflow(),
                      projectBrief.refreshBriefs(),
                    ]);
                    if (res) {
                      notify({
                        tone: "info",
                        title: "Proposal review saved",
                        message: res.message,
                      });
                    }
                    return res;
                  }}
                />
              </div>
            ),
          },
          {
            id: "brief",
            label: "6. Project Brief",
            content: (
              <div className="pt-2">
                <ProjectBriefPanel
                  projectTitle={draft.metadata.title}
                  resetKey={workspaceEpoch}
                  isBackendSynced={draft.isBackendSynced}
                  analysisResult={ambiguity.analysisResult}
                  isAnalysisStale={ambiguity.isStale}
                  briefList={projectBrief.briefList}
                  activeBrief={projectBrief.activeBrief}
                  comparison={projectBrief.comparison}
                  isLoading={projectBrief.isLoading}
                  isGenerating={projectBrief.isGenerating}
                  isSaving={projectBrief.isSaving}
                  isComparing={projectBrief.isComparing}
                  error={projectBrief.error}
                  compareError={projectBrief.compareError}
                  onSelectVersion={projectBrief.setSelectedBriefId}
                  onCompareVersions={projectBrief.compareVersions}
                  onClearComparison={projectBrief.clearComparison}
                  onGenerate={async (opts) => {
                    const created = await projectBrief.generate(opts);
                    await workflowState.refreshWorkflow();
                    if (created) {
                      notify({
                        tone: "success",
                        title: `Generated Project Brief v${created.version ?? 1}`,
                        message: `${created.confirmed_deliverables.length} client-approved deliverable(s), ${(created.preliminary_deliverables ?? []).length} preliminary.`,
                      });
                    }
                    return created;
                  }}
                  onSaveEdits={async (briefId, payload) => {
                    const updated = await projectBrief.saveEdits(briefId, payload);
                    await workflowState.refreshWorkflow();
                    return updated;
                  }}
                  onNavigateToSources={() => setMainTab("capture")}
                  onNavigateToClarifications={() => setMainTab("clarifications")}
                />
              </div>
            ),
          },
        ]}
      />

      <Dialog
        open={deleteDialogOpen}
        onClose={() => setDeleteDialogOpen(false)}
        title="Delete Project Draft"
        description={`Delete project '${draft.metadata.title || draft.project_id}' and all its sources from the development backend?`}
        footer={
          <>
            <Button
              variant="outline"
              disabled={isSubmitting}
              onClick={() => setDeleteDialogOpen(false)}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              isLoading={isSubmitting}
              onClick={async () => {
                const deleted = await deleteBackendProject(draft.project_id);
                if (deleted) {
                  pendingInitialLoadRef.current = false;
                  syncedProjectIdRef.current = null;
                  projectCtx?.clearActiveProject();
                  setDeleteDialogOpen(false);
                  setShowProjectErrors(false);
                  setMainTab("capture");
                  setSourceEditorTab("written");
                  setWorkspaceEpoch((n) => n + 1);
                  const cleared = new URLSearchParams(searchParams);
                  cleared.delete("projectId");
                  cleared.delete("tab");
                  cleared.delete("new");
                  setSearchParams(cleared, { replace: true });
                  notify({ tone: "info", title: "Project deleted from backend." });
                }
              }}
            >
              Confirm Delete
            </Button>
          </>
        }
      >
        <p>This removes the project and its sources from the current backend session.</p>
      </Dialog>
    </div>
  );
}
