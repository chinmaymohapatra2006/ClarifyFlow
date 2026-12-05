import type { ProjectBrief } from "../../types/contracts";
import { renderBriefAsMarkdown, renderBriefAsPlainText } from "./briefRenderers";

/**
 * Format an editable ProjectBrief into copy-ready plain text or Markdown using
 * the single format-independent document architecture without exposing internal IDs
 * or fabricating client approval claims.
 */
export function formatBriefForClipboard(
  brief: ProjectBrief,
  format: "plain" | "markdown" = "plain"
): string {
  if (format === "markdown") {
    return renderBriefAsMarkdown(brief);
  }
  return renderBriefAsPlainText(brief);
}
