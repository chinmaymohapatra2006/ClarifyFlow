/**
 * Centralized project categories shared across intake forms and validation.
 * Synchronized with `backend/app/core/categories.py`.
 */

export interface ProjectCategoryOption {
  id: string;
  label: string;
  description: string;
}

export const PROJECT_CATEGORIES: readonly ProjectCategoryOption[] = [
  {
    id: "website_development",
    label: "Website Development",
    description: "Marketing sites, web portals, landing pages, and e-commerce storefronts.",
  },
  {
    id: "mobile_app_development",
    label: "Mobile Application Development",
    description: "iOS, Android, or cross-platform mobile applications.",
  },
  {
    id: "software_development",
    label: "Software Development",
    description: "Custom web apps, internal tools, APIs, and SaaS platforms.",
  },
  {
    id: "ui_ux_graphic_design",
    label: "UI/UX and Graphic Design",
    description: "Wireframes, design systems, prototypes, and visual assets.",
  },
  {
    id: "ai_ml_development",
    label: "AI/ML Development",
    description: "LLM workflows, classification pipelines, and data-driven features.",
  },
  {
    id: "automation",
    label: "Automation",
    description: "Workflow integrations, scheduled jobs, and operational scripting.",
  },
  {
    id: "other",
    label: "Other",
    description: "Projects outside the predefined categories.",
  },
] as const;

export const VALID_CATEGORY_IDS = new Set(PROJECT_CATEGORIES.map((c) => c.id));

export function getCategoryLabel(categoryId: string): string {
  return PROJECT_CATEGORIES.find((c) => c.id === categoryId)?.label ?? categoryId;
}
