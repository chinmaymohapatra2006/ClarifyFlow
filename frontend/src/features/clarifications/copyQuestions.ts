import type { ClarificationQuestion } from "../../types/contracts";

/**
 * Format prioritized clarification questions into polite, copy-ready client prose
 * without exposing internal database IDs or fabricated answers.
 */
export function formatQuestionsForClipboard(
  projectTitle: string,
  questions: ClarificationQuestion[]
): string {
  const safeTitle = projectTitle.trim() || "Project Requirements";
  const lines = [
    `Project: ${safeTitle}`,
    "",
    "Questions requiring clarification:",
    "",
    ...questions.map((q, index) => `${index + 1}. ${q.question_text.trim()}`),
  ];
  return lines.join("\n");
}

export async function copyQuestionsText(text: string): Promise<void> {
  if (typeof navigator === "undefined" || !navigator.clipboard?.writeText) {
    throw new Error("Clipboard access is unavailable in this browser environment.");
  }
  await navigator.clipboard.writeText(text);
}
