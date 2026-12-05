import type {
  AmbiguityAnalysisResult,
  BriefGenerateRequest,
  BriefListResponse,
  BriefQualityReport,
  BriefUpdateRequest,
  BriefVersionComparison,
  ClarificationQuestionDetailResponse,
  ClarificationQuestionUpdateRequest,
  ClarificationResponseCreateRequest,
  ClarificationResponseSubmitResult,
  ClarificationRunResult,
  ExtractionRunResult,
  IntakeValidationResponse,
  Project,
  ProjectBrief,
  ProjectCreateRequest,
  ProjectListResponse,
  ProjectUpdateRequest,
  ProposalReviewRequest,
  ProposalReviewResult,
  ReconciliationProposal,
  ReconciliationProposalsListResponse,
  ReconciliationRunResult,
  SourceCreateRequest,
  SourceRecord,
  SourceUpdateRequest,
  WorkflowRunStepRequest,
  WorkflowRunStepResult,
  WorkflowStatusResponse,
} from "../types/contracts";
import { apiRequest } from "./client";

export function createProject(payload: ProjectCreateRequest, signal?: AbortSignal): Promise<Project> {
  return apiRequest<Project>("/api/projects", {
    method: "POST",
    body: payload,
    signal,
  });
}

export function listProjects(signal?: AbortSignal): Promise<ProjectListResponse> {
  return apiRequest<ProjectListResponse>("/api/projects", { signal });
}

export function getProject(projectId: string, signal?: AbortSignal): Promise<Project> {
  return apiRequest<Project>(`/api/projects/${encodeURIComponent(projectId)}`, { signal });
}

export function updateProject(
  projectId: string,
  payload: ProjectUpdateRequest,
  signal?: AbortSignal
): Promise<Project> {
  return apiRequest<Project>(`/api/projects/${encodeURIComponent(projectId)}`, {
    method: "PATCH",
    body: payload,
    signal,
  });
}

export function deleteProject(projectId: string, signal?: AbortSignal): Promise<void> {
  return apiRequest<void>(`/api/projects/${encodeURIComponent(projectId)}`, {
    method: "DELETE",
    signal,
  });
}

export function addProjectSource(
  projectId: string,
  payload: SourceCreateRequest,
  signal?: AbortSignal
): Promise<SourceRecord> {
  return apiRequest<SourceRecord>(`/api/projects/${encodeURIComponent(projectId)}/sources`, {
    method: "POST",
    body: payload,
    signal,
  });
}

export function listProjectSources(
  projectId: string,
  signal?: AbortSignal
): Promise<SourceRecord[]> {
  return apiRequest<SourceRecord[]>(`/api/projects/${encodeURIComponent(projectId)}/sources`, {
    signal,
  });
}

export function updateProjectSource(
  projectId: string,
  sourceId: string,
  payload: SourceUpdateRequest,
  signal?: AbortSignal
): Promise<SourceRecord> {
  return apiRequest<SourceRecord>(
    `/api/projects/${encodeURIComponent(projectId)}/sources/${encodeURIComponent(sourceId)}`,
    {
      method: "PATCH",
      body: payload,
      signal,
    }
  );
}

export function deleteProjectSource(
  projectId: string,
  sourceId: string,
  signal?: AbortSignal
): Promise<void> {
  return apiRequest<void>(
    `/api/projects/${encodeURIComponent(projectId)}/sources/${encodeURIComponent(sourceId)}`,
    {
      method: "DELETE",
      signal,
    }
  );
}

export function completeProjectIntake(
  projectId: string,
  signal?: AbortSignal
): Promise<IntakeValidationResponse> {
  return apiRequest<IntakeValidationResponse>(
    `/api/projects/${encodeURIComponent(projectId)}/intake/complete`,
    {
      method: "POST",
      signal,
    }
  );
}

export function extractProjectRequirements(
  projectId: string,
  signal?: AbortSignal
): Promise<ExtractionRunResult> {
  return apiRequest<ExtractionRunResult>(
    `/api/projects/${encodeURIComponent(projectId)}/extract`,
    {
      method: "POST",
      signal,
      timeoutMs: 35000,
    }
  );
}

