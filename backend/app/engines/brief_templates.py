"""Versioned modular brief section templates per ClarifyFlow project category.

Category templates adapt section emphasis and ordering for presentation only.
They never invent requirements, deadlines, budgets, or approval states.
"""

from __future__ import annotations

from app.schemas.brief import BriefSectionBlock, ProjectBrief

BRIEF_TEMPLATE_VERSION = "brief-template-v2"

_CATEGORY_EMPHASIS: dict[str, tuple[str, dict[str, int]]] = {
    "website_development": (
        "website_standard",
        {
            "functional_requirements": 6,
            "non_functional_requirements": 7,
            "technical_constraints": 8,
            "deliverables_checklist": 9,
        },
    ),
    "mobile_app_development": (
        "mobile_app",
        {
            "technical_constraints": 6,
            "functional_requirements": 7,
            "non_functional_requirements": 8,
            "deliverables_checklist": 9,
        },
    ),
    "software_development": (
        "software_systems",
        {
            "functional_requirements": 6,
            "technical_constraints": 7,
            "non_functional_requirements": 8,
            "deliverables_checklist": 9,
        },
    ),
    "ui_ux_graphic_design": (
        "design_handoff",
        {
            "deliverables_checklist": 6,
            "client_responsibilities": 7,
            "functional_requirements": 8,
            "non_functional_requirements": 9,
            "technical_constraints": 10,
            "developer_responsibilities": 11,
        },
    ),
    "ai_ml_development": (
        "ai_ml",
        {
            "technical_constraints": 6,
            "non_functional_requirements": 7,
            "functional_requirements": 8,
            "deliverables_checklist": 9,
        },
    ),
    "automation": (
        "automation",
        {
            "functional_requirements": 6,
            "technical_constraints": 7,
            "non_functional_requirements": 8,
            "deliverables_checklist": 9,
        },
    ),
}


