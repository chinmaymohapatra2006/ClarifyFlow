import { PhoneCall, Plus, Save, X } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "../../../shared/components/Button";
import { Card } from "../../../shared/components/Card";
import { FormField, Input, Select, Textarea } from "../../../shared/components/FormControls";
import type { IntakeSourceRecord, MeetingNotesInput, MeetingTypeOption } from "../types";
import { INTAKE_LIMITS, validateMeetingNotes, type FieldErrors } from "../validation";

interface MeetingNotesEditorProps {
  editingSource: IntakeSourceRecord | null;
  isBusy?: boolean;
  resetKey?: string | number;
  onAdd: (input: MeetingNotesInput) => Promise<boolean> | boolean;
  onUpdate: (sourceId: string, input: MeetingNotesInput) => Promise<boolean> | boolean;
  onCancelEdit: () => void;
}

const MEETING_TYPE_OPTIONS: Array<{ value: MeetingTypeOption; label: string }> = [
  { value: "phone_call_notes", label: "Phone Call" },
  { value: "virtual_meeting_notes", label: "Virtual Meeting" },
  { value: "in_person_meeting_notes", label: "In-Person Meeting" },
];

export function MeetingNotesEditor({
  editingSource,
  isBusy = false,
  resetKey,
  onAdd,
  onUpdate,
  onCancelEdit,
}: MeetingNotesEditorProps) {
  const isEditing = editingSource !== null && editingSource.channel_kind === "meeting";

  const [meetingType, setMeetingType] = useState<MeetingTypeOption>("phone_call_notes");
  const [title, setTitle] = useState("");
  const [meetingDate, setMeetingDate] = useState("");
  const [notes, setNotes] = useState("");
  const [errors, setErrors] = useState<FieldErrors>({});

  const titleRef = useRef<HTMLInputElement | null>(null);
  const dateRef = useRef<HTMLInputElement | null>(null);
  const notesRef = useRef<HTMLTextAreaElement | null>(null);
  const prevResetKeyRef = useRef<string | number | undefined>(resetKey);
  const wasEditingRef = useRef(false);

  useEffect(() => {
    if (prevResetKeyRef.current !== resetKey) {
      prevResetKeyRef.current = resetKey;
      wasEditingRef.current = false;
      setMeetingType("phone_call_notes");
      setTitle("");
      setMeetingDate("");
      setNotes("");
      setErrors({});
    }
  }, [resetKey]);

  useEffect(() => {
    if (isEditing && editingSource) {
      wasEditingRef.current = true;
      setMeetingType(editingSource.source_type as MeetingTypeOption);
      setTitle(editingSource.title ?? "");
      setMeetingDate(editingSource.source_date ?? "");
      setNotes(editingSource.content);
      setErrors({});
    } else if (wasEditingRef.current) {
      wasEditingRef.current = false;
      setMeetingType("phone_call_notes");
      setTitle("");
      setMeetingDate("");
      setNotes("");
      setErrors({});
    }
  }, [isEditing, editingSource]);

  const resetFields = () => {
    setMeetingType("phone_call_notes");
    setTitle("");
    setMeetingDate("");
    setNotes("");
    setErrors({});
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isBusy) return;

    const payload: MeetingNotesInput = {
      meetingType,
      title,
      meetingDate,
      notes,
    };
    const nextErrors = validateMeetingNotes(payload);

    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      if (nextErrors.title) {
        titleRef.current?.focus();
      } else if (nextErrors.meetingDate) {
        dateRef.current?.focus();
      } else if (nextErrors.notes) {
        notesRef.current?.focus();
      }
      return;
    }

    const ok =
      isEditing && editingSource
        ? await onUpdate(editingSource.source_id, payload)
        : await onAdd(payload);

    if (ok) {
      resetFields();
    }
  };

  return (
    <Card
      title={
        isEditing ? `Edit Meeting Notes (${editingSource.source_id})` : "Add Call or Meeting Notes"
      }
      subtitle="Manually record what the client discussed during calls or meetings. Notes remain marked as freelancer-entered and unverified until confirmed by the client."
    >
      <form onSubmit={(e) => void handleSubmit(e)} noValidate className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-3">
          <FormField label="Meeting Type" error={errors.meetingType} required>
            {({ id, describedBy, hasError }) => (
              <Select
                id={id}
                aria-describedby={describedBy}
                hasError={hasError}
                disabled={isBusy}
                value={meetingType}
                onChange={(e) => setMeetingType(e.target.value as MeetingTypeOption)}
                options={MEETING_TYPE_OPTIONS}
              />
            )}
          </FormField>

          <FormField label="Meeting Title (Optional)" error={errors.title}>
            {({ id, describedBy, hasError }) => (
              <Input
                ref={titleRef}
                id={id}
                aria-describedby={describedBy}
                hasError={hasError}
                disabled={isBusy}
                maxLength={INTAKE_LIMITS.MAX_SOURCE_TITLE_LENGTH}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. Initial Client Discussion"
              />
            )}
          </FormField>

          <FormField
            label="Meeting Date (Optional)"
            description="Leave blank if exact date is unknown."
            error={errors.meetingDate}
          >
            {({ id, describedBy, hasError }) => (
              <Input
                ref={dateRef}
                id={id}
                type="date"
                aria-describedby={describedBy}
                hasError={hasError}
                disabled={isBusy}
                value={meetingDate}
                onChange={(e) => setMeetingDate(e.target.value)}
              />
            )}
          </FormField>
        </div>

        <FormField
          label="Meeting Notes"
          description="Record what was stated, unresolved points, and client responsibilities."
          error={errors.notes}
          required
        >
          {({ id, describedBy, hasError }) => (
            <Textarea
              ref={notesRef}
              id={id}
              aria-describedby={describedBy}
              hasError={hasError}
              disabled={isBusy}
              rows={6}
              showCount
              value={notes}
              onChange={(e) => {
                setNotes(e.target.value);
                if (errors.notes) {
                  setErrors((prev) => ({ ...prev, notes: undefined }));
                }
              }}
              placeholder="During the call, the client said they need five website pages. They mentioned wanting online payments but have not selected a gateway. The client will provide the logo."
            />
          )}
        </FormField>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="inline-flex items-center gap-1.5 text-xs text-[var(--cf-text-muted)]">
            <PhoneCall className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Provenance: Freelancer-entered notes (client confirmation: unverified).</span>
          </p>

          <div className="flex items-center gap-2">
            {isEditing && (
              <Button
                variant="outline"
                disabled={isBusy}
                onClick={() => {
                  resetFields();
                  onCancelEdit();
                }}
              >
                <X className="h-4 w-4" aria-hidden="true" />
                <span>Cancel Edit</span>
              </Button>
            )}
            <Button type="submit" variant="primary" isLoading={isBusy}>
              {isEditing ? (
                <>
                  <Save className="h-4 w-4" aria-hidden="true" />
                  <span>Save Meeting Notes</span>
                </>
              ) : (
                <>
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  <span>Add Meeting Notes</span>
                </>
              )}
            </Button>
          </div>
        </div>
      </form>
    </Card>
  );
}
