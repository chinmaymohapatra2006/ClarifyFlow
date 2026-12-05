import { Check, ChevronDown } from "lucide-react";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";

export interface DropdownOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface DropdownProps {
  label: string;
  options: DropdownOption[];
  selectedValue?: string;
  onSelect: (value: string) => void;
  placeholder?: string;
  align?: "left" | "right";
}

export function Dropdown({
  label,
  options,
  selectedValue,
  onSelect,
  placeholder = "Select option",
  align = "left",
}: DropdownProps) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const itemRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const menuId = useId();

  const selectedOption = options.find((opt) => opt.value === selectedValue);
  const enabledIndices = options
    .map((opt, idx) => (opt.disabled ? -1 : idx))
    .filter((idx) => idx !== -1);

  useEffect(() => {
    if (!open) return;

    const handleClickOutside = (event: MouseEvent) => {
      if (!containerRef.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    };

    const handleEscape = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };

    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleEscape);
    };
  }, [open]);

  const handleMenuKeyDown = (event: KeyboardEvent<HTMLButtonElement>, currentIdx: number) => {
    if (enabledIndices.length === 0) return;
    const pos = enabledIndices.indexOf(currentIdx);

    if (event.key === "ArrowDown") {
      event.preventDefault();
      const nextIdx = enabledIndices[(pos + 1) % enabledIndices.length];
      itemRefs.current[nextIdx]?.focus();
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      const prevIdx = enabledIndices[(pos - 1 + enabledIndices.length) % enabledIndices.length];
      itemRefs.current[prevIdx]?.focus();
    }
  };

  return (
    <div ref={containerRef} className="relative inline-block text-left">
      <button
        ref={triggerRef}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={menuId}
        onClick={() => setOpen((prev) => !prev)}
        className="inline-flex items-center justify-between gap-2 rounded-[var(--cf-radius-md)] border border-[var(--cf-border-strong)] bg-[var(--cf-surface)] px-3 py-2 text-sm font-medium text-[var(--cf-text-primary)] hover:bg-[var(--cf-surface-hover)] transition-colors cursor-pointer"
      >
        <span>{selectedOption?.label ?? placeholder ?? label}</span>
        <ChevronDown className="h-4 w-4 text-[var(--cf-text-muted)]" aria-hidden="true" />
      </button>

      {open && (
        <div
          id={menuId}
          role="menu"
          aria-label={label}
          className={`absolute z-[var(--cf-z-dropdown)] mt-1.5 min-w-[12rem] rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface)] p-1 shadow-[var(--cf-shadow-md)] ${
            align === "right" ? "right-0" : "left-0"
          }`}
        >
          {options.map((option, index) => {
            const isSelected = option.value === selectedValue;
            return (
              <button
                key={option.value}
                ref={(el) => {
                  itemRefs.current[index] = el;
                }}
                type="button"
                role="menuitemradio"
                aria-checked={isSelected}
                disabled={option.disabled}
                onClick={() => {
                  onSelect(option.value);
                  setOpen(false);
                  triggerRef.current?.focus();
                }}
                onKeyDown={(event) => handleMenuKeyDown(event, index)}
                className="flex w-full items-center justify-between gap-2 rounded-[var(--cf-radius-sm)] px-2.5 py-1.5 text-left text-sm text-[var(--cf-text-primary)] hover:bg-[var(--cf-surface-muted)] disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
              >
                <span>{option.label}</span>
                {isSelected && (
                  <Check className="h-4 w-4 text-[var(--cf-primary)]" aria-hidden="true" />
                )}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
