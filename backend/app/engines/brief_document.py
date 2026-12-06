"""Export-ready BriefDocumentBuilder, BriefMarkdownRenderer, and BriefPlainTextRenderer."""

from __future__ import annotations

import re

from app.schemas.brief import (
    BriefDocumentBlock,
    BriefDocumentItem,
    BriefDocumentSection,
    ExportReadyBriefDocument,
    ProjectBrief,
)
from app.schemas.source import SourceRecord

BRIEF_DOCUMENT_VERSION = "brief-doc-v1"

_RAW_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _sanitize_doc_text(value: str) -> str:
    """Strip unsafe inline HTML brackets without mangling Unicode or ordinary symbols."""
    cleaned = _RAW_HTML_TAG_RE.sub("", value or "")
    return re.sub(r"\s+", " ", cleaned).strip()


def _md_escape(value: str) -> str:
    """Escape characters that could break Markdown structure while keeping readable copy."""
    text = _sanitize_doc_text(value)
    return text.replace("<", "&lt;").replace(">", "&gt;")


class BriefDocumentBuilder:
    """Converts validated ProjectBrief into a format-independent ExportReadyBriefDocument AST."""

    @staticmethod
    def build(
        brief: ProjectBrief,
        *,
        sources_by_id: dict[str, SourceRecord] | None = None,
    ) -> ExportReadyBriefDocument:
        src_title_map: dict[str, str] = {}
        for link in brief.evidence_links:
            if link.source_id not in src_title_map:
                src_title_map[link.source_id] = link.source_title or link.source_type
        if sources_by_id:
            for sid, src in sources_by_id.items():
                src_title_map[sid] = src.title or src.source_type

        def titles_for(sids: list[str]) -> list[str]:
            return [src_title_map[s] for s in sids if s in src_title_map]

        status_label = (
            "Stale Draft — Regeneration Recommended"
            if brief.status == "stale" or brief.is_stale
            else (
                "Draft Reviewed Internally (Client Approval Pending)"
                if brief.review_status == "reviewed"
                else "Draft — Pending Review"
            )
        )

        sections: list[BriefDocumentSection] = []
        blocks_meta = brief.section_blocks or []
        order_lookup = {b.section_key: (b.section_number, b.title) for b in blocks_meta}

        def add_sec(
            section_id: str,
            default_num: int,
            default_heading: str,
            editable: bool,
            blocks: list[BriefDocumentBlock],
            *,
            visible: bool = True,
        ) -> None:
            if not visible:
                return
            num, heading = order_lookup.get(section_id, (default_num, default_heading))
            sec_blocks = list(blocks)
            note_txt = _sanitize_doc_text((brief.section_notes or {}).get(section_id) or "")
            if note_txt:
                sec_blocks.append(
                    BriefDocumentBlock(
                        block_id=f"blk-note-{section_id}",
                        block_type="paragraph",
                        text=f"Section Note: {note_txt}",
                    )
                )
            sections.append(
                BriefDocumentSection(
                    section_id=section_id,
                    section_number=num,
                    heading=heading,
                    editable=editable,
                    blocks=sec_blocks,
                )
            )

        # 1. Project Information
        add_sec(
            "project_information",
            1,
            "Project Information",
            False,
            [
                BriefDocumentBlock(
                    block_id="blk-info",
                    block_type="metadata_list",
                    items=[
                        BriefDocumentItem(title="Project Title", body=brief.title),
                        BriefDocumentItem(title="Category", body=brief.project_category),
                        BriefDocumentItem(
                            title="Document Version",
                            body=f"v{brief.version} (Revision {brief.revision})",
                        ),
                        BriefDocumentItem(
                            title="Draft Status",
                            body=f"{status_label} | Approval: {brief.approval_state}",
                        ),
                    ],
                )
            ],
        )

        # 2. Project Overview
        add_sec(
            "project_overview",
            2,
            "Project Overview",
            True,
            [
                BriefDocumentBlock(
                    block_id="blk-overview",
                    block_type="paragraph",
                    text=_sanitize_doc_text(brief.overview) or "To be confirmed.",
                )
            ],
        )

        # 3. Project Objectives
        add_sec(
            "project_objectives",
            3,
            "Project Objectives",
            True,
            [
                BriefDocumentBlock(
                    block_id="blk-objectives",
                    block_type="bullet_list",
                    items=(
                        [
                            BriefDocumentItem(title=_sanitize_doc_text(obj))
                            for obj in brief.project_objectives
                        ]
                        if brief.project_objectives
                        else [BriefDocumentItem(title="To be confirmed.")]
                    ),
                )
            ],
        )

        # 4. Target Users
        add_sec(
            "target_users",
            4,
            "Target Users",
            True,
            [
                BriefDocumentBlock(
                    block_id="blk-users",
                    block_type="paragraph",
                    text=_sanitize_doc_text(brief.target_users) or "To be confirmed.",
                )
            ],
        )

        # 5. Supported Scope Summary
        add_sec(
            "project_scope",
            5,
            "Supported Scope Summary",
            False,
            [
                BriefDocumentBlock(
                    block_id="blk-scope-summary",
                    block_type="paragraph",
                    text=(
                        f"{len(brief.confirmed_deliverables)} client-approved deliverable(s); "
                        f"{len(brief.preliminary_deliverables)} supported deliverable(s) awaiting "
                        f"approval; {len(brief.pending_scope)} unclear or pending item(s)."
                    ),
                )
            ],
        )

        # 6. Functional Requirements
        add_sec(
            "functional_requirements",
            6,
            "Functional Requirements",
            False,
            [
                BriefDocumentBlock(
                    block_id="blk-functional",
                    block_type="bullet_list",
                    items=(
                        [
                            BriefDocumentItem(
                                title=_sanitize_doc_text(r.title),
                                body=_sanitize_doc_text(r.description),
                                status_label=str(r.approval_state),
                                evidence_count=len(r.evidence_ids),
                                source_titles=titles_for(r.source_ids),
                            )
                            for r in brief.functional_requirements
                        ]
                        if brief.functional_requirements
                        else [
                            BriefDocumentItem(
                                title="No confirmed functional requirements finalized yet."
                            )
                        ]
                    ),
                )
            ],
        )

        # 7. Non-Functional Requirements
        add_sec(
            "non_functional_requirements",
            7,
            "Non-Functional & Quality Requirements",
            False,
            [
                BriefDocumentBlock(
                    block_id="blk-nfr",
                    block_type="bullet_list",
                    items=[
                        BriefDocumentItem(
                            title=_sanitize_doc_text(r.title),
                            body=_sanitize_doc_text(r.description),
                            status_label=str(r.approval_state),
                            evidence_count=len(r.evidence_ids),
                        )
                        for r in brief.non_functional_requirements
                    ],
                )
            ],
            visible=len(brief.non_functional_requirements) > 0,
        )

        # 8. Technical & Budget Constraints
        add_sec(
            "technical_constraints",
            8,
            "Technical Constraints & Integrations",
            False,
            [
                BriefDocumentBlock(
                    block_id="blk-constraints",
                    block_type="bullet_list",
                    items=[
                        BriefDocumentItem(
                            title=c.constraint_type,
                            body=_sanitize_doc_text(c.statement),
                            status_label="To be confirmed" if c.requires_confirmation else "Stated",
                        )
                        for c in brief.technical_constraints
                    ],
                )
            ],
            visible=len(brief.technical_constraints) > 0,
        )

        # 9. Deliverables Checklist (Strict Client-Approved vs Preliminary separation)
        approved_items = (
            [
                BriefDocumentItem(
                    title=_sanitize_doc_text(d.title),
                    body=_sanitize_doc_text(d.description),
                    status_label="Client Approved",
                    evidence_count=len(d.evidence_ids),
                    source_titles=titles_for(d.source_ids),
                )
                for d in brief.confirmed_deliverables
            ]
            if brief.confirmed_deliverables
            else [
                BriefDocumentItem(
                    title="None yet",
                    body="No requirements currently satisfy full client approval eligibility.",
                    status_label="Empty",
                )
            ]
        )
        prelim_items = [
            BriefDocumentItem(
                title=_sanitize_doc_text(d.title),
                body=_sanitize_doc_text(d.description),
                status_label="Supported — Awaiting Approval",
                evidence_count=len(d.evidence_ids),
                source_titles=titles_for(d.source_ids),
            )
            for d in brief.preliminary_deliverables
        ]
        deliv_blocks = [
            BriefDocumentBlock(
                block_id="blk-deliv-approved",
                block_type="deliverable_checklist",
                status_label="Client-Approved Deliverables",
                items=approved_items,
            )
        ]
        if prelim_items:
            deliv_blocks.append(
                BriefDocumentBlock(
                    block_id="blk-deliv-prelim",
                    block_type="deliverable_checklist",
                    status_label="Supported Scope Awaiting Approval",
                    items=prelim_items,
                )
            )
        add_sec("deliverables_checklist", 9, "Deliverables Checklist", False, deliv_blocks)

        # 10. Client Responsibilities
        add_sec(
            "client_responsibilities",
            10,
            "Client Responsibilities",
            False,
            [
                BriefDocumentBlock(
                    block_id="blk-client-resp",
                    block_type="responsibility_list",
                    items=(
                        [
                            BriefDocumentItem(
                                title=_sanitize_doc_text(r.statement),
                                owner_label="Client",
                                status_label=(
                                    "Confirmation pending" if r.requires_confirmation else "Stated"
                                ),
                            )
                            for r in brief.client_responsibilities
                        ]
                        if brief.client_responsibilities
                        else [BriefDocumentItem(title="None explicitly assigned.")]
                    ),
                )
            ],
        )

        # 11. Developer Responsibilities
        add_sec(
            "developer_responsibilities",
            11,
            "Developer Responsibilities",
            False,
            [
                BriefDocumentBlock(
                    block_id="blk-dev-resp",
                    block_type="responsibility_list",
                    items=(
                        [
                            BriefDocumentItem(
                                title=_sanitize_doc_text(r.statement),
                                owner_label="Developer",
                                status_label=(
                                    "Confirmation pending" if r.requires_confirmation else "Stated"
                                ),
                            )
                            for r in brief.developer_responsibilities
                        ]
                        if brief.developer_responsibilities
                        else [
                            BriefDocumentItem(
                                title="Covered under confirmed implementation scope once approved."
                            )
                        ]
                    ),
                )
            ],
        )

        # 12. Timeline & Milestones
        add_sec(
            "timeline",
            12,
            "Timeline & Milestones",
            True,
            [
                BriefDocumentBlock(
                    block_id="blk-timeline",
                    block_type="paragraph",
                    text=_sanitize_doc_text(brief.timeline) or "To be confirmed.",
                )
            ],
        )

        # 13. Explicit Exclusions
        add_sec(
            "explicit_exclusions",
            13,
            "Explicit Exclusions",
            False,
            [
                BriefDocumentBlock(
                    block_id="blk-exclusions",
                    block_type="bullet_list",
                    items=[
                        BriefDocumentItem(
                            title=_sanitize_doc_text(ex.title),
                            body=_sanitize_doc_text(ex.description),
                            status_label="Excluded",
                        )
                        for ex in brief.explicit_exclusions
                    ],
                )
            ],
            visible=len(brief.explicit_exclusions) > 0,
        )

        # 14. Tentative & Future Scope
        add_sec(
            "tentative_future_scope",
            14,
            "Tentative & Future Scope",
            False,
            [
                BriefDocumentBlock(
                    block_id="blk-tentative",
                    block_type="bullet_list",
                    items=[
                        BriefDocumentItem(
                            title=_sanitize_doc_text(t.title),
                            body=_sanitize_doc_text(t.description),
                            status_label="Tentative — Not Approved",
                        )
                        for t in brief.tentative_future_scope
                    ],
                )
            ],
            visible=len(brief.tentative_future_scope) > 0,
        )

        # 15. Pending Decisions & Open Questions
        add_sec(
            "pending_decisions",
            15,
            "Pending Decisions & Open Questions",
            False,
            [
                BriefDocumentBlock(
                    block_id="blk-pending",
                    block_type="decision_list",
                    items=[
                        BriefDocumentItem(
                            title=_sanitize_doc_text(d.title),
                            body=_sanitize_doc_text(d.reason),
                            status_label=d.decision_status,
                            owner_label=str(d.decision_owner),
                            priority=str(d.priority),
                        )
                        for d in brief.unresolved_decisions
                    ],
                )
            ],
            visible=len(brief.unresolved_decisions) > 0,
        )

        # 16. Conflicts Requiring Review
        add_sec(
            "conflicts",
            16,
            "Conflicts Requiring Review",
            False,
            [
                BriefDocumentBlock(
                    block_id="blk-conflicts",
                    block_type="conflict_list",
                    items=[
                        BriefDocumentItem(
                            title=_sanitize_doc_text(c.title),
                            body=_sanitize_doc_text(c.description),
                            status_label="Unresolved Conflict",
                            priority=str(c.priority),
                        )
                        for c in brief.conflicts
                    ],
                )
            ],
            visible=len(brief.conflicts) > 0,
        )

        # 17. Developer Proposals & Unapproved Assumptions
        add_sec(
            "assumptions_and_proposals",
            17,
            "Developer Proposals & Assumptions",
            False,
            [
                BriefDocumentBlock(
                    block_id="blk-proposals",
                    block_type="bullet_list",
                    items=[
                        BriefDocumentItem(
                            title=_sanitize_doc_text(p.title),
                            body=_sanitize_doc_text(p.proposed_value),
                            status_label=str(p.approval_state),
                            owner_label=str(p.decision_owner),
                        )
                        for p in brief.assumptions_and_proposals
                    ],
                )
            ],
            visible=len(brief.assumptions_and_proposals) > 0,
        )

        # 18. Review & Approval Status
        add_sec(
            "review_and_approval",
            18,
            "Review & Approval Status",
            False,
            [
                BriefDocumentBlock(
                    block_id="blk-approval",
                    block_type="paragraph",
                    text=(
                        f"Internal Review: {brief.review_status} · Client Approval: "
                        f"{brief.approval_state}. "
                        "Draft briefs never grant automatic client sign-off."
                    ),
                )
            ],
        )

        # 19. Relevant Source References
        add_sec(
            "source_references",
            19,
            "Relevant Source References",
            False,
            [
                BriefDocumentBlock(
                    block_id="blk-sources",
                    block_type="bullet_list",
                    items=[
                        BriefDocumentItem(
                            title=src_title_map.get(sid, "Project communication source"),
                            body="",
                        )
                        for sid in brief.source_references
                    ],
                )
            ],
            visible=len(brief.source_references) > 0,
        )

        ordered_sections = sorted(sections, key=lambda s: s.section_number)
        doc = ExportReadyBriefDocument(
            document_version=BRIEF_DOCUMENT_VERSION,
            brief_id=brief.brief_id,
            project_id=brief.project_id,
            version=brief.version,
            revision=brief.revision,
            title=brief.title,
            status_label=status_label,
            approval_state=brief.approval_state,
            is_stale=brief.is_stale,
            generated_at=brief.generated_at,
            sections=ordered_sections,
        )
        return doc.model_copy(
            update={
                "markdown_preview": BriefMarkdownRenderer.render(doc),
                "plain_text_preview": BriefPlainTextRenderer.render(doc),
            }
        )


