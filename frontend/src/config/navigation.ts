import type { LucideIcon } from "lucide-react";
import {
  CheckSquare,
  ClipboardList,
  FileText,
  FolderKanban,
  FolderPlus,
  LayoutDashboard,
  MessageSquareMore,
  ScanSearch,
} from "lucide-react";
import type { WorkspaceTabId } from "../types/contracts";

export interface NavigationItem {
  id: string;
  label: string;
  path: string;
  icon: LucideIcon;
  group: "workspace" | "workflow";
  tabId?: WorkspaceTabId;
  available: boolean;
  badge?: string;
}

export const PRIMARY_NAVIGATION: NavigationItem[] = [
  {
    id: "overview",
    label: "Overview",
    path: "/",
    icon: LayoutDashboard,
    group: "workspace",
    available: true,
  },
  {
    id: "project-history",
    label: "Saved Projects",
    path: "/projects",
    icon: FolderKanban,
    group: "workspace",
    available: true,
  },
  {
    id: "new-project",
    label: "New Project",
    path: "/projects/new",
    icon: FolderPlus,
    group: "workspace",
    available: true,
  },
  {
    id: "current-project",
    label: "Current Project",
    path: "/projects/new",
    tabId: "capture",
    icon: ClipboardList,
    group: "workflow",
    available: true,
  },
  {
    id: "requirements",
    label: "Requirements",
    path: "/requirements",
    tabId: "extract",
    icon: CheckSquare,
    group: "workflow",
    available: true,
  },
  {
    id: "ambiguity",
    label: "Ambiguity Analysis",
    path: "/ambiguity",
    tabId: "ambiguity",
    icon: ScanSearch,
    group: "workflow",
    available: true,
  },
  {
    id: "clarifications",
    label: "Clarifications",
    path: "/clarifications",
    tabId: "clarifications",
    icon: MessageSquareMore,
    group: "workflow",
    available: true,
  },
  {
    id: "project-brief",
    label: "Project Brief",
    path: "/brief",
    tabId: "brief",
    icon: FileText,
    group: "workflow",
    available: true,
  },
];
