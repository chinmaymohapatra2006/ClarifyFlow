import { describe, expect, it } from "vitest";
import { prepareAnalysisPayload } from "../features/project-intake/serialization";
import type { ProjectIntakeDraft } from "../features/project-intake/types";
import {
  INTAKE_LIMITS,
  isValidIsoDateString,
  validateIntakeDraft,
  validateMeetingNotes,
  validateProjectMetadata,
  validateWrittenSource,
} from "../features/project-intake/validation";

describe("Project Intake Validation & Serialization", () => {
  it("validates project metadata and rejects empty titles or invalid categories", () => {
    expect(
      validateProjectMetadata({
        title: "   ",
        description: "",
        category: "website_development",
      }).title
    ).toBeDefined();

    expect(
      validateProjectMetadata({
        title: "Valid Title",
        description: "",
        category: "unsupported_category",
      }).category
    ).toBeDefined();

    expect(
      validateProjectMetadata({
        title: "Clothing Store Website",
        description: "Context",
        category: "website_development",
      })
    ).toEqual({});
  });

  it("rejects blank or oversized written sources and preserves line breaks", () => {
    expect(
      validateWrittenSource({
        channel: "client_message",
        content: "   \n  ",
      }).content
    ).toBeDefined();

    expect(
      validateWrittenSource({
        channel: "email",
        content: "x".repeat(INTAKE_LIMITS.MAX_SOURCE_CONTENT_LENGTH + 1),
      }).content
    ).toContain("exceeds");

    expect(
      validateWrittenSource({
        channel: "client_message",
        content: "Line 1\nMaybe add blog later",
      })
    ).toEqual({});
  });

  it("validates meeting notes, optional dates, and rejects invalid calendar dates", () => {
    expect(isValidIsoDateString("2026-02-30")).toBe(false);
    expect(isValidIsoDateString("2026-12-05")).toBe(true);

    expect(
      validateMeetingNotes({
        meetingType: "phone_call_notes",
        meetingDate: "2026-02-30",
        notes: "Client wants 5 pages.",
      }).meetingDate
    ).toBeDefined();

    expect(
      validateMeetingNotes({
        meetingType: "virtual_meeting_notes",
        meetingDate: "",
        notes: "   ",
      }).notes
    ).toBeDefined();

    expect(
      validateMeetingNotes({
        meetingType: "in_person_meeting_notes",
        meetingDate: "",
        notes: "Discussed inventory tracking.",
      })
    ).toEqual({});
  });

  it("serializes a validated draft to canonical Project and SourceRecord contracts without inventing approvals", () => {
    const draft: ProjectIntakeDraft = {
      project_id: "PROJ-DRAFT-001",
      isBackendSynced: false,
      workflowStatus: "input_added",
      created_at: "2026-12-05T12:00:00Z",
      updated_at: "2026-12-05T12:05:00Z",
      metadata: {
        title: "Clothing E-commerce Website",
        description: "Freelancer summary",
        category: "website_development",
      },
      sources: [
        {
          source_id: "SRC-001",
          project_id: "PROJ-DRAFT-001",
          source_type: "written_message",
          channel_kind: "written",
          title: "WhatsApp",
          content: "Line 1: need store.\nLine 2: maybe blog later.",
          entered_by: "freelancer",
          evidence_origin: "client_direct",
          client_confirmation: "unverified",
          source_date: null,
          created_at: "2026-12-05T12:01:00Z",
        },
        {
          source_id: "SRC-002",
          project_id: "PROJ-DRAFT-001",
          source_type: "phone_call_notes",
          channel_kind: "meeting",
          title: "Intro Call",
          content: "Client needs 5 pages.",
          entered_by: "freelancer",
          evidence_origin: "freelancer_meeting_notes",
          client_confirmation: "unverified",
          source_date: "2026-12-04",
          created_at: "2026-12-05T12:03:00Z",
        },
      ],
    };

    const summary = validateIntakeDraft(draft);
    expect(summary.isValid).toBe(true);

    const payload = prepareAnalysisPayload(draft);
    expect(payload.project.workflow_status).toBe("input_added");
    expect(payload.project.requirements).toEqual([]);
    expect(payload.project.brief).toBeNull();
    expect(payload.sources[0].content).toBe("Line 1: need store.\nLine 2: maybe blog later.");
    expect(payload.sources[0].client_confirmation).toBe("unverified");
    expect(payload.sources[1].evidence_origin).toBe("freelancer_meeting_notes");
    expect(payload.sources[1].source_date).toBe("2026-12-04T00:00:00Z");
  });
});
