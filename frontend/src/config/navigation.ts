import type { LucideIcon } from "lucide-react";
import {
  CheckSquare,
  FileText,
  FolderPlus,
  History,
  LayoutDashboard,
  MessageSquareMore,
} from "lucide-react";

export interface NavigationItem {
  id: string;
  label: string;
  path: string;
  icon: LucideIcon;
  available: boolean;
  badge?: string;
}

export const PRIMARY_NAVIGATION: NavigationItem[] = [
  {
    id: "overview",
    label: "Overview",
    path: "/",
    icon: LayoutDashboard,
    available: true,
  },
  {
    id: "new-project",
    label: "New Project",
    path: "/projects/new",
    icon: FolderPlus,
    available: true,
  },
  {
    id: "requirements",
    label: "Requirements",
    path: "/requirements",
    icon: CheckSquare,
    available: false,
    badge: "Planned",
  },
  {
    id: "clarifications",
    label: "Clarifications",
    path: "/clarifications",
    icon: MessageSquareMore,
    available: true,
  },
  {
    id: "project-brief",
    label: "Project Brief",
    path: "/brief",
    icon: FileText,
    available: true,
  },
  {
    id: "project-history",
    label: "Saved Projects",
    path: "/projects",
    icon: History,
    available: true,
  },
];
