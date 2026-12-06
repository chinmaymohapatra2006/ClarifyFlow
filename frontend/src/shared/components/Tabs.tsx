import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

export interface TabItem {
  id: string;
  label: string;
  disabled?: boolean;
  keepMounted?: boolean;
  content: ReactNode;
}

export interface TabsProps {
  items: TabItem[];
  activeTabId?: string;
  defaultTabId?: string;
  onTabChange?: (tabId: string) => void;
  ariaLabel?: string;
  keepMounted?: boolean;
}

export function Tabs({
  items,
  activeTabId,
  defaultTabId,
  onTabChange,
  ariaLabel = "Sections",
  keepMounted = false,
}: TabsProps) {
  const baseId = useId();
  const [internalTabId, setInternalTabId] = useState<string>(
    () => defaultTabId ?? items.find((item) => !item.disabled)?.id ?? items[0]?.id ?? ""
  );
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  const currentTabId = activeTabId ?? internalTabId;

  const selectTab = (tabId: string) => {
    if (activeTabId === undefined) {
      setInternalTabId(tabId);
    }
    onTabChange?.(tabId);
  };

  const enabledTabs = items.filter((item) => !item.disabled);

  const handleKeyDown = (event: KeyboardEvent<HTMLButtonElement>, currentIndex: number) => {
    if (enabledTabs.length === 0) return;

    let nextTab: TabItem | undefined;
    if (event.key === "ArrowRight") {
      nextTab = enabledTabs[(currentIndex + 1) % enabledTabs.length];
    } else if (event.key === "ArrowLeft") {
      nextTab = enabledTabs[(currentIndex - 1 + enabledTabs.length) % enabledTabs.length];
    } else if (event.key === "Home") {
      nextTab = enabledTabs[0];
    } else if (event.key === "End") {
      nextTab = enabledTabs[enabledTabs.length - 1];
    }

    if (nextTab) {
      event.preventDefault();
      selectTab(nextTab.id);
      tabRefs.current[nextTab.id]?.focus();
    }
  };

  const activeItem = items.find((item) => item.id === currentTabId) ?? items[0];

  return (
    <div className="space-y-4">
      <div
        role="tablist"
        aria-label={ariaLabel}
        className="flex flex-wrap gap-1 border-b border-[var(--cf-border)]"
      >
        {items.map((item) => {
          const isSelected = item.id === activeItem?.id;
          const enabledIndex = enabledTabs.findIndex((t) => t.id === item.id);
          return (
            <button
              key={item.id}
              ref={(el) => {
                tabRefs.current[item.id] = el;
              }}
              id={`${baseId}-tab-${item.id}`}
              role="tab"
              type="button"
              aria-selected={isSelected}
              aria-controls={`${baseId}-panel-${item.id}`}
              tabIndex={isSelected ? 0 : -1}
              disabled={item.disabled}
              onClick={() => selectTab(item.id)}
              onKeyDown={(event) => handleKeyDown(event, enabledIndex)}
              className={`-mb-px min-h-[2.5rem] border-b-2 px-3.5 py-2 text-sm font-medium transition-colors cursor-pointer disabled:cursor-not-allowed disabled:opacity-40 ${
                isSelected
                  ? "border-[var(--cf-primary)] text-[var(--cf-primary)]"
                  : "border-transparent text-[var(--cf-text-muted)] hover:border-[var(--cf-border-strong)] hover:text-[var(--cf-text-primary)]"
              }`}
            >
              {item.label}
            </button>
          );
        })}
      </div>

      {items
        .filter((item) => item.id === activeItem?.id || Boolean(item.keepMounted ?? keepMounted))
        .map((item) => {
          const isSelected = item.id === activeItem?.id;
          return (
            <div
              key={item.id}
              id={`${baseId}-panel-${item.id}`}
              role="tabpanel"
              aria-labelledby={`${baseId}-tab-${item.id}`}
              tabIndex={isSelected ? 0 : -1}
              hidden={!isSelected}
              aria-hidden={!isSelected || undefined}
              className="rounded-[var(--cf-radius-md)]"
            >
              {item.content}
            </div>
          );
        })}
    </div>
  );
}
