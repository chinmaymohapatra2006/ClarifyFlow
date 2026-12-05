import type { ExtractionEvidenceItem } from "../../types/contracts";

export interface AnchoredQuoteResult {
  anchored: boolean;
  ambiguous: boolean;
  occurrenceCount: number;
  before: string;
  match: string;
  after: string;
  warning: string | null;
}

export function countQuoteOccurrences(sourceContent: string, quote: string): number {
  if (!quote) return 0;
  let count = 0;
  let pos = 0;
  while (true) {
    const idx = sourceContent.indexOf(quote, pos);
    if (idx === -1) break;
    count += 1;
    pos = idx + quote.length;
  }
  return count;
}

/**
 * Resolve Python 0-based Unicode code-point offsets into JS UTF-16 slices safely
 * via Array.from(sourceContent), refusing to highlight ambiguous repeated occurrences.
 */
export function resolveEvidenceAnchor(
  sourceContent: string,
  evItem: ExtractionEvidenceItem
): AnchoredQuoteResult {
  const quote = evItem.evidence.quoted_text;
  const occurrenceCount = Math.max(
    evItem.occurrence_count ?? 1,
    countQuoteOccurrences(sourceContent, quote)
  );

  if (
    evItem.is_ambiguous_occurrence ||
    evItem.anchor_confidence === "ambiguous_repeated" ||
    occurrenceCount > 1
  ) {
    return {
      anchored: false,
      ambiguous: true,
      occurrenceCount: Math.max(occurrenceCount, 2),
      before: "",
      match: quote,
      after: "",
      warning:
        "Quoted text appears multiple times in this source. Review which occurrence supports the candidate rather than relying on a single highlight.",
    };
  }

  const startOffset = evItem.evidence.start_offset;
  const endOffset = evItem.evidence.end_offset;

  if (startOffset !== null && endOffset !== null) {
    const codePoints = Array.from(sourceContent);
    if (startOffset >= 0 && endOffset >= startOffset && endOffset <= codePoints.length) {
      const candidateMatch = codePoints.slice(startOffset, endOffset).join("");
      if (candidateMatch === quote) {
        return {
          anchored: true,
          ambiguous: false,
          occurrenceCount: 1,
          before: codePoints.slice(0, startOffset).join(""),
          match: candidateMatch,
          after: codePoints.slice(endOffset).join(""),
          warning: null,
        };
      }
    }
    return {
      anchored: false,
      ambiguous: false,
      occurrenceCount,
      before: "",
      match: quote,
      after: "",
      warning:
        "Recorded evidence offset does not match the current source text. Re-run extraction to refresh anchors.",
    };
  }

  if (countQuoteOccurrences(sourceContent, quote) === 1) {
    const idx = sourceContent.indexOf(quote);
    return {
      anchored: true,
      ambiguous: false,
      occurrenceCount: 1,
      before: sourceContent.slice(0, idx),
      match: quote,
      after: sourceContent.slice(idx + quote.length),
      warning: null,
    };
  }

  return {
    anchored: false,
    ambiguous: false,
    occurrenceCount,
    before: "",
    match: quote,
    after: "",
    warning: "Could not locate an exact unique match in the current source text.",
  };
}