def build_template_sections(brief: ProjectBrief) -> tuple[str, str, list[BriefSectionBlock]]:
    """Build ordered 19-section presentation blocks tailored safely to project_category."""
    template_id, custom_order = _CATEGORY_EMPHASIS.get(
        brief.project_category,
        ("standard", {}),
    )

    blocks: list[BriefSectionBlock] = [
        BriefSectionBlock(
            section_key="project_information",
            section_number=1,
            title="Project Information",
            summary_note=(
                f"Category: {brief.project_category} · Version {brief.version} · "
                f"Revision {brief.revision} · Status: {brief.status}"
            ),
            editable=False,
            visible=True,
        ),
        BriefSectionBlock(
            section_key="project_overview",
            section_number=2,
            title="Project Overview",
            summary_note=brief.overview or "Overview pending supported scope.",
            section_kind="narrative",
            editable=True,
            visible=True,
        ),
        BriefSectionBlock(
            section_key="project_objectives",
            section_number=3,
            title="Project Objectives",
            summary_note=f"{len(brief.project_objectives)} supported objective(s).",
            section_kind="narrative",
            editable=True,
            visible=True,
        ),
        BriefSectionBlock(
            section_key="target_users",
            section_number=4,
            title="Target Users",
            summary_note=brief.target_users,
            section_kind="narrative",
            editable=True,
            visible=True,
        ),
        BriefSectionBlock(
            section_key="project_scope",
            section_number=5,
            title="Supported Scope Summary",
            summary_note=(
                f"{len(brief.confirmed_deliverables)} client-approved deliverable(s), "
                f"{len(brief.preliminary_deliverables)} awaiting approval, "
                f"{len(brief.pending_scope)} unclear/pending item(s)."
            ),
            editable=False,
            visible=True,
        ),
        BriefSectionBlock(
            section_key="functional_requirements",
            section_number=custom_order.get("functional_requirements", 6),
            title=(
                "Design Deliverables & Screen Scope"
                if template_id == "design_handoff"
                else "Functional Requirements"
            ),
            summary_note=f"{len(brief.functional_requirements)} item(s).",
            visible=True,
        ),
        BriefSectionBlock(
            section_key="non_functional_requirements",
            section_number=custom_order.get("non_functional_requirements", 7),
            title="Non-Functional & Quality Requirements",
            summary_note=f"{len(brief.non_functional_requirements)} item(s).",
            visible=len(brief.non_functional_requirements) > 0,
        ),
        BriefSectionBlock(
            section_key="technical_constraints",
            section_number=custom_order.get("technical_constraints", 8),
            title=(
                "Platform, Architecture & Technical Constraints"
                if template_id in {"mobile_app", "ai_ml", "automation"}
                else "Technical Constraints & Integrations"
            ),
            summary_note=f"{len(brief.technical_constraints)} stated constraint(s).",
            visible=len(brief.technical_constraints) > 0,
        ),
        BriefSectionBlock(
            section_key="deliverables_checklist",
            section_number=custom_order.get("deliverables_checklist", 9),
            title="Deliverables Checklist",
            summary_note=(
                f"{len(brief.confirmed_deliverables)} approved · "
                f"{len(brief.preliminary_deliverables)} awaiting approval."
            ),
            visible=True,
        ),
        BriefSectionBlock(
            section_key="client_responsibilities",
            section_number=custom_order.get("client_responsibilities", 10),
            title=(
                "Branding Inputs & Client Responsibilities"
                if template_id == "design_handoff"
                else "Client Responsibilities"
            ),
            summary_note=f"{len(brief.client_responsibilities)} client obligation(s).",
            visible=True,
        ),
        BriefSectionBlock(
            section_key="developer_responsibilities",
            section_number=custom_order.get("developer_responsibilities", 11),
            title="Developer Responsibilities",
            summary_note=f"{len(brief.developer_responsibilities)} developer obligation(s).",
            visible=True,
        ),
        BriefSectionBlock(
            section_key="timeline",
            section_number=12,
            title="Timeline & Milestones",
            summary_note=brief.timeline,
            section_kind="narrative",
            editable=True,
            visible=True,
        ),
        BriefSectionBlock(
            section_key="explicit_exclusions",
            section_number=13,
            title="Explicit Exclusions",
            summary_note=f"{len(brief.explicit_exclusions)} excluded item(s).",
            visible=len(brief.explicit_exclusions) > 0,
        ),
        BriefSectionBlock(
            section_key="tentative_future_scope",
            section_number=14,
            title="Tentative & Future Scope",
            summary_note=f"{len(brief.tentative_future_scope)} tentative item(s).",
            visible=len(brief.tentative_future_scope) > 0,
        ),
        BriefSectionBlock(
            section_key="pending_decisions",
            section_number=15,
            title="Pending Decisions & Open Questions",
            summary_note=f"{len(brief.unresolved_decisions)} unresolved decision(s).",
            visible=len(brief.unresolved_decisions) > 0,
        ),
        BriefSectionBlock(
            section_key="conflicts",
            section_number=16,
            title="Conflicts Requiring Review",
            summary_note=f"{len(brief.conflicts)} unresolved conflict(s).",
            visible=len(brief.conflicts) > 0,
        ),
        BriefSectionBlock(
            section_key="assumptions_and_proposals",
            section_number=17,
            title="Developer Proposals & Assumptions",
            summary_note=f"{len(brief.assumptions_and_proposals)} unapproved proposal(s).",
            visible=len(brief.assumptions_and_proposals) > 0,
        ),
        BriefSectionBlock(
            section_key="review_and_approval",
            section_number=18,
            title="Review & Approval Status",
            summary_note=(
                f"Review: {brief.review_status} · Approval: {brief.approval_state} "
                "(draft does not grant client sign-off)."
            ),
            visible=True,
        ),
        BriefSectionBlock(
            section_key="source_references",
            section_number=19,
            title="Relevant Source References",
            summary_note=f"{len(brief.source_references)} linked project source(s).",
            visible=len(brief.source_references) > 0,
        ),
    ]

    ordered = sorted(blocks, key=lambda b: (b.section_number, b.section_key))
    renumbered = [
        block.model_copy(update={"section_number": idx + 1})
        for idx, block in enumerate(ordered)
    ]
    return template_id, BRIEF_TEMPLATE_VERSION, renumbered
