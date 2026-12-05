# ClarifyFlow — Backend REST API Reference

Base URL Prefix: `/api`  
Interactive OpenAPI Docs: `/docs` and `/redoc` (enabled in `development`/`staging`/`test`; disabled by default when `ENVIRONMENT=production`).  
Consistent Error Envelope (`APIErrorResponse`):
```json
{
  "error": {
    "code": "STRING_ERROR_CODE",
    "message": "Human-readable error explanation.",
    "details": {}
  }
}
```
All `/api/projects/**` routes require a valid `Authorization: Bearer <supabase_jwt>` header when `STORAGE_BACKEND=supabase`, validate path IDs (`^[A-Za-z0-9_-]{1,64}$`), and apply per-user sliding-window rate limits (`read`, `write`, `ai` tiers returning `429 RATE_LIMIT_EXCEEDED` with `Retry-After`).

---

## 1. Health & Runtime Configuration

| Method | Path | Auth | Purpose | Response Schema | Key Errors |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/health` | Public | Liveness probe returning service name and version without secrets | `HealthResponse` | — |
| `GET` | `/api/health/ready` | Public | Safe readiness status (`storage_backend`, `auth_configured`, `rate_limit_enabled`) | `ReadinessResponse` | — |
| `GET` | `/api/config/storage-mode` | Public | Advertises `memory` vs `supabase` persistence and `auth_required` flag | `StorageModeResponse` | — |
| `GET` | `/api/health/ai` | Bearer JWT in `production`/`staging`; public in `development`/`test` | Non-secret AI provider configuration status (`live_verified=false`) | `AIHealthStatusResponse` | `401 UNAUTHORIZED` |

---

## 2. Projects

| Method | Path | Purpose | Request Schema | Response Schema | Key Errors |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/projects` | Create project with up to 25 optional initial sources | `ProjectCreateRequest` | `ProjectResponse` (`201`) | `401`, `413`, `422 INVALID_CATEGORY`, `429` |
| `GET` | `/api/projects` | List lightweight summaries for owned projects (blocked in prod/non-dev memory mode) | — | `ProjectListResponse` | `401`, `403`, `429` |
| `GET` | `/api/projects/{project_id}` | Retrieve an owned project and its sources | — | `ProjectResponse` | `401`, `404 PROJECT_NOT_FOUND`, `422` |
| `PATCH` | `/api/projects/{project_id}` | Update title, description, or category with optional `expected_revision` | `ProjectUpdateRequest` | `ProjectResponse` | `404`, `409 CONFLICT`, `422` |
| `DELETE` | `/api/projects/{project_id}` | Delete an owned project and cascade child records | — | `204 No Content` | `404`, `422` |

---

## 3. Sources & Intake Validation

| Method | Path | Purpose | Request Schema | Response Schema | Key Errors |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/projects/{project_id}/sources` | Attach written message, email, or call/meeting notes (max 25/project) | `SourceCreateRequest` | `SourceResponse` (`201`) | `400 INVALID_SOURCE_PROVENANCE`, `404`, `422 SOURCE_LIMIT_EXCEEDED` |
| `GET` | `/api/projects/{project_id}/sources` | List all sources attached to an owned project | — | `list[SourceResponse]` | `404`, `422` |
| `PATCH` | `/api/projects/{project_id}/sources/{source_id}` | Edit a source with optimistic revision check; marks downstream analysis stale | `SourceUpdateRequest` | `SourceResponse` | `400`, `404`, `409 SOURCE_REVISION_CONFLICT` |
| `DELETE` | `/api/projects/{project_id}/sources/{source_id}` | Remove a source and re-evaluate workflow status | — | `204 No Content` | `404` |
| `POST` | `/api/projects/{project_id}/intake/complete` | Validate source readiness and advance project intake status | — | `IntakeValidationResponse` | `404`, `422 SOURCES_REQUIRED` |

---

## 4. Engine 1 — Requirement Extraction

| Method | Path | Rate Tier | Purpose | Response Schema | Key Errors |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/projects/{project_id}/extract` | `ai` | Extract evidence-backed candidate requirements via orchestrator | `ExtractionRunResult` | `404`, `409 CONCURRENT_WORKFLOW_OPERATION`, `422 NO_SOURCES_TO_EXTRACT`, `429`, `503` |
| `GET` | `/api/projects/{project_id}/extract/latest` | `read` | Fetch latest Engine 1 run with live staleness check | `ExtractionRunResult` | `404 EXTRACTION_NOT_FOUND` |

---

## 5. Engine 2 — Ambiguity Detection