class BriefMarkdownRenderer:
    """Safely converts ExportReadyBriefDocument blocks into normalized Markdown."""

    @staticmethod
    def render(doc: ExportReadyBriefDocument) -> str:
        lines: list[str] = [
            f"# Project Brief — {_md_escape(doc.title)}",
            "",
            f"- **Version:** v{doc.version} (Revision {doc.revision})",
            f"- **Status:** {_md_escape(doc.status_label)}",
            f"- **Approval State:** {doc.approval_state}",
        ]
        for sec in doc.sections:
            lines.extend(["", f"## {_md_escape(sec.heading)}"])
            for block in sec.blocks:
                if block.status_label:
                    lines.extend(["", f"### {_md_escape(block.status_label)}"])
                if block.text is not None:
                    lines.append(_md_escape(block.text))
                for item in block.items:
                    title = _md_escape(item.title)
                    body = _md_escape(item.body)
                    meta_parts = [
                        p
                        for p in (
                            f"[{_md_escape(item.priority)}]" if item.priority else "",
                            f"Status: {_md_escape(item.status_label)}"
                            if item.status_label
                            else "",
                            f"Owner: {_md_escape(item.owner_label)}" if item.owner_label else "",
                        )
                        if p
                    ]
                    meta = f" ({'; '.join(meta_parts)})" if meta_parts else ""
                    if body:
                        lines.append(f"- **{title}:** {body}{meta}")
                    else:
                        lines.append(f"- {title}{meta}")
        return "\n".join(lines).strip()