export function getLatestExtraction(
  projectId: string,
  signal?: AbortSignal
): Promise<ExtractionRunResult> {
  return apiRequest<ExtractionRunResult>(
    `/api/projects/${encodeURIComponent(projectId)}/extract/latest`,
    {
      method: "GET",
      signal,
    }
  );
}

export function analyzeProjectAmbiguity(
  projectId: string,
  signal?: AbortSignal
): Promise<AmbiguityAnalysisResult> {
  return apiRequest<AmbiguityAnalysisResult>(
    `/api/projects/${encodeURIComponent(projectId)}/analyze-ambiguity`,
    {
      method: "POST",
      signal,
      timeoutMs: 35000,
    }
  );
}

export function getLatestAmbiguityAnalysis(
  projectId: string,
  signal?: AbortSignal
): Promise<AmbiguityAnalysisResult> {
  return apiRequest<AmbiguityAnalysisResult>(
    `/api/projects/${encodeURIComponent(projectId)}/analyze-ambiguity/latest`,
    {
      method: "GET",
      signal,
    }
  );
}

export function generateProjectClarifications(
  projectId: string,
  options?: { max_questions?: number; force_regenerate?: boolean },
  signal?: AbortSignal
): Promise<ClarificationRunResult> {
  return apiRequest<ClarificationRunResult>(
    `/api/projects/${encodeURIComponent(projectId)}/clarifications/generate`,
    {
      method: "POST",
      body: options ?? {},
      signal,
      timeoutMs: 35000,
    }
  );
}

export function getProjectClarifications(
  projectId: string,
  signal?: AbortSignal
): Promise<ClarificationRunResult> {
  return apiRequest<ClarificationRunResult>(
    `/api/projects/${encodeURIComponent(projectId)}/clarifications`,
    {
      method: "GET",
      signal,
    }
  );
}

export function getClarificationQuestion(
  projectId: string,
  questionId: string,
  signal?: AbortSignal
): Promise<ClarificationQuestionDetailResponse> {
  return apiRequest<ClarificationQuestionDetailResponse>(
    `/api/projects/${encodeURIComponent(projectId)}/clarifications/${encodeURIComponent(questionId)}`,
    {
      method: "GET",
      signal,
    }
  );
}

export function updateClarificationQuestion(
  projectId: string,
  questionId: string,
  payload: ClarificationQuestionUpdateRequest,
  signal?: AbortSignal
): Promise<ClarificationQuestionDetailResponse> {
  return apiRequest<ClarificationQuestionDetailResponse>(
    `/api/projects/${encodeURIComponent(projectId)}/clarifications/${encodeURIComponent(questionId)}`,
    {
      method: "PATCH",
      body: payload,
      signal,
    }
  );
}

export function submitClarificationResponse(
  projectId: string,
  questionId: string,
  payload: ClarificationResponseCreateRequest,
  signal?: AbortSignal
): Promise<ClarificationResponseSubmitResult> {
  return apiRequest<ClarificationResponseSubmitResult>(
    `/api/projects/${encodeURIComponent(projectId)}/clarifications/${encodeURIComponent(questionId)}/responses`,
    {
      method: "POST",
      body: payload,
      signal,
    }
  );
}

export function reconcileClarificationQuestion(
  projectId: string,
  questionId: string,
  options?: { response_id?: string; force_reconcile?: boolean },
  signal?: AbortSignal
): Promise<ReconciliationRunResult> {
  return apiRequest<ReconciliationRunResult>(
    `/api/projects/${encodeURIComponent(projectId)}/clarifications/${encodeURIComponent(questionId)}/reconcile`,
    {
      method: "POST",
      body: options ?? {},
      signal,
      timeoutMs: 35000,
    }
  );
}

export function listReconciliationProposals(
  projectId: string,
  signal?: AbortSignal
): Promise<ReconciliationProposalsListResponse> {
  return apiRequest<ReconciliationProposalsListResponse>(
    `/api/projects/${encodeURIComponent(projectId)}/reconciliation-proposals`,
    {
      method: "GET",
      signal,
    }
  );
}

