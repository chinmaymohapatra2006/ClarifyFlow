import {
  useId,
  type InputHTMLAttributes,
  type ReactNode,
  type Ref,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";

export interface FormFieldProps {
  id?: string;
  label: string;
  description?: string;
  error?: string;
  required?: boolean;
  children: (fieldProps: {
    id: string;
    describedBy: string | undefined;
    hasError: boolean;
  }) => ReactNode;
}

export function FormField({
  id,
  label,
  description,
  error,
  required = false,
  children,
}: FormFieldProps) {
  const generatedId = useId();
  const fieldId = id ?? generatedId;
  const descriptionId = description ? `${fieldId}-desc` : undefined;
  const errorId = error ? `${fieldId}-error` : undefined;
  const describedBy = [descriptionId, errorId].filter(Boolean).join(" ") || undefined;

  return (
    <div className="space-y-1.5">
      <label
        htmlFor={fieldId}
        className="block text-sm font-medium text-[var(--cf-text-primary)]"
      >
        {label}
        {required && (
          <span className="ml-1 text-[var(--cf-danger)]" aria-hidden="true">
            *
          </span>
        )}
      </label>
      {children({ id: fieldId, describedBy, hasError: Boolean(error) })}
      {description && !error && (
        <p id={descriptionId} className="text-xs text-[var(--cf-text-muted)]">
          {description}
        </p>
      )}
      {error && (
        <p id={errorId} role="alert" className="text-xs font-medium text-[var(--cf-danger-text)]">
          {error}
        </p>
      )}
    </div>
  );
}

const CONTROL_BASE =
  "w-full rounded-[var(--cf-radius-md)] border bg-[var(--cf-surface)] px-3 py-2 text-sm text-[var(--cf-text-primary)] placeholder:text-[var(--cf-text-muted)] transition-colors disabled:cursor-not-allowed disabled:opacity-50";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  hasError?: boolean;
  ref?: Ref<HTMLInputElement>;
}

export function Input({ hasError = false, className = "", ref, ...props }: InputProps) {
  return (
    <input
      ref={ref}
      aria-invalid={hasError || undefined}
      className={`${CONTROL_BASE} ${
        hasError
          ? "border-[var(--cf-danger)] focus-visible:outline-[var(--cf-danger)]"
          : "border-[var(--cf-border-strong)]"
      } ${className}`}
      {...props}
    />
  );
}

export interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  hasError?: boolean;
  showCount?: boolean;
  ref?: Ref<HTMLTextAreaElement>;
}

export function Textarea({
  hasError = false,
  showCount = false,
  maxLength,
  value,
  defaultValue,
  className = "",
  ref,
  ...props
}: TextareaProps) {
  const currentLength =
    typeof value === "string"
      ? value.length
      : typeof defaultValue === "string"
        ? defaultValue.length
        : 0;

  return (
    <div className="space-y-1">
      <textarea
        ref={ref}
        aria-invalid={hasError || undefined}
        maxLength={maxLength}
        value={value}
        defaultValue={defaultValue}
        className={`${CONTROL_BASE} min-h-[6rem] resize-y ${
          hasError
            ? "border-[var(--cf-danger)] focus-visible:outline-[var(--cf-danger)]"
            : "border-[var(--cf-border-strong)]"
        } ${className}`}
        {...props}
      />
      {showCount && (
        <p className="text-right text-xs text-[var(--cf-text-muted)]">
          {maxLength ? `${currentLength} / ${maxLength}` : `${currentLength} characters`}
        </p>
      )}
    </div>
  );
}

export interface SelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  options: SelectOption[];
  hasError?: boolean;
}

export function Select({ options, hasError = false, className = "", ...props }: SelectProps) {
  return (
    <select
      aria-invalid={hasError || undefined}
      className={`${CONTROL_BASE} ${
        hasError ? "border-[var(--cf-danger)]" : "border-[var(--cf-border-strong)]"
      } ${className}`}
      {...props}
    >
      {options.map((option) => (
        <option key={option.value} value={option.value} disabled={option.disabled}>
          {option.label}
        </option>
      ))}
    </select>
  );
}

export interface CheckboxProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "type"> {
  label: string;
  description?: string;
}

export function Checkbox({ label, description, id, className = "", ...props }: CheckboxProps) {
  const generatedId = useId();
  const checkboxId = id ?? generatedId;

  return (
    <div className={`flex items-start gap-2.5 ${className}`}>
      <input
        id={checkboxId}
        type="checkbox"
        className="mt-0.5 h-4 w-4 rounded border-[var(--cf-border-strong)] accent-[var(--cf-primary)] cursor-pointer disabled:cursor-not-allowed"
        {...props}
      />
      <div className="space-y-0.5">
        <label
          htmlFor={checkboxId}
          className="text-sm font-medium text-[var(--cf-text-primary)] cursor-pointer"
        >
          {label}
        </label>
        {description && <p className="text-xs text-[var(--cf-text-muted)]">{description}</p>}
      </div>
    </div>
  );
}

export interface RadioOption {
  value: string;
  label: string;
  description?: string;
  disabled?: boolean;
}

export interface RadioGroupProps {
  name: string;
  legend: string;
  options: RadioOption[];
  value: string;
  onChange: (value: string) => void;
}

export function RadioGroup({ name, legend, options, value, onChange }: RadioGroupProps) {
  return (
    <fieldset className="space-y-2">
      <legend className="text-sm font-medium text-[var(--cf-text-primary)]">{legend}</legend>
      <div className="space-y-2">
        {options.map((option) => {
          const optionId = `${name}-${option.value}`;
          return (
            <div key={option.value} className="flex items-start gap-2.5">
              <input
                id={optionId}
                type="radio"
                name={name}
                value={option.value}
                checked={value === option.value}
                disabled={option.disabled}
                onChange={() => onChange(option.value)}
                className="mt-0.5 h-4 w-4 accent-[var(--cf-primary)] cursor-pointer disabled:cursor-not-allowed"
              />
              <div className="space-y-0.5">
                <label
                  htmlFor={optionId}
                  className="text-sm font-medium text-[var(--cf-text-primary)] cursor-pointer"
                >
                  {option.label}
                </label>
                {option.description && (
                  <p className="text-xs text-[var(--cf-text-muted)]">{option.description}</p>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </fieldset>
  );
}

export interface SwitchProps {
  id?: string;
  label: string;
  description?: string;
  checked: boolean;
  disabled?: boolean;
  onCheckedChange: (checked: boolean) => void;
}

export function Switch({
  id,
  label,
  description,
  checked,
  disabled = false,
  onCheckedChange,
}: SwitchProps) {
  const generatedId = useId();
  const switchId = id ?? generatedId;

  return (
    <div className="flex items-center justify-between gap-4">
      <div className="space-y-0.5">
        <label
          htmlFor={switchId}
          className="text-sm font-medium text-[var(--cf-text-primary)] cursor-pointer"
        >
          {label}
        </label>
        {description && <p className="text-xs text-[var(--cf-text-muted)]">{description}</p>}
      </div>
      <button
        id={switchId}
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onCheckedChange(!checked)}
        className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors cursor-pointer disabled:cursor-not-allowed disabled:opacity-50 ${
          checked
            ? "border-[var(--cf-primary)] bg-[var(--cf-primary)]"
            : "border-[var(--cf-border-strong)] bg-[var(--cf-surface-muted)]"
        }`}
      >
        <span
          aria-hidden="true"
          className={`inline-block h-4 w-4 transform rounded-full bg-white shadow-xs transition-transform ${
            checked ? "translate-x-5.5" : "translate-x-1"
          }`}
        />
      </button>
    </div>
  );
}
