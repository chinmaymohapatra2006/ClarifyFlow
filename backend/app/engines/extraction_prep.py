"""Source validation, fingerprinting, revision collection, and input prep for Engine 1."""

import hashlib
import json
from collections.abc import Sequence

from app.core.exceptions import AppError
from app.prompts.base import sanitize_source_text
from app.schemas.source import MEETING_NOTE_SOURCE_TYPES, SourceRecord
from app.services.source_validation import validate_source_record

MAX_EXTRACTION_INPUT_CHARS = 80_000


def compute_source_fingerprint(sources: Sequence[SourceRecord]) -> str:
    """Compute a deterministic SHA-256 fingerprint over project sources and revisions."""
    canonical_items = [
        {
            "source_id": src.source_id,
            "source_type": str(src.source_type),
            "revision": src.revision,
            "content": src.content,
            "title": src.title,
            "source_date": src.source_date.isoformat() if src.source_date else None,
        }
        for src in sorted(sources, key=lambda s: s.source_id)
    ]
    encoded = json.dumps(canonical_items, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def collect_source_revisions(sources: Sequence[SourceRecord]) -> dict[str, int]:
    """Return a deterministic source_id -> revision mapping for snapshot tracking."""
    return {src.source_id: src.revision for src in sorted(sources, key=lambda s: s.source_id)}


def prepare_extraction_sources(
    project_id: str,
    sources: Sequence[SourceRecord],
    *,
    max_input_chars: int = MAX_EXTRACTION_INPUT_CHARS,
) -> list[tuple[str, str]]:
    """Validate project sources and format them into delimited, provenance-preserving inputs.

    Original SourceRecord objects are never modified and uncertainty phrasing is preserved verbatim.
    """
    if not sources:
        raise AppError(
            "Cannot extract requirements because the project has no saved sources.",
            code="NO_SOURCES_TO_EXTRACT",
            status_code=422,
        )

    budget = max_input_chars if max_input_chars > 0 else MAX_EXTRACTION_INPUT_CHARS
    total_chars = sum(len(src.content) for src in sources)
    if total_chars > budget:
        raise AppError(
            (
                f"Combined source length ({total_chars} characters) exceeds the maximum "
                f"extraction budget ({budget} characters)."
            ),
            code="EXTRACTION_INPUT_TOO_LARGE",
            status_code=422,
        )

    seen_ids: set[str] = set()
    formatted: list[tuple[str, str]] = []

    for src in sources:
        if src.source_id in seen_ids:
            raise AppError(
                f"Duplicate source identifier '{src.source_id}' in extraction input.",
                code="INVALID_EXTRACTION_INPUT",
                status_code=422,
            )
        seen_ids.add(src.source_id)

        if src.project_id != project_id:
            raise AppError(
                f"Source '{src.source_id}' does not belong to project '{project_id}'.",
                code="INVALID_EXTRACTION_INPUT",
                status_code=422,
            )

        validation = validate_source_record(src)
        if not validation.is_valid:
            raise AppError(
                "; ".join(validation.errors),
                code="INVALID_EXTRACTION_INPUT",
                status_code=422,
            )

        provenance_label = (
            "FREELANCER_MEETING_NOTES (unverified)"
            if src.source_type in MEETING_NOTE_SOURCE_TYPES
            else f"WRITTEN_CLIENT_SOURCE ({src.client_confirmation})"
        )
        header_lines = [
            f"[METADATA] source_id={src.source_id} | source_type={src.source_type.value} "
            f"| provenance={provenance_label} | entered_by={sanitize_source_text(src.entered_by)} "
            f"| revision={src.revision} | created_at={src.created_at.isoformat()}"
        ]
        if src.title:
            header_lines.append(f"[SOURCE_TITLE] {sanitize_source_text(src.title)}")
        if src.source_date:
            header_lines.append(f"[SOURCE_DATE] {src.source_date.date().isoformat()}")
        header_lines.append("[VERBATIM_TEXT]")
        header_lines.append(src.content)

        formatted.append((src.source_id, "\n".join(header_lines)))

    return formatted
