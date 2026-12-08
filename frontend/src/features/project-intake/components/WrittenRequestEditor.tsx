import { FileText, Plus, Save, X } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "../../../shared/components/Button";
import { Card } from "../../../shared/components/Card";
import { FormField, Input, Select, Textarea } from "../../../shared/components/FormControls";
import type { IntakeSourceRecord, WrittenChannelOption, WrittenSourceInput } from "../types";
import { INTAKE_LIMITS, validateWrittenSource, type FieldErrors } from "../validation";

interface WrittenRequestEditorProps {
  editingSource: IntakeSourceRecord | null;
  isBusy?: boolean;
  resetKey?: string | number;
  onAdd: (input: WrittenSourceInput) => Promise<boolean> | boolean;
  onUpdate: (sourceId: string, input: WrittenSourceInput) => Promise<boolean> | boolean;
  onCancelEdit: () => void;
}

const CHANNEL_OPTIONS: Array<{ value: WrittenChannelOption; label: string }> = [
  { value: "client_message", label: "Client Message (WhatsApp / Chat)" },
  { value: "email", label: "Email" },
  { value: "other_written", label: "Other Written Description" },
];

export function WrittenRequestEditor({
  editingSource,
  isBusy = false,
  resetKey,
  onAdd,
  onUpdate,
  onCancelEdit,
}: WrittenRequestEditorProps) {
  const isEditing = editingSource !== null && editingSource.channel_kind === "written";

  const [channel, setChannel] = useState<WrittenChannelOption>("client_message");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [errors, setErrors] = useState<FieldErrors>({});

  const contentRef = useRef<HTMLTextAreaElement | null>(null);
  const titleRef = useRef<HTMLInputElement | null>(null);
  const prevResetKeyRef = useRef<string | number | undefined>(resetKey);
  const wasEditingRef = useRef(false);

  useEffect(() => {
    if (prevResetKeyRef.current !== resetKey) {
      prevResetKeyRef.current = resetKey;
      wasEditingRef.current = false;
      setChannel("client_message");
      setTitle("");
      setContent("");
      setErrors({});
    }
  }, [resetKey]);

  useEffect(() => {
    if (isEditing && editingSource) {
      wasEditingRef.current = true;
      setChannel(editingSource.source_type === "email" ? "email" : "client_message");
      setTitle(editingSource.title ?? "");
      setContent(editingSource.content);
      setErrors({});
    } else if (wasEditingRef.current) {
      wasEditingRef.current = false;
      setChannel("client_message");
      setTitle("");
      setContent("");
      setErrors({});
    }
  }, [isEditing, editingSource]);

  const resetFields = () => {
    setChannel("client_message");
    setTitle("");
    setContent("");
    setErrors({});
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isBusy) return;

    const payload: WrittenSourceInput = { channel, title, content };
    const nextErrors = validateWrittenSource(payload);

    if (Object.keys(nextErrors).length > 0) {
      setErrors(nextErrors);
      if (nextErrors.title) {
        titleRef.current?.focus();
      } else if (nextErrors.content) {
        contentRef.current?.focus();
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
        isEditing
          ? `Edit Written Request (${editingSource.source_id})`
          : "Add Written Client Request"
      }
      subtitle="Paste messages, emails, or written descriptions verbatim. Line breaks, tentative phrases, and wording are preserved exactly."
    >
      <form onSubmit={(e) => void handleSubmit(e)} noValidate className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField
            label="Written Source Type"
            description="Identifies where the written request came from."
            error={errors.channel}
            required
          >
            {({ id, describedBy, hasError }) => (
              <Select
                id={id}
                aria-describedby={describedBy}
                hasError={hasError}
                disabled={isBusy}
                value={channel}
                onChange={(e) => setChannel(e.target.value as WrittenChannelOption)}
                options={CHANNEL_OPTIONS}
              />
            )}
          </FormField>

          <FormField
            label="Source Label (Optional)"
            description="Helpful when adding multiple messages or follow-up emails."
            error={errors.title}
          >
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
                placeholder="e.g. Initial WhatsApp message"
              />
            )}
          </FormField>
        </div>

        <FormField
          label="Client Written Request"
          description="Do not paraphrase or strip phrases like 'maybe', 'if possible', or 'not required'."
          error={errors.content}
          required
        >
          {({ id, describedBy, hasError }) => (
            <Textarea
              ref={contentRef}
              id={id}
              aria-describedby={describedBy}
              hasError={hasError}
              disabled={isBusy}
              rows={6}
              showCount
              value={content}
              onChange={(e) => {
                setContent(e.target.value);
                if (errors.content) {
                  setErrors((prev) => ({ ...prev, content: undefined }));
                }
              }}
              placeholder="Hi, I need an online store for my clothing business. It should work on mobile, display products, and allow customers to make payments. I will provide the product photographs."
            />
          )}
        </FormField>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="inline-flex items-center gap-1.5 text-xs text-[var(--cf-text-muted)]">
            <FileText className="h-3.5 w-3.5" aria-hidden="true" />
            <span>
              Maximum {INTAKE_LIMITS.MAX_SOURCE_CONTENT_LENGTH.toLocaleString()} characters per
              source.
            </span>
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
                  <span>Save Written Source</span>
                </>
              ) : (
                <>
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  <span>Add Written Source</span>
                </>
              )}
            </Button>
          </div>
        </div>
      </form>
    </Card>
  );
}
