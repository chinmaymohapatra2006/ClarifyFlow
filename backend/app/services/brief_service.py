"""Server-side orchestration service for Engine 4 Project Brief generation & editing."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from fastapi import status

from app.core.exceptions import AppError
from app.db.base import (
    ProjectRepository,
    RepositoryConflictError,
    RepositoryError,
    RepositoryNotFoundError,
)
from app.db.brief_store import (
    BriefFlightCoordinator,
    BriefStore,
    SupabaseBriefStore,
    get_brief_flight_coordinator,
)
from app.db.clarification_store import ClarificationStore
from app.db.reconciliation_store import ReconciliationStore
from app.engines.brief import BriefGenerationEngine, BriefGenerationInput
from app.engines.brief_document import BriefDocumentBuilder
from app.engines.brief_quality import build_traceability_report, evaluate_brief_quality
from app.engines.brief_templates import build_template_sections
from app.engines.brief_versioning import compare_brief_versions
from app.engines.extraction_prep import compute_source_fingerprint
from app.providers.manager import AIProviderManager
from app.schemas.ambiguity import AmbiguityAnalysisResult
from app.schemas.brief import (
    BriefGenerateRequest,
    BriefListResponse,
    BriefQualityReport,
    BriefRevisionSummary,
    BriefUpdateRequest,
    BriefVersionComparison,
    ProjectBrief,
)
from app.schemas.clarification import ClarificationRunResult
from app.schemas.enums import WorkflowStatus
from app.schemas.reconciliation import WorkingDraftRequirement
from app.services.ambiguity_service import InMemoryAmbiguityRunStore
from app.services.extraction_service import InMemoryExtractionRunStore

logger = logging.getLogger(__name__)


class BriefService:
    """Coordinates authorized Engine 4 brief generation, staleness checks, and draft edits."""

    def __init__(
        self,
        *,
        repository: ProjectRepository,
        extraction_run_store: InMemoryExtractionRunStore,
        ambiguity_run_store: InMemoryAmbiguityRunStore,
        clarification_store: ClarificationStore,
        reconciliation_store: ReconciliationStore,
        brief_store: BriefStore,
        provider_manager: AIProviderManager | None = None,
        flight_coordinator: BriefFlightCoordinator | None = None,
    ) -> None:
        self._repository = repository
        self._extraction_run_store = extraction_run_store
        self._ambiguity_run_store = ambiguity_run_store
        self._clarification_store = clarification_store
        self._reconciliation_store = reconciliation_store
        self._brief_store = brief_store
        self._engine = BriefGenerationEngine(provider_manager)
        self._flights = flight_coordinator or get_brief_flight_coordinator()

    @property
    def _storage_mode(self) -> str:
        return "supabase" if isinstance(self._brief_store, SupabaseBriefStore) else "memory"

    @property
    def _storage_notice(self) -> str:
        if self._storage_mode == "supabase":
            return "Persisted in Supabase PostgreSQL with project-owner Row Level Security."
        return (
            "Temporary session storage: project briefs are not persisted across backend restarts."
        )

    @staticmethod
    def _evaluate_staleness(
        *,
        brief: ProjectBrief,
        current_fp: str,
        project_analysis_stale: bool,
        latest_extraction_id: str | None,
        latest_analysis: AmbiguityAnalysisResult | None,
        clarification_run: ClarificationRunResult | None,
        working_drafts: list[WorkingDraftRequirement],
    ) -> ProjectBrief:
        stale_reasons: list[str] = []
        if brief.is_stale:
            stale_reasons.append(brief.stale_reason or "Marked stale in persistence.")
        if brief.source_fingerprint != current_fp or project_analysis_stale:
            stale_reasons.append("Project sources changed after this brief was generated.")
        if latest_extraction_id is not None and brief.extraction_run_id != latest_extraction_id:
            stale_reasons.append("A newer requirement extraction run exists.")
        if latest_analysis is not None:
            if latest_analysis.is_stale:
                stale_reasons.append("Upstream ambiguity analysis is marked stale.")
            elif brief.analysis_run_id != latest_analysis.analysis_id:
                stale_reasons.append("A newer ambiguity analysis run exists.")
        if (
            clarification_run is not None
            and not clarification_run.is_stale
            and brief.clarification_run_id != clarification_run.clarification_run_id
        ):
            stale_reasons.append("Clarification questions were updated after this brief.")
        if any(d.updated_at > brief.generated_at for d in working_drafts):
            stale_reasons.append("Accepted working-draft changes exist since brief generation.")

        if not stale_reasons:
            return brief

        reason = stale_reasons[0]
        return brief.model_copy(
            update={
                "is_stale": True,
                "status": "stale",
                "stale_reason": reason,
            }
        )

    async def generate_brief(
        self,
        project_id: str,
        payload: BriefGenerateRequest,
        *,
        owner_id: str,
    ) -> ProjectBrief:
        """Assemble authoritative Engine 1-3 records and generate a draft ProjectBrief."""
        try:
            project = await self._repository.get_project(project_id, owner_id=owner_id)
        except RepositoryError as exc:
            raise AppError(
                "Unable to load project for brief generation.",
                code="REPOSITORY_ERROR",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

        if project is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if not project.sources:
            raise AppError(
                "Add at least one client source before generating a project brief.",
                code="SOURCES_REQUIRED",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        current_fp = compute_source_fingerprint(project.sources)

        latest_extraction = await self._extraction_run_store.get_latest_run(owner_id, project_id)
        if latest_extraction is None:
            raise AppError(
                "Run Requirement Extraction (Engine 1) and Ambiguity Analysis (Engine 2) "
                "before generating a project brief.",
                code="EXTRACTION_REQUIRED",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        if (
            latest_extraction.is_stale
            or latest_extraction.source_fingerprint != current_fp
            or project.analysis_stale
        ):
            raise AppError(
                "Project sources changed after extraction. Re-run Engine 1 and Engine 2 before "
                "generating a brief.",
                code="STALE_EXTRACTION_INPUT",
                status_code=status.HTTP_409_CONFLICT,
            )

        latest_analysis = await self._ambiguity_run_store.get_latest_run(owner_id, project_id)
        if latest_analysis is None:
            raise AppError(
                "Run Ambiguity Analysis (Engine 2) before generating a project brief.",
                code="AMBIGUITY_ANALYSIS_REQUIRED",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        if (
            latest_analysis.is_stale
            or latest_analysis.source_fingerprint != current_fp
            or latest_analysis.extraction_run_id != latest_extraction.run_id
        ):
            raise AppError(
                "Ambiguity analysis is stale relative to current extraction/sources. "
                "Re-run Engine 2 before generating a brief.",
                code="STALE_AMBIGUITY_INPUT",
                status_code=status.HTTP_409_CONFLICT,
            )

        clarification_run = await self._clarification_store.get_latest_run(owner_id, project_id)
        if clarification_run is not None and (
            clarification_run.is_stale
            or clarification_run.analysis_run_id != latest_analysis.analysis_id
            or clarification_run.source_fingerprint != current_fp
        ):
            clarification_run = None

        working_drafts = await self._reconciliation_store.list_working_drafts(owner_id, project_id)
        proposals = await self._reconciliation_store.list_proposals(owner_id, project_id)

        # Check idempotent reuse when current non-stale brief matches all upstream states
        existing_briefs = await self._brief_store.list_briefs(owner_id, project_id)
        latest_existing = existing_briefs[0] if existing_briefs else None
        if (
            not payload.force_regenerate
            and latest_existing is not None
            and not latest_existing.is_stale
            and latest_existing.source_fingerprint == current_fp
            and latest_existing.extraction_run_id == latest_extraction.run_id
            and latest_existing.analysis_run_id == latest_analysis.analysis_id
            and latest_existing.clarification_run_id
            == (clarification_run.clarification_run_id if clarification_run else None)
            and latest_existing.ai_wording_used == payload.use_ai_wording
            and not any(d.updated_at > latest_existing.generated_at for d in working_drafts)
        ):
            return self._apply_storage_meta(latest_existing)

        in_flight = self._flights.get_in_flight(
            owner_id, project_id, current_fp, payload.use_ai_wording
        )
        if in_flight is not None:
            shared = await asyncio.shield(in_flight)
            return self._apply_storage_meta(shared.model_copy(update={"reused_in_flight": True}))

        owner_future = self._flights.register_in_flight(
            owner_id, project_id, current_fp, payload.use_ai_wording
        )

        # Preserve prior human section notes & history safely across versions without silent loss
        next_version = (latest_existing.version + 1) if latest_existing is not None else 1
        preserved_notes = dict(latest_existing.section_notes) if latest_existing else {}
        preserved_manual_fields = (
            list(latest_existing.manual_edit_fields) if latest_existing else []
        )
        preserved_revs: list[BriefRevisionSummary] = (
            list(latest_existing.revision_history) if latest_existing else []
        )
        regen_notices: list[str] = []
        if latest_existing is not None and (
            preserved_manual_fields
            or any(r.event_type == "edited" for r in latest_existing.revision_history)
        ):
            edited_label = ", ".join(preserved_manual_fields or ["narrative"])
            regen_notices.append(
                f"Prior manual edits on v{latest_existing.version} ({edited_label}) remain "
                f"preserved safely inside v{latest_existing.version}. Compare versions before "
                "finalizing review."
            )
            preserved_revs.append(
                BriefRevisionSummary(
                    version=latest_existing.version,
                    revision=latest_existing.revision,
                    event_type="regenerated",
                    overview_snapshot=latest_existing.overview,
                    edited_by=owner_id,
                    note=(
                        f"Preserved previous edited brief v{latest_existing.version} "
                        f"prior to generating v{next_version}."
                    ),
                )
            )

        try:
            output = await self._engine.run(
                BriefGenerationInput(
                    project_id=project.project_id,
                    title=project.title,
                    project_category=project.category,
                    project_description=project.description,
                    sources=project.sources,
                    analysis_result=latest_analysis,
                    clarification_run=clarification_run,
                    working_draft_requirements=working_drafts,
                    reconciliation_proposals=proposals,
                    source_fingerprint=current_fp,
                    extraction_run_id=latest_extraction.run_id,
                    analysis_run_id=latest_analysis.analysis_id,
                    clarification_run_id=(
                        clarification_run.clarification_run_id if clarification_run else None
                    ),
                    version=next_version,
                    parent_brief_id=(
                        latest_existing.brief_id if latest_existing is not None else None
                    ),
                    existing_section_notes=preserved_notes,
                    previous_revisions=preserved_revs,
                    manual_edit_fields=preserved_manual_fields,
                    regeneration_notices=regen_notices,
                    use_ai_wording=payload.use_ai_wording,
                )
            )

            generated = self._apply_storage_meta(output.brief)
            if latest_existing is not None and regen_notices:
                diff = compare_brief_versions(latest_existing, generated)
                if diff.affected_manual_edits:
                    generated = generated.model_copy(
                        update={
                            "regeneration_notices": [
                                *regen_notices,
                                (
                                    "Sections updated relative to edited draft: "
                                    f"{', '.join(diff.affected_manual_edits)}."
                                ),
                            ]
                        }
                    )

            # Post-generation concurrency check against deleted/mutated sources
            post_project = await self._repository.get_project(project_id, owner_id=owner_id)
            if post_project is None:
                missing_err = AppError(
                    f"Project '{project_id}' was deleted while brief generation was running.",
                    code="PROJECT_NOT_FOUND",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
                if not owner_future.done():
                    owner_future.set_exception(missing_err)
                raise missing_err

            if (
                compute_source_fingerprint(post_project.sources) != current_fp
                or post_project.revision != project.revision
            ):
                generated = generated.model_copy(
                    update={
                        "is_stale": True,
                        "status": "stale",
                        "stale_reason": (
                            "Project sources changed while brief generation was in progress."
                        ),
                    }
                )

            saved = await self._brief_store.save_brief(owner_id, generated)

            try:
                await self._repository.update_project(
                    post_project.model_copy(
                        update={"workflow_status": WorkflowStatus.DRAFT_BRIEF_AVAILABLE}
                    ),
                    owner_id=owner_id,
                )
            except RepositoryError:
                pass

            if not owner_future.done():
                owner_future.set_result(saved)
            return self._apply_storage_meta(saved)
        except AppError as exc:
            if not owner_future.done():
                owner_future.set_exception(exc)
            raise
        except RepositoryError as exc:
            err = AppError(
                "Unable to persist generated project brief.",
                code="REPOSITORY_ERROR",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
            if not owner_future.done():
                owner_future.set_exception(err)
            raise err from exc
        except Exception as exc:
            logger.exception("Brief generation failed unexpectedly: %s", type(exc).__name__)
            err = AppError(
                "Unexpected error while generating project brief.",
                code="BRIEF_GENERATION_FAILED",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
            if not owner_future.done():
                owner_future.set_exception(err)
            raise err from exc
        except BaseException:
            if not owner_future.done():
                owner_future.cancel()
            raise
        finally:
            self._flights.clear_in_flight(
                owner_id, project_id, current_fp, payload.use_ai_wording, owner_future
            )

    def _apply_storage_meta(self, brief: ProjectBrief) -> ProjectBrief:
        return brief.model_copy(
            update={
                "storage_mode": "supabase" if self._storage_mode == "supabase" else "memory",
                "storage_notice": self._storage_notice,
            }
        )

    async def list_briefs(self, project_id: str, *, owner_id: str) -> BriefListResponse:
        """List saved project briefs for an authorized owner with live staleness evaluation."""
        try:
            project = await self._repository.get_project(project_id, owner_id=owner_id)
        except RepositoryError as exc:
            raise AppError(
                "Unable to verify project access.",
                code="REPOSITORY_ERROR",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

        if project is None:
            raise AppError(
                f"Project '{project_id}' was not found.",
                code="PROJECT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        current_fp = compute_source_fingerprint(project.sources)
        (
            briefs,
            latest_extraction,
            latest_analysis,
            clarification_run,
            working_drafts,
        ) = await asyncio.gather(
            self._brief_store.list_briefs(owner_id, project_id),
            self._extraction_run_store.get_latest_run(owner_id, project_id),
            self._ambiguity_run_store.get_latest_run(owner_id, project_id),
            self._clarification_store.get_latest_run(owner_id, project_id),
            self._reconciliation_store.list_working_drafts(owner_id, project_id),
        )

        evaluated = [
            self._apply_storage_meta(
                self._evaluate_staleness(
                    brief=b,
                    current_fp=current_fp,
                    project_analysis_stale=project.analysis_stale,
                    latest_extraction_id=latest_extraction.run_id if latest_extraction else None,
                    latest_analysis=latest_analysis,
                    clarification_run=clarification_run,
                    working_drafts=working_drafts,
                )
            )
            for b in briefs
        ]
        latest = evaluated[0] if evaluated else None
        return BriefListResponse(
            project_id=project_id,
            is_stale=bool(latest and latest.is_stale),
            stale_reason=latest.stale_reason if latest else None,
            latest_brief=latest,
            items=evaluated,
            storage_mode="supabase" if self._storage_mode == "supabase" else "memory",
            storage_notice=self._storage_notice,
        )

    async def get_brief(
        self, project_id: str, brief_id: str, *, owner_id: str
    ) -> ProjectBrief:
        """Load one specific saved brief version verifying project ownership & staleness."""
        listing = await self.list_briefs(project_id, owner_id=owner_id)
        found = next((b for b in listing.items if b.brief_id == brief_id), None)
        if found is None:
            raise AppError(
                f"Project brief '{brief_id}' was not found.",
                code="BRIEF_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return found

    async def update_brief(
        self,
        project_id: str,
        brief_id: str,
        payload: BriefUpdateRequest,
        *,
        owner_id: str,
    ) -> ProjectBrief:
        """Save allow-listed draft narrative edits using optimistic revision locking."""
        current = await self.get_brief(project_id, brief_id, owner_id=owner_id)
        if current.is_stale:
            raise AppError(
                current.stale_reason
                or "Cannot save edits onto a stale brief. Regenerate a fresh brief version.",
                code="STALE_BRIEF",
                status_code=status.HTTP_409_CONFLICT,
            )
        if current.revision != payload.expected_revision:
            raise AppError(
                f"Brief '{brief_id}' was modified concurrently (expected revision "
                f"{payload.expected_revision}, actual {current.revision}).",
                code="REVISION_CONFLICT",
                status_code=status.HTTP_409_CONFLICT,
            )

        now = datetime.now(UTC)
        edited_fields = set(current.manual_edit_fields)
        updates: dict[str, object] = {
            "revision": current.revision + 1,
            "updated_at": now,
        }
        if payload.overview is not None:
            updates["overview"] = payload.overview.strip()
            edited_fields.add("overview")
        if payload.project_objectives is not None:
            updates["project_objectives"] = list(payload.project_objectives)
            edited_fields.add("project_objectives")
        if payload.target_users is not None:
            updates["target_users"] = payload.target_users.strip()
            edited_fields.add("target_users")
        if payload.timeline is not None:
            updates["timeline"] = payload.timeline.strip()
            edited_fields.add("timeline")
        if payload.section_notes is not None:
            updates["section_notes"] = {
                str(k).strip(): str(v).strip()
                for k, v in payload.section_notes.items()
                if str(k).strip()
            }
            edited_fields.add("section_notes")
        updates["manual_edit_fields"] = sorted(edited_fields)
        if payload.review_status is not None:
            updates["review_status"] = payload.review_status
            if payload.review_status == "reviewed":
                updates["status"] = "reviewed"

        updated_brief = current.model_copy(update=updates)
        _, _, section_blocks = build_template_sections(updated_brief)
        updated_brief = updated_brief.model_copy(update={"section_blocks": section_blocks})

        # Keep quality report, traceability report, and export-ready doc synced with edits
        sources_map: dict[str, object] = {}
        try:
            proj_for_sources = await self._repository.get_project(project_id, owner_id=owner_id)
            if proj_for_sources is not None:
                sources_map = {s.source_id: s for s in proj_for_sources.sources}
        except RepositoryError:
            sources_map = {}

        quality = evaluate_brief_quality(updated_brief, sources_by_id=sources_map or None)  # type: ignore[arg-type]
        traceability = build_traceability_report(updated_brief, sources_by_id=sources_map or None)  # type: ignore[arg-type]
        doc = BriefDocumentBuilder.build(updated_brief, sources_by_id=sources_map or None)  # type: ignore[arg-type]
        updated_brief = updated_brief.model_copy(
            update={
                "quality_report": quality,
                "traceability_report": traceability,
                "document": doc,
            }
        )

        rev_entry = BriefRevisionSummary(
            version=updated_brief.version,
            revision=updated_brief.revision,
            event_type="edited",
            overview_snapshot=updated_brief.overview,
            edited_by=owner_id,
            note="Draft narrative/notes updated by human review.",
            created_at=now,
        )

        try:
            saved = await self._brief_store.update_brief(
                owner_id=owner_id,
                project_id=project_id,
                brief=updated_brief,
                expected_revision=payload.expected_revision,
                revision_entry=rev_entry,
            )
            if payload.review_status == "reviewed":
                proj = await self._repository.get_project(project_id, owner_id=owner_id)
                if proj is not None:
                    await self._repository.update_project(
                        proj.model_copy(update={"workflow_status": WorkflowStatus.BRIEF_REVIEWED}),
                        owner_id=owner_id,
                    )
            return self._apply_storage_meta(saved)
        except RepositoryNotFoundError as exc:
            raise AppError(
                f"Project brief '{brief_id}' was not found.",
                code="BRIEF_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            ) from exc
        except RepositoryConflictError as exc:
            raise AppError(str(exc), code="REVISION_CONFLICT", status_code=409) from exc
        except RepositoryError as exc:
            raise AppError(
                "Unable to update project brief.",
                code="REPOSITORY_ERROR",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

    async def get_brief_quality_report(
        self, project_id: str, brief_id: str, *, owner_id: str
    ) -> BriefQualityReport:
        """Evaluate and return deterministic validation diagnostics for a saved brief."""
        brief = await self.get_brief(project_id, brief_id, owner_id=owner_id)
        project = await self._repository.get_project(project_id, owner_id=owner_id)
        sources_map = {s.source_id: s for s in project.sources} if project else None
        return evaluate_brief_quality(brief, sources_by_id=sources_map)

    async def compare_versions(
        self,
        project_id: str,
        *,
        base_version: int | None = None,
        target_version: int | None = None,
        owner_id: str,
    ) -> BriefVersionComparison:
        """Compare two saved project brief versions for safe regeneration review."""
        listing = await self.list_briefs(project_id, owner_id=owner_id)
        items = sorted(listing.items, key=lambda b: b.version)
        if len(items) < 2:
            raise AppError(
                "At least two saved brief versions are required for comparison.",
                code="INSUFFICIENT_BRIEF_VERSIONS",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        if base_version is not None:
            old_b = next((b for b in items if b.version == base_version), None)
        else:
            old_b = items[-2]

        if target_version is not None:
            new_b = next((b for b in items if b.version == target_version), None)
        else:
            new_b = items[-1]

        if old_b is None or new_b is None:
            raise AppError(
                "Requested brief version was not found for comparison.",
                code="BRIEF_VERSION_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        return compare_brief_versions(old_b, new_b)
