import { PROJECT_CATEGORIES } from "../../../config/categories";
import { Card } from "../../../shared/components/Card";
import { FormField, Input, Select, Textarea } from "../../../shared/components/FormControls";
import type { ProjectMetadataDraft } from "../types";
import { INTAKE_LIMITS, type FieldErrors } from "../validation";

interface ProjectMetadataFormProps {
  metadata: ProjectMetadataDraft;
  createdAt: string;
  errors: FieldErrors;
  onChange: (patch: Partial<ProjectMetadataDraft>) => void;
  titleInputRef?: React.RefObject<HTMLInputElement | null>;
}

export function ProjectMetadataForm({
  metadata,
  createdAt,
  errors,
  onChange,
  titleInputRef,
}: ProjectMetadataFormProps) {
  const formattedCreatedAt = new Date(createdAt).toLocaleString();

  return (
    <Card
      title="Project Information"
      subtitle="Define basic project metadata before capturing client requests or meeting notes."
    >
      <div className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField
            label="Project Title"
            description="A short name identifying the client engagement."
            error={errors.title}
            required
          >
            {({ id, describedBy, hasError }) => (
              <Input
                ref={titleInputRef}
                id={id}
                aria-describedby={describedBy}
                hasError={hasError}
                maxLength={INTAKE_LIMITS.MAX_PROJECT_TITLE_LENGTH}
                value={metadata.title}
                onChange={(e) => onChange({ title: e.target.value })}
                placeholder="e.g. E-commerce Website for Clothing Brand"
              />
            )}
          </FormField>

          <FormField
            label="Project Category"
            description="Helps future ambiguity detection look for category-specific gaps."
            error={errors.category}
            required
          >
            {({ id, describedBy, hasError }) => (
              <Select
                id={id}
                aria-describedby={describedBy}
                hasError={hasError}
                value={metadata.category}
                onChange={(e) => onChange({ category: e.target.value })}
                options={PROJECT_CATEGORIES.map((cat) => ({
                  value: cat.id,
                  label: cat.label,
                }))}
              />
            )}
          </FormField>
        </div>

        <FormField
          label="Project Description (Optional)"
          description="Internal context entered by you. This is not treated as direct client-confirmed evidence."
          error={errors.description}
        >
          {({ id, describedBy, hasError }) => (
            <Textarea
              id={id}
              aria-describedby={describedBy}
              hasError={hasError}
              maxLength={INTAKE_LIMITS.MAX_PROJECT_DESCRIPTION_LENGTH}
              showCount
              value={metadata.description}
              onChange={(e) => onChange({ description: e.target.value })}
              placeholder="Optional summary of the engagement context or background..."
            />
          )}
        </FormField>

        <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/60 px-3.5 py-2.5 text-xs text-[var(--cf-text-secondary)]">
          <span>
            <strong>Draft created:</strong> {formattedCreatedAt}
          </span>
          <span>No deadline is assumed unless stated and confirmed in client sources.</span>
        </div>
      </div>
    </Card>
  );
}
