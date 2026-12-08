"""Safe brief version comparison utilities (Prompt 15)."""

from __future__ import annotations

from app.schemas.brief import BriefSectionDiff, BriefVersionComparison, ProjectBrief


def compare_brief_versions(
    old_brief: ProjectBrief, new_brief: ProjectBrief
) -> BriefVersionComparison:
    """Compare two saved brief versions at section, decision, deliverable, & manual-edit level."""
    manual_set = set(old_brief.manual_edit_fields) | set(new_brief.manual_edit_fields)
    section_diffs: list[BriefSectionDiff] = []

    def add_diff(key: str, title: str, prev: str, curr: str) -> None:
        is_changed = prev.strip() != curr.strip()
        if is_changed:
            section_diffs.append(
                BriefSectionDiff(
                    section_key=key,
                    section_title=title,
                    previous_text=prev,
                    updated_text=curr,
                    changed=True,
                    manual_edit_affected=(key in manual_set),
                )
            )

    add_diff("overview", "Project Overview", old_brief.overview, new_brief.overview)
    add_diff(
        "project_objectives",
        "Project Objectives",
        "; ".join(old_brief.project_objectives) or "None",
        "; ".join(new_brief.project_objectives) or "None",
    )
    add_diff("target_users", "Target Users", old_brief.target_users, new_brief.target_users)
    add_diff("timeline", "Timeline & Milestones", old_brief.timeline, new_brief.timeline)

    old_excl_text = "; ".join(e.title for e in old_brief.explicit_exclusions) or "None"
    new_excl_text = "; ".join(e.title for e in new_brief.explicit_exclusions) or "None"
    add_diff("explicit_exclusions", "Explicit Exclusions", old_excl_text, new_excl_text)

    old_prelim_text = (
        "; ".join(f"{d.title}: {d.description}" for d in old_brief.preliminary_deliverables)
        or "None"
    )
    new_prelim_text = (
        "; ".join(f"{d.title}: {d.description}" for d in new_brief.preliminary_deliverables)
        or "None"
    )
    add_diff(
        "preliminary_scope",
        "Supported Scope Awaiting Approval",
        old_prelim_text,
        new_prelim_text,
    )

    old_pending = {d.title for d in old_brief.unresolved_decisions}
    new_pending = {d.title for d in new_brief.unresolved_decisions}
    added_pending = sorted(new_pending - old_pending)
    removed_pending = sorted(old_pending - new_pending)
    if added_pending or removed_pending:
        add_diff(
            "pending_decisions",
            "Pending Decisions",
            "; ".join(sorted(old_pending)) or "None",
            "; ".join(sorted(new_pending)) or "None",
        )

    old_req_map = {
        r.requirement_id: f"{r.title}|{r.description}|{r.approval_state}"
        for r in [*old_brief.functional_requirements, *old_brief.non_functional_requirements]
    }
    new_req_map = {
        r.requirement_id: f"{r.title}|{r.description}|{r.approval_state}"
        for r in [*new_brief.functional_requirements, *new_brief.non_functional_requirements]
    }
    changed_req_ids = sorted(
        {
            rid
            for rid in (set(old_req_map) | set(new_req_map))
            if old_req_map.get(rid) != new_req_map.get(rid)
        }
    )

    old_app = {d.requirement_id for d in old_brief.confirmed_deliverables}
    new_app = {d.requirement_id for d in new_brief.confirmed_deliverables}
    changed_approved = sorted(old_app ^ new_app)
    if changed_approved:
        add_diff(
            "confirmed_deliverables",
            "Client-Approved Deliverables",
            ", ".join(sorted(old_app)) or "None",
            ", ".join(sorted(new_app)) or "None",
        )

    affected_manual = sorted(d.section_key for d in section_diffs if d.manual_edit_affected)

    summary_parts: list[str] = [
        f"Compared v{old_brief.version} with v{new_brief.version}: "
        f"{len(section_diffs)} section(s) changed."
    ]
    if affected_manual:
        summary_parts.append(
            f"Manual edits present on previous version in: {', '.join(affected_manual)} "
            "(preserved inside prior version)."
        )
    if not changed_approved:
        summary_parts.append("No client-approved deliverables were silently added or altered.")

    return BriefVersionComparison(
        project_id=new_brief.project_id,
        old_brief_id=old_brief.brief_id,
        old_version=old_brief.version,
        new_brief_id=new_brief.brief_id,
        new_version=new_brief.version,
        changed_sections=[d.section_key for d in section_diffs],
        section_diffs=section_diffs,
        added_pending_decisions=added_pending,
        removed_pending_decisions=removed_pending,
        changed_requirement_ids=changed_req_ids,
        changed_approved_deliverable_ids=changed_approved,
        affected_manual_edits=affected_manual,
        summary_note=" ".join(summary_parts),
    )
