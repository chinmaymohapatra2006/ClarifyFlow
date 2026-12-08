import type {
  BriefDocumentBlock,
  BriefDocumentSection,
  ExportReadyBriefDocument,
  ProjectBrief,
} from "../../types/contracts";

function sanitizeText(value: string): string {
  return value.replace(/\r\n/g, "\n").trim();
}

function escapeMarkdownText(value: string): string {
  return sanitizeText(value).replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function defaultStatusLabel(brief: ProjectBrief): string {
  if (brief.is_stale || brief.status === "stale") {
    return "Stale Draft — Regeneration Recommended";
  }
  if (brief.review_status === "reviewed") {
    return "Draft Reviewed Internally (Client Approval Pending)";
  }
  if (brief.review_status === "needs_correction") {
    return "Draft — Needs Correction";
  }
  return "Draft — Pending Review";
}

/**
 * Fallback builder when a lightweight fixture or legacy brief lacks backend `document`.
 * Mirrors the 19-section modular document model without leaking internal IDs.
 */
export function buildFallbackBriefDocument(brief: ProjectBrief): ExportReadyBriefDocument {
  if (brief.document) {
    return brief.document;
  }

  const version = brief.version ?? 1;
  const revision = brief.revision ?? 1;
  const statusLabel = defaultStatusLabel(brief);
  const sections: BriefDocumentSection[] = [];
  const sectionNotes = brief.section_notes ?? {};

  const addSection = (
    section_id: string,
    section_number: number,
    heading: string,
    editable: boolean,
    blocks: BriefDocumentBlock[]
  ) => {
    const rawNote =
      sectionNotes[section_id] ??
      (section_id === "project_overview" ? sectionNotes.overview : undefined);
    const noteText = rawNote?.trim();
    const enrichedBlocks: BriefDocumentBlock[] = noteText
      ? [
          ...blocks,
          {
            block_id: `blk-note-${section_id}`,
            block_type: "paragraph",
            text: `Section Note: ${noteText}`,
            items: [],
          },
        ]
      : blocks;
    sections.push({
      section_id,
      section_number,
      heading,
      editable,
      blocks: enrichedBlocks,
    });
  };

  addSection("project_information", 1, "Project Information", false, [
    {
      block_id: "blk-meta",
      block_type: "metadata_list",
      text: null,
      items: [
        {
          title: "Project",
          body: brief.title || "Untitled Project",
          status_label: statusLabel,
          owner_label: "N/A",
          priority: null,
          evidence_count: 0,
          source_titles: [],
        },
        {
          title: "Version & Revision",
          body: `v${version} (Revision ${revision})`,
          status_label: statusLabel,
          owner_label: "N/A",
          priority: null,
          evidence_count: 0,
          source_titles: [],
        },
      ],
    },
  ]);

  addSection("project_overview", 2, "Project Overview", true, [
    {
      block_id: "blk-overview",
      block_type: "paragraph",
      text: brief.overview || "To be confirmed.",
      items: [],
    },
  ]);

  addSection("project_objectives", 3, "Project Objectives", true, [
    {
      block_id: "blk-objectives",
      block_type: "bullet_list",
      text: null,
      items: (brief.project_objectives ?? []).map((obj) => ({
        title: obj,
        body: "",
        status_label: "Stated Goal",
        owner_label: "N/A",
        priority: null,
        evidence_count: 0,
        source_titles: [],
      })),
    },
  ]);

  addSection("target_users", 4, "Target Users & Stakeholders", true, [
    {
      block_id: "blk-users",
      block_type: "paragraph",
      text: brief.target_users || "To be confirmed.",
      items: [],
    },
  ]);

  const approvedCount = (brief.confirmed_deliverables ?? []).length;
  const preliminaryCount = (brief.preliminary_deliverables ?? []).length;
  const pendingScopeCount = (brief.pending_scope ?? []).length;
  addSection("project_scope", 5, "Supported Scope Summary", false, [
    {
      block_id: "blk-scope-summary",
      block_type: "paragraph",
      text: `${approvedCount} client-approved deliverable(s); ${preliminaryCount} supported deliverable(s) awaiting approval; ${pendingScopeCount} unclear or pending item(s).`,
      items: [],
    },
  ]);

  addSection("confirmed_deliverables", 6, "Client-Approved Deliverables", false, [
    {
      block_id: "blk-approved-deliverables",
      block_type: "deliverable_checklist",
      text:
        (brief.confirmed_deliverables ?? []).length > 0
          ? null
          : "None yet (no requirements have verified client approval).",
      items: (brief.confirmed_deliverables ?? []).map((item) => ({
        title: item.title,
        body: item.description,
        status_label: "Client Approved",
        owner_label: "agreed_scope",
        priority: null,
        evidence_count: (item.evidence_ids ?? []).length,
        source_titles: item.source_ids ?? [],
      })),
    },
  ]);

  addSection("preliminary_deliverables", 7, "Supported Scope Awaiting Client Approval", false, [
    {
      block_id: "blk-prelim-deliverables",
      block_type: "deliverable_checklist",
      text: (brief.preliminary_deliverables ?? []).length > 0 ? null : "None awaiting approval.",
      items: (brief.preliminary_deliverables ?? []).map((item) => ({
        title: item.title,
        body: item.description,
        status_label: "Awaiting Approval",
        owner_label: "agreed_scope",
        priority: null,
        evidence_count: (item.evidence_ids ?? []).length,
        source_titles: item.source_ids ?? [],
      })),
    },
  ]);

  addSection("functional_requirements", 8, "Functional Requirements", false, [
    {
      block_id: "blk-func",
      block_type: "bullet_list",
      text:
        (brief.functional_requirements ?? []).length > 0
          ? null
          : "No supported functional requirements documented yet.",
      items: (brief.functional_requirements ?? []).map((item) => ({
        title: item.title,
        body: item.description,
        status_label: item.approval_state,
        owner_label: "N/A",
        priority: null,
        evidence_count: item.evidence_ids.length,
        source_titles: item.source_ids,
      })),
    },
  ]);

  addSection("non_functional_requirements", 9, "Non-Functional & Quality Expectations", false, [
    {
      block_id: "blk-nfr",
      block_type: "bullet_list",
      text:
        (brief.non_functional_requirements ?? []).length > 0
          ? null
          : "No explicit non-functional expectations recorded.",
      items: (brief.non_functional_requirements ?? []).map((item) => ({
        title: item.title,
        body: item.description,
        status_label: item.approval_state,
        owner_label: "N/A",
        priority: null,
        evidence_count: item.evidence_ids.length,
        source_titles: item.source_ids,
      })),
    },
  ]);

  addSection("technical_constraints", 10, "Technical, Platform & Budget Constraints", false, [
    {
      block_id: "blk-constraints",
      block_type: "bullet_list",
      text:
        (brief.technical_constraints ?? []).length > 0
          ? null
          : "No verified technical or budget constraints recorded.",
      items: (brief.technical_constraints ?? []).map((c) => ({
        title: c.constraint_type,
        body: c.statement,
        status_label: c.requires_confirmation ? "To be confirmed" : "Supported Constraint",
        owner_label: "N/A",
        priority: null,
        evidence_count: c.evidence_ids.length,
        source_titles: c.source_ids,
      })),
    },
  ]);

  addSection("client_responsibilities", 11, "Client Responsibilities", false, [
    {
      block_id: "blk-client-resp",
      block_type: "responsibility_list",
      text: (brief.client_responsibilities ?? []).length > 0 ? null : "None explicitly assigned.",
      items: (brief.client_responsibilities ?? []).map((r) => ({
        title: r.statement,
        body: "",
        status_label: r.requires_confirmation ? "To be confirmed" : "Assigned",
        owner_label: "Client",
        priority: null,
        evidence_count: r.evidence_ids.length,
        source_titles: [],
      })),
    },
  ]);

  addSection("developer_responsibilities", 12, "Developer Responsibilities", false, [
    {
      block_id: "blk-dev-resp",
      block_type: "responsibility_list",
      text:
        (brief.developer_responsibilities ?? []).length > 0
          ? null
          : "Covered under agreed implementation scope pending approval.",
      items: (brief.developer_responsibilities ?? []).map((r) => ({
        title: r.statement,
        body: "",
        status_label: r.requires_confirmation ? "To be confirmed" : "Assigned",
        owner_label: "Developer",
        priority: null,
        evidence_count: r.evidence_ids.length,
        source_titles: [],
      })),
    },
  ]);

  addSection("timeline", 13, "Timeline & Milestones", true, [
    {
      block_id: "blk-timeline",
      block_type: "paragraph",
      text: brief.timeline || "To be confirmed.",
      items: [],
    },
  ]);

  addSection("explicit_exclusions", 14, "Explicit Exclusions (Out of Scope)", false, [
    {
      block_id: "blk-exclusions",
      block_type: "bullet_list",
      text: (brief.explicit_exclusions ?? []).length > 0 ? null : "None specified.",
      items: (brief.explicit_exclusions ?? []).map((ex) => ({
        title: ex.title,
        body: ex.description,
        status_label: "Excluded",
        owner_label: "Out of Scope",
        priority: null,
        evidence_count: ex.evidence_ids.length,
        source_titles: [],
      })),
    },
  ]);

  addSection("tentative_future_scope", 15, "Tentative Ideas & Future Scope", false, [
    {
      block_id: "blk-tentative",
      block_type: "bullet_list",
      text: (brief.tentative_future_scope ?? []).length > 0 ? null : "None recorded.",
      items: (brief.tentative_future_scope ?? []).map((t) => ({
        title: t.title,
        body: t.description,
        status_label: "Tentative (Unapproved)",
        owner_label: "Future Consideration",
        priority: null,
        evidence_count: t.evidence_ids.length,
        source_titles: [],
      })),
    },
  ]);

  addSection("pending_decisions", 16, "Pending Decisions & Clarification Questions", false, [
    {
      block_id: "blk-pending",
      block_type: "decision_list",
      text: (brief.unresolved_decisions ?? []).length > 0 ? null : "No open decisions.",
      items: (brief.unresolved_decisions ?? []).map((d) => ({
        title: d.title,
        body: d.reason,
        status_label: d.decision_status,
        owner_label: d.decision_owner,
        priority: d.priority,
        evidence_count: 0,
        source_titles: [],
      })),
    },
  ]);

  if ((brief.conflicts ?? []).length > 0) {
    addSection("conflicts", 17, "Conflicts Requiring Resolution", false, [
      {
        block_id: "blk-conflicts",
        block_type: "conflict_list",
        text: null,
        items: (brief.conflicts ?? []).map((c) => ({
          title: c.title,
          body: c.description,
          status_label: "Unresolved Conflict",
          owner_label: "Client / Review",
          priority: c.priority,
          evidence_count: c.evidence_ids.length,
          source_titles: [],
        })),
      },
    ]);
  }

  if ((brief.assumptions_and_proposals ?? []).length > 0) {
    addSection("assumptions_and_proposals", 18, "Developer Proposals & Assumptions", false, [
      {
        block_id: "blk-proposals",
        block_type: "bullet_list",
        text: null,
        items: (brief.assumptions_and_proposals ?? []).map((p) => ({
          title: p.title,
          body: p.proposed_value,
          status_label: p.approval_state,
          owner_label: p.decision_owner,
          priority: null,
          evidence_count: 0,
          source_titles: [],
        })),
      },
    ]);
  }

  addSection("review_and_approval", 19, "Review & Approval Status", false, [
    {
      block_id: "blk-approval",
      block_type: "paragraph",
      text: `Internal Review: ${brief.review_status} · Client Approval: ${brief.approval_state}. Draft briefs never grant automatic client sign-off.`,
      items: [],
    },
  ]);

  addSection("source_references", 20, "Relevant Source References", false, [
    {
      block_id: "blk-sources",
      block_type: "bullet_list",
      text: (brief.source_references ?? []).length > 0 ? null : "No source references recorded.",
      items: (brief.source_references ?? []).map((srcRef) => ({
        title: srcRef,
        body: "",
        status_label: "",
        owner_label: "N/A",
        priority: null,
        evidence_count: 0,
        source_titles: [],
      })),
    },
  ]);

  return {
    document_version: "brief-doc-v1",
    brief_id: brief.brief_id ?? "draft",
    project_id: brief.project_id,
    version,
    revision,
    title: brief.title,
    status_label: statusLabel,
    approval_state: brief.approval_state,
    is_stale: Boolean(brief.is_stale),
    generated_at: brief.generated_at ?? new Date().toISOString(),
    sections,
    markdown_preview: "",
    plain_text_preview: "",
  };
}

export const BriefMarkdownRenderer = {
  render(doc: ExportReadyBriefDocument): string {
    if (doc.markdown_preview && doc.markdown_preview.trim().length > 0) {
      return doc.markdown_preview;
    }
    const lines: string[] = [
      `# Project Brief — ${escapeMarkdownText(doc.title)}`,
      "",
      `- **Version:** v${doc.version} (Revision ${doc.revision})`,
      `- **Status:** ${escapeMarkdownText(doc.status_label)}`,
      `- **Client Approval State:** \`${doc.approval_state}\``,
    ];

    for (const sec of doc.sections) {
      lines.push("", `## ${sec.section_number}. ${escapeMarkdownText(sec.heading)}`, "");
      for (const block of sec.blocks) {
        if (block.status_label) {
          lines.push(`**${escapeMarkdownText(block.status_label)}**`, "");
        }
        if (block.text !== null && block.text !== undefined) {
          lines.push(escapeMarkdownText(block.text), "");
        }
        for (const item of block.items) {
          const title = escapeMarkdownText(item.title);
          const body = item.body ? `: ${escapeMarkdownText(item.body)}` : "";
          const metaParts: string[] = [];
          if (item.priority) metaParts.push(`Priority: ${item.priority}`);
          if (item.status_label && item.status_label !== "Client Approved") {
            metaParts.push(item.status_label);
          }
          if (
            item.owner_label &&
            item.owner_label !== "N/A" &&
            item.owner_label !== "agreed_scope"
          ) {
            metaParts.push(`Owner: ${item.owner_label}`);
          }
          const suffix = metaParts.length > 0 ? ` _(${metaParts.join(" · ")})_` : "";
          if (block.block_type === "deliverable_checklist") {
            const box = item.status_label === "Client Approved" ? "[x]" : "[ ]";
            lines.push(`- ${box} **${title}**${body}${suffix}`);
          } else {
            lines.push(`- **${title}**${body}${suffix}`);
          }
        }
      }
    }
    return lines.join("\n").trim() + "\n";
  },
};

export const BriefPlainTextRenderer = {
  render(doc: ExportReadyBriefDocument): string {
    if (doc.plain_text_preview && doc.plain_text_preview.trim().length > 0) {
      return doc.plain_text_preview;
    }
    const lines: string[] = [
      `Project Brief — ${sanitizeText(doc.title)}`,
      `Version: v${doc.version} (Revision ${doc.revision})`,
      `Status: ${sanitizeText(doc.status_label)} | Approval State: ${doc.approval_state}`,
    ];
    for (const sec of doc.sections) {
      lines.push("", sanitizeText(sec.heading));
      for (const block of sec.blocks) {
        if (block.status_label) {
          lines.push(`  ${block.status_label}:`);
        }
        if (block.text !== null && block.text !== undefined) {
          lines.push(sanitizeText(block.text));
        }
        for (const item of block.items) {
          const title = sanitizeText(item.title);
          const body = item.body ? `: ${sanitizeText(item.body)}` : "";
          if (block.block_type === "deliverable_checklist" && item.status_label) {
            lines.push(`- [${item.status_label}] ${title}${body}`);
          } else {
            const tag = item.status_label ? ` [${item.status_label}]` : "";
            lines.push(`- ${title}${body}${tag}`);
          }
        }
      }
    }
    return lines.join("\n").trim();
  },
};

export function renderBriefAsMarkdown(brief: ProjectBrief): string {
  const doc = buildFallbackBriefDocument(brief);
  return BriefMarkdownRenderer.render(doc);
}

export function renderBriefAsPlainText(brief: ProjectBrief): string {
  const doc = buildFallbackBriefDocument(brief);
  return BriefPlainTextRenderer.render(doc);
}
