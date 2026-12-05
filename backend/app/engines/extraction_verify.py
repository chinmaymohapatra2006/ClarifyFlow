"""Deterministic evidence verification, anchor confidence, and semantic audit for Engine 1.

Character Offset Convention:
    `start_offset` and `end_offset` are Python 0-based Unicode code-point indices into
    `SourceRecord.content` (slice `content[start_offset:end_offset] == quoted_text`).
    When a short phrase or exact quotation repeats inside the same source, offsets are
    left unset (`anchor_confidence = "ambiguous_repeated"`) and `requires_human_review`
    is flagged so consumers never highlight an arbitrary wrong occurrence.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from app.engines.extraction_semantic import audit_candidate_semantics
from app.schemas.enums import ApprovalState, ReviewStatus
from app.schemas.evidence import EvidenceRecord
from app.schemas.extraction import (
    AnchorConfidence,
    ExtractionCandidate,
    ExtractionEvidenceItem,
    LLMExtractionResponse,
)
from app.schemas.source import SourceRecord
from app.services.evidence_verification import verify_evidence_record


def _find_exact_codepoint_matches(source_text: str, quote: str) -> list[tuple[int, int]]:
    """Return all non-overlapping 0-based Unicode code-point offset spans matching quote."""
    if not quote:
        return []
    spans: list[tuple[int, int]] = []
    start = 0
    step = len(quote)
    while True:
        idx = source_text.find(quote, start)
        if idx == -1:
            break
        spans.append((idx, idx + len(quote)))
        start = idx + step
    return spans


def _count_case_insensitive_occurrences(source_text: str, quote: str) -> int:
    if not quote.strip():
        return 0
    return len(re.findall(re.escape(quote), source_text, re.IGNORECASE))


def verify_and_normalize_candidates(
    project_id: str,
    llm_output: LLMExtractionResponse,
    sources_by_id: Mapping[str, SourceRecord],
) -> tuple[list[ExtractionCandidate], list[str], list[str]]:
    """Verify every LLM candidate's quotes, offsets, and conservative semantic support.

    Returns:
        (accepted_candidates, rejected_candidate_notes, validation_warnings)
    """
    accepted: list[ExtractionCandidate] = []
    rejected: list[str] = []
    warnings: list[str] = list(llm_output.warnings)

    req_counter = 0
    evd_counter = 0

    for raw_candidate in llm_output.candidates:
        verified_evidence: list[ExtractionEvidenceItem] = []
        candidate_warnings: list[str] = []

        prospective_req_id = f"REQ-{req_counter + 1:03d}"

        for raw_ev in raw_candidate.evidence:
            source = sources_by_id.get(raw_ev.source_id)
            exact_spans = (
                _find_exact_codepoint_matches(source.content, raw_ev.quoted_text)
                if source is not None
                else []
            )
            ci_count = (
                _count_case_insensitive_occurrences(source.content, raw_ev.quoted_text)
                if source is not None and len(raw_ev.quoted_text.strip()) <= 32
                else len(exact_spans)
            )

            short_ambiguous_repeat = (
                len(exact_spans) == 1
                and len(raw_ev.quoted_text.split()) <= 2
                and ci_count > 1
            )
            is_ambiguous = len(exact_spans) > 1 or short_ambiguous_repeat
            occurrence_count = max(len(exact_spans), ci_count) if is_ambiguous else len(exact_spans)

            start_offset: int | None = None
            end_offset: int | None = None
            anchor_confidence: AnchorConfidence = "unresolved"
            extra_reasons: list[str] = []

            if len(exact_spans) == 1 and not short_ambiguous_repeat:
                start_offset, end_offset = exact_spans[0]
                anchor_confidence = "exact_unique"
            elif is_ambiguous:
                anchor_confidence = "ambiguous_repeated"
                extra_reasons.append(
                    f"Quoted text appears {occurrence_count} times in source '{raw_ev.source_id}'; "
                    "verify intended occurrence."
                )

            evd_counter += 1
            ev_id = f"EVD-{evd_counter:03d}"
            ev_record = EvidenceRecord(
                evidence_id=ev_id,
                requirement_id=prospective_req_id,
                source_id=raw_ev.source_id,
                quoted_text=raw_ev.quoted_text,
                start_offset=start_offset,
                end_offset=end_offset,
            )

            verification = verify_evidence_record(ev_record, sources_by_id)
            if not verification.is_valid or verification.verified_record is None or source is None:
                reason_text = "; ".join(verification.reasons) or "Evidence failed verification."
                candidate_warnings.append(
                    f"Rejected evidence for source '{raw_ev.source_id}': {reason_text}"
                )
                continue

            combined_reasons = list(dict.fromkeys([*verification.reasons, *extra_reasons]))
            candidate_warnings.extend(extra_reasons)

            verified_evidence.append(
                ExtractionEvidenceItem(
                    evidence=verification.verified_record,
                    source_type=source.source_type,
                    evidence_origin=source.evidence_origin,
                    client_confirmation=source.client_confirmation,
                    source_revision=source.revision,
                    requires_human_review=verification.requires_human_review or is_ambiguous,
                    verification_reasons=combined_reasons,
                    occurrence_count=max(occurrence_count, 1),
                    is_ambiguous_occurrence=is_ambiguous,
                    anchor_confidence=anchor_confidence,
                )
            )

        if not verified_evidence:
            rejected_msg = (
                f"Rejected unsupported candidate '{raw_candidate.title}': "
                "no quoted evidence matched the original project sources."
            )
            rejected.append(rejected_msg)
            warnings.append(rejected_msg)
            continue

        semantic_audit = audit_candidate_semantics(
            title=raw_candidate.title.strip(),
            description=raw_candidate.description.strip(),
            category=raw_candidate.extraction_category,
            scope_type=raw_candidate.scope_type,
            stated_actor=raw_candidate.stated_actor,
            evidence_items=verified_evidence,
            sources_by_id=sources_by_id,
        )
        if semantic_audit.rejected:
            reason = semantic_audit.rejection_reason or (
                f"Rejected candidate '{raw_candidate.title}' due to semantic mismatch."
            )
            rejected.append(reason)
            warnings.append(reason)
            continue

        merged_warnings = list(dict.fromkeys([*candidate_warnings, *semantic_audit.warnings]))
        needs_review = (
            semantic_audit.needs_human_review
            or raw_candidate.is_potential_conflict
            or bool(merged_warnings)
        )
        req_counter += 1
        warnings.extend(merged_warnings)

        accepted.append(
            ExtractionCandidate(
                candidate_id=prospective_req_id,
                project_id=project_id,
                title=raw_candidate.title.strip(),
                description=raw_candidate.description.strip(),
                extraction_category=raw_candidate.extraction_category,
                scope_type=raw_candidate.scope_type,
                stated_actor=raw_candidate.stated_actor,
                review_status=ReviewStatus.PENDING_REVIEW,
                approval_state=ApprovalState.NOT_APPROVED,
                validation_outcome="needs_review" if needs_review else "valid",
                needs_human_review=needs_review,
                evidence=verified_evidence,
                has_valid_evidence=True,
                is_potential_conflict=raw_candidate.is_potential_conflict,
                conflict_note=raw_candidate.conflict_note,
                validation_warnings=merged_warnings,
            )
        )

    return accepted, rejected, list(dict.fromkeys(warnings))