export function getReconciliationProposal(
  projectId: string,
  proposalId: string,
  signal?: AbortSignal
): Promise<ReconciliationProposal> {
  return apiRequest<ReconciliationProposal>(
    `/api/projects/${encodeURIComponent(projectId)}/reconciliation-proposals/${encodeURIComponent(proposalId)}`,
    {
      method: "GET",
      signal,
    }
  );
}

export function reviewReconciliationProposal(
  projectId: string,
  proposalId: string,
  payload: ProposalReviewRequest,
  signal?: AbortSignal
): Promise<ProposalReviewResult> {
  return apiRequest<ProposalReviewResult>(
    `/api/projects/${encodeURIComponent(projectId)}/reconciliation-proposals/${encodeURIComponent(proposalId)}/review`,
    {
      method: "POST",
      body: payload,
      signal,
    }
  );
}

export function generateProjectBrief(
  projectId: string,
  payload?: BriefGenerateRequest,
  signal?: AbortSignal
): Promise<ProjectBrief> {
  return apiRequest<ProjectBrief>(
    `/api/projects/${encodeURIComponent(projectId)}/briefs/generate`,
    {
      method: "POST",
      body: payload ?? { use_ai_wording: false, force_regenerate: false },
      signal,
      timeoutMs: 35000,
    }
  );
}

export function listProjectBriefs(
  projectId: string,
  signal?: AbortSignal
): Promise<BriefListResponse> {
  return apiRequest<BriefListResponse>(
    `/api/projects/${encodeURIComponent(projectId)}/briefs`,
    {
      method: "GET",
      signal,
    }
  );
}

export function getProjectBrief(
  projectId: string,
  briefId: string,
  signal?: AbortSignal
): Promise<ProjectBrief> {
  return apiRequest<ProjectBrief>(
    `/api/projects/${encodeURIComponent(projectId)}/briefs/${encodeURIComponent(briefId)}`,
    {
      method: "GET",
      signal,
    }
  );
}

export function updateProjectBrief(
  projectId: string,
  briefId: string,
  payload: BriefUpdateRequest,
  signal?: AbortSignal
): Promise<ProjectBrief> {
  return apiRequest<ProjectBrief>(
    `/api/projects/${encodeURIComponent(projectId)}/briefs/${encodeURIComponent(briefId)}`,
    {
      method: "PATCH",
      body: payload,
      signal,
    }
  );
}

export function getBriefQualityReport(
  projectId: string,
  briefId: string,
  signal?: AbortSignal
): Promise<BriefQualityReport> {
  return apiRequest<BriefQualityReport>(
    `/api/projects/${encodeURIComponent(projectId)}/briefs/${encodeURIComponent(briefId)}/quality`,
    {
      method: "GET",
      signal,
    }
  );
}

export function compareBriefVersions(
  projectId: string,
  baseVersion: number,
  targetVersion: number,
  signal?: AbortSignal
): Promise<BriefVersionComparison> {
  const params = new URLSearchParams({
    base_version: String(baseVersion),
    target_version: String(targetVersion),
  });
  return apiRequest<BriefVersionComparison>(
    `/api/projects/${encodeURIComponent(projectId)}/briefs/compare?${params.toString()}`,
    {
      method: "GET",
      signal,
    }
  );
}

export function getProjectWorkflow(
  projectId: string,
  signal?: AbortSignal
): Promise<WorkflowStatusResponse> {
  return apiRequest<WorkflowStatusResponse>(
    `/api/projects/${encodeURIComponent(projectId)}/workflow`,
    {
      method: "GET",
      signal,
    }
  );
}

export function runWorkflowStep(
  projectId: string,
  payload?: WorkflowRunStepRequest,
  signal?: AbortSignal
): Promise<WorkflowRunStepResult> {
  return apiRequest<WorkflowRunStepResult>(
    `/api/projects/${encodeURIComponent(projectId)}/workflow/run-next`,
    {
      method: "POST",
      body: payload ?? {},
      signal,
      timeoutMs: 40000,
    }
  );
}