| Method | Path | Rate Tier | Purpose | Response Schema | Key Errors |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/projects/{project_id}/analyze-ambiguity` | `ai` | Classify clarity, missing decisions, and conflicts from valid Engine 1 run | `AmbiguityAnalysisResult` | `404`, `409 STALE_EXTRACTION_INPUT`, `422 EXTRACTION_REQUIRED`, `429`, `503` |
| `GET` | `/api/projects/{project_id}/analyze-ambiguity/latest` | `read` | Fetch latest Engine 2 analysis with live staleness check | `AmbiguityAnalysisResult` | `404 AMBIGUITY_ANALYSIS_NOT_FOUND` |

---

## 6. Engine 3 — Clarifications, Decision Ownership, & Reconciliation

| Method | Path | Rate Tier | Purpose | Request / Query Schema | Response Schema | Key Errors |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/projects/{project_id}/clarifications/generate` | `ai` | Generate prioritized, deduplicated clarification questions | Optional `ClarificationGenerateRequest` | `ClarificationRunResult` | `409 STALE_AMBIGUITY_INPUT`, `422 AMBIGUITY_ANALYSIS_REQUIRED`, `429`, `503` |
| `GET` | `/api/projects/{project_id}/clarifications` | `read` | Retrieve latest Engine 3 clarification run & questions | — | `ClarificationRunResult` | `404 CLARIFICATIONS_NOT_FOUND` |
| `GET` | `/api/projects/{project_id}/clarifications/{question_id}` | `read` | Inspect one question, its `DecisionRecord`, and answers | — | `ClarificationQuestionDetailResponse` | `404 QUESTION_NOT_FOUND` |
| `PATCH` | `/api/projects/{project_id}/clarifications/{question_id}` | `write` | Update question text, readiness, defer status, or Decision Ownership (`developer_proposes`, etc.) | `ClarificationQuestionUpdateRequest` | `ClarificationQuestionDetailResponse` | `400`, `404`, `409`, `422` |
| `POST` | `/api/projects/{project_id}/clarifications/{question_id}/responses` | `write` | Record answer/decision choice with explicit source provenance | `ClarificationResponseCreateRequest` | `ClarificationResponseSubmitResult` (`201`) | `400`, `404`, `422` |
| `POST` | `/api/projects/{project_id}/clarifications/{question_id}/reconcile` | `ai` | Interpret recorded response(s) and generate non-approved draft change proposals | Optional `ReconcileQuestionRequest` | `ReconciliationRunResult` | `409 STALE_CLARIFICATIONS`, `422 RESPONSE_REQUIRED`, `429`, `503` |
| `GET` | `/api/projects/{project_id}/reconciliation-proposals` | `read` | List proposals, working drafts, revisions, and interpretations | — | `ReconciliationProposalsListResponse` | `404` |
| `GET` | `/api/projects/{project_id}/reconciliation-proposals/{proposal_id}` | `read` | Retrieve single proposal with live staleness check | — | `ReconciliationProposal` | `404 PROPOSAL_NOT_FOUND` |
| `POST` | `/api/projects/{project_id}/reconciliation-proposals/{proposal_id}/review` | `write` | Apply human review (`accept_for_draft`, `reject`, `defer_review`) with `expected_revision` | `ProposalReviewRequest` | `ProposalReviewResult` | `409 REVISION_CONFLICT` / `STALE_PROPOSAL` |

---

## 7. Engine 4 — Project Briefs

| Method | Path | Rate Tier | Purpose | Request / Query Schema | Response Schema | Key Errors |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/projects/{project_id}/briefs/generate` | `ai` | Generate deterministic evidence-linked draft `ProjectBrief` (optional AI wording) | Optional `BriefGenerateRequest` | `ProjectBrief` | `409`, `422 EXTRACTION_REQUIRED`, `429`, `503` |
| `GET` | `/api/projects/{project_id}/briefs` | `read` | List saved brief versions (`latest_brief` + `items`) | — | `BriefListResponse` | `404` |
| `GET` | `/api/projects/{project_id}/briefs/compare` | `read` | Compare two saved brief versions | Query `base_version`, `target_version` (`>= 1`) | `BriefVersionComparison` | `404 BRIEF_NOT_FOUND` |
| `GET` | `/api/projects/{project_id}/briefs/{brief_id}` | `read` | Retrieve one saved brief version | — | `ProjectBrief` | `404 BRIEF_NOT_FOUND` |
| `PATCH` | `/api/projects/{project_id}/briefs/{brief_id}` | `write` | Save allow-listed narrative & `section_notes` edits with `expected_revision` | `BriefUpdateRequest` | `ProjectBrief` | `409 STALE_BRIEF` / `REVISION_CONFLICT`, `422` |
| `GET` | `/api/projects/{project_id}/briefs/{brief_id}/quality` | `read` | Inspect deterministic completeness & traceability diagnostics | — | `BriefQualityReport` | `404 BRIEF_NOT_FOUND` |

---

## 8. Workflow Orchestrator

| Method | Path | Rate Tier | Purpose | Request Schema | Response Schema | Key Errors |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/projects/{project_id}/workflow` | `read` | Evaluate server-authoritative stage readiness, runs, and contextual next actions | — | `WorkflowStatusResponse` | `404` |
| `POST` | `/api/projects/{project_id}/workflow/run-next` | `ai` | Execute next ready stage or requested `target_stage` under active lock guard | Optional `WorkflowRunStepRequest` | `WorkflowRunStepResult` | `409 CONCURRENT_WORKFLOW_OPERATION` / `NO_PENDING_WORKFLOW_STEP`, `422 PREREQUISITE_BLOCKED`, `429` |