class BriefPlainTextRenderer:
    """Converts ExportReadyBriefDocument cleanly into client-readable clipboard text."""

    @staticmethod
    def render(doc: ExportReadyBriefDocument) -> str:
        lines: list[str] = [
            f"Project Brief — {_sanitize_doc_text(doc.title)}",
            f"Version: v{doc.version} (Revision {doc.revision})",
            f"Status: {_sanitize_doc_text(doc.status_label)} | "
            f"Approval State: {doc.approval_state}",
        ]
        for sec in doc.sections:
            lines.extend(["", _sanitize_doc_text(sec.heading)])
            for block in sec.blocks:
                if block.status_label:
                    lines.append(f"  {block.status_label}:")
                if block.text is not None:
                    lines.append(_sanitize_doc_text(block.text))
                for item in block.items:
                    title = _sanitize_doc_text(item.title)
                    body = _sanitize_doc_text(item.body)
                    meta_parts = [
                        p
                        for p in (
                            item.priority or "",
                            item.status_label or "",
                            f"Owner: {item.owner_label}" if item.owner_label else "",
                        )
                        if p
                    ]
                    meta = f" ({' | '.join(meta_parts)})" if meta_parts else ""
                    if block.block_type == "deliverable_checklist" and item.status_label:
                        if body:
                            lines.append(f"- [{item.status_label}] {title}: {body}")
                        else:
                            lines.append(f"- [{item.status_label}] {title}")
                    elif body:
                        lines.append(f"- {title}: {body}{meta}")
                    else:
                        lines.append(f"- {title}{meta}")
        return "\n".join(lines).strip()
