import { VALID_CATEGORY_IDS } from "../../config/categories";
import type { SourceType } from "../../types/contracts";
import type {
  MeetingNotesInput,
  MeetingTypeOption,
  ProjectIntakeDraft,
  ProjectMetadataDraft,
  WrittenChannelOption,
  WrittenSourceInput,
} from "./types";

export const INTAKE_LIMITS = {
  MAX_PROJECT_TITLE_LENGTH: 120,
  MAX_PROJECT_DESCRIPTION_LENGTH: 1000,
  MAX_SOURCE_TITLE_LENGTH: 120,
  MAX_SOURCE_CONTENT_LENGTH: 15000,
} as const;

export const VALID_WRITTEN_CHANNELS = new Set<WrittenChannelOption>([
  "client_message",
  "email",
  "other_written",
]);

export const VALID_MEETING_TYPES = new Set<MeetingTypeOption>([
  "phone_call_notes",
  "virtual_meeting_notes",
  "in_person_meeting_notes",
]);

export const VALID_SOURCE_TYPES = new Set<SourceType>([
  "written_message",
  "email",
  "phone_call_notes",
  "virtual_meeting_notes",
  "in_person_meeting_notes",
  "document",
  "client_answer",
]);

export interface FieldErrors {
  [field: string]: string | undefined;
}

export function validateProjectMetadata(metadata: ProjectMetadataDraft): FieldErrors {
  const errors: FieldErrors = {};
  const trimmedTitle = metadata.title.trim();

  if (!trimmedTitle) {
    errors.title = "Project title is required.";
  } else if (trimmedTitle.length > INTAKE_LIMITS.MAX_PROJECT_TITLE_LENGTH) {
    errors.title = `Project title must be ${INTAKE_LIMITS.MAX_PROJECT_TITLE_LENGTH} characters or fewer.`;
  }

  if (metadata.description.length > INTAKE_LIMITS.MAX_PROJECT_DESCRIPTION_LENGTH) {
    errors.description = `Project description must be ${INTAKE_LIMITS.MAX_PROJECT_DESCRIPTION_LENGTH} characters or fewer.`;
  }

  if (!metadata.category || !VALID_CATEGORY_IDS.has(metadata.category)) {
    errors.category = "Select a valid project category.";
  }

  return errors;
}

export function validateWrittenSource(input: WrittenSourceInput): FieldErrors {
  const errors: FieldErrors = {};

  if (!VALID_WRITTEN_CHANNELS.has(input.channel)) {
    errors.channel = "Select a valid written source type.";
  }

  if (input.title && input.title.trim().length > INTAKE_LIMITS.MAX_SOURCE_TITLE_LENGTH) {
    errors.title = `Source title must be ${INTAKE_LIMITS.MAX_SOURCE_TITLE_LENGTH} characters or fewer.`;
  }

  if (!input.content.trim()) {
    errors.content = "Client request text cannot be empty or whitespace only.";
  } else if (input.content.length > INTAKE_LIMITS.MAX_SOURCE_CONTENT_LENGTH) {
    errors.content = `Client request text exceeds the ${INTAKE_LIMITS.MAX_SOURCE_CONTENT_LENGTH.toLocaleString()} character limit (${input.content.length.toLocaleString()} entered). Split long messages into separate sources instead of truncating.`;
  }

  return errors;
}

export function isValidIsoDateString(dateStr: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) {
    return false;
  }
  const [year, month, day] = dateStr.split("-").map(Number);
  const parsed = new Date(Date.UTC(year, month - 1, day));
  return (
    parsed.getUTCFullYear() === year &&
    parsed.getUTCMonth() === month - 1 &&
    parsed.getUTCDate() === day
  );
}

export function validateMeetingNotes(input: MeetingNotesInput): FieldErrors {
  const errors: FieldErrors = {};

  if (!VALID_MEETING_TYPES.has(input.meetingType)) {
    errors.meetingType = "Select a valid meeting type.";
  }

  if (input.title && input.title.trim().length > INTAKE_LIMITS.MAX_SOURCE_TITLE_LENGTH) {
    errors.title = `Meeting title must be ${INTAKE_LIMITS.MAX_SOURCE_TITLE_LENGTH} characters or fewer.`;
  }

  if (input.meetingDate && input.meetingDate.trim() !== "") {
    if (!isValidIsoDateString(input.meetingDate.trim())) {
      errors.meetingDate = "Enter a valid meeting date (YYYY-MM-DD).";
    }
  }

  if (!input.notes.trim()) {
    errors.notes = "Meeting notes cannot be empty or whitespace only.";
  } else if (input.notes.length > INTAKE_LIMITS.MAX_SOURCE_CONTENT_LENGTH) {
    errors.notes = `Meeting notes exceed the ${INTAKE_LIMITS.MAX_SOURCE_CONTENT_LENGTH.toLocaleString()} character limit (${input.notes.length.toLocaleString()} entered). Split long notes into separate entries instead of truncating.`;
  }

  return errors;
}

export interface DraftValidationSummary {
  isValid: boolean;
  projectErrors: FieldErrors;
  sourceIssues: string[];
}

export function validateIntakeDraft(draft: ProjectIntakeDraft): DraftValidationSummary {
  const projectErrors = validateProjectMetadata(draft.metadata);
  const sourceIssues: string[] = [];

  if (draft.sources.length === 0) {
    sourceIssues.push("Add at least one written client request or meeting note before review.");
  }

  const seenIds = new Set<string>();
  for (const src of draft.sources) {
    if (!src.source_id || seenIds.has(src.source_id)) {
      sourceIssues.push(
        `Duplicate or missing source identifier detected (${src.source_id || "unknown"}).`
      );
    }
    seenIds.add(src.source_id);

    if (src.project_id !== draft.project_id) {
      sourceIssues.push(`Source ${src.source_id} does not belong to the active project draft.`);
    }
    if (!VALID_SOURCE_TYPES.has(src.source_type)) {
      sourceIssues.push(`Source ${src.source_id} has an unsupported source type.`);
    }
    if (!src.content.trim()) {
      sourceIssues.push(`Source ${src.source_id} has empty content.`);
    }
    if (src.content.length > INTAKE_LIMITS.MAX_SOURCE_CONTENT_LENGTH) {
      sourceIssues.push(`Source ${src.source_id} exceeds the maximum allowed character limit.`);
    }
  }

  const isValid = Object.keys(projectErrors).length === 0 && sourceIssues.length === 0;
  return { isValid, projectErrors, sourceIssues };
}
