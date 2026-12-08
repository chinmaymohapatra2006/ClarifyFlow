import {
  FolderOpen,
  LogOut,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Sun,
  X,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { PRIMARY_NAVIGATION, type NavigationItem } from "../../config/navigation";
import { useOptionalAuth } from "../../features/auth/AuthContext";
import { useOptionalActiveProject } from "../../features/project-intake/ActiveProjectContext";
import { useTheme } from "../../theme/ThemeContext";
import { Button } from "../components/Button";
import { formatWorkflowStatus } from "../utils/formatters";

export interface AppShellProps {
  pageTitle?: string;
  headerStatus?: ReactNode;
  headerActions?: ReactNode;
  children: ReactNode;
}

export function AppShell({
  pageTitle = "Overview",
  headerStatus,
  headerActions,
  children,
}: AppShellProps) {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const { resolvedTheme, toggleTheme } = useTheme();
  const auth = useOptionalAuth();
  const projectCtx = useOptionalActiveProject();
  const location = useLocation();
  const mobileCloseBtnRef = useRef<HTMLButtonElement | null>(null);
  const mobileMenuBtnRef = useRef<HTMLButtonElement | null>(null);
  const mobileDrawerRef = useRef<HTMLDivElement | null>(null);

  const searchParams = new URLSearchParams(location.search);
  const urlProjectId = searchParams.get("projectId");
  const urlTab = searchParams.get("tab") ?? "capture";
  const activeProject = projectCtx?.activeProject ?? null;
  const resolvedProjectId = urlProjectId ?? activeProject?.projectId ?? null;

  const handleSignOut = async () => {
    if (!auth || signingOut) return;
    setSigningOut(true);
    try {
      await auth.signOut();
    } finally {
      setSigningOut(false);
    }
  };

  useEffect(() => {
    if (!mobileNavOpen) return;
    const focusTimer = window.setTimeout(() => {
      mobileCloseBtnRef.current?.focus();
    }, 0);

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMobileNavOpen(false);
        mobileMenuBtnRef.current?.focus();
        return;
      }
      if (event.key === "Tab" && mobileDrawerRef.current) {
        const focusable = Array.from(
          mobileDrawerRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
          )
        );
        if (focusable.length === 0) {
          event.preventDefault();
          mobileDrawerRef.current.focus();
          return;
        }
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      window.clearTimeout(focusTimer);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [mobileNavOpen]);

  const resolveItemDestination = (item: NavigationItem): string => {
    if (item.id === "new-project") {
      return "/projects/new?new=1";
    }
    if (item.group === "workflow" && resolvedProjectId && item.tabId) {
      return `/projects/new?projectId=${encodeURIComponent(resolvedProjectId)}&tab=${item.tabId}`;
    }
    return item.path;
  };

  const isItemActive = (item: NavigationItem): boolean => {
    if (item.id === "overview") {
      return location.pathname === "/";
    }
    if (item.id === "project-history") {
      return location.pathname === "/projects";
    }
    if (item.id === "new-project") {
      return (
        location.pathname === "/projects/new" && !urlProjectId && searchParams.get("tab") === null
      );
    }
    if (item.group === "workflow") {
      if (location.pathname === item.path && item.path !== "/projects/new") {
        return true;
      }
      if (location.pathname === "/projects/new" && (urlProjectId || searchParams.get("tab"))) {
        if (item.tabId === "capture") {
          return urlTab === "capture" || urlTab === "review";
        }
        return urlTab === item.tabId;
      }
    }
    return false;
  };

  const renderNavGroup = (
    items: NavigationItem[],
    heading: string,
    collapsed: boolean,
    onNavigate?: () => void
  ) => (
    <div className="space-y-1">
      {!collapsed && (
        <p className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--cf-text-muted)]">
          {heading}
        </p>
      )}
      {items.map((item) => {
        const Icon = item.icon;
        if (!item.available) {
          return (
            <div
              key={item.id}
              aria-disabled="true"
              title={`${item.label} (${item.badge ?? "Unavailable"})`}
              className={`flex items-center gap-3 rounded-[var(--cf-radius-md)] px-3 py-2 text-sm text-[var(--cf-text-muted)] opacity-60 cursor-not-allowed ${
                collapsed ? "justify-center" : "justify-between"
              }`}
            >
              <span className="flex items-center gap-3 min-w-0">
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                {!collapsed && <span className="truncate">{item.label}</span>}
              </span>
            </div>
          );
        }

        const active = isItemActive(item);
        const destination = resolveItemDestination(item);

        return (
          <Link
            key={item.id}
            to={destination}
            title={collapsed ? item.label : undefined}
            aria-label={collapsed ? item.label : undefined}
            aria-current={active ? "page" : undefined}
            onClick={onNavigate}
            className={`flex min-h-[2.375rem] items-center gap-3 rounded-[var(--cf-radius-md)] px-3 py-2 text-sm font-medium transition-colors ${
              collapsed ? "justify-center" : ""
            } ${
              active
                ? "bg-[var(--cf-primary-subtle)] text-[var(--cf-primary)]"
                : "text-[var(--cf-text-secondary)] hover:bg-[var(--cf-surface-muted)] hover:text-[var(--cf-text-primary)]"
            }`}
          >
            <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
            {!collapsed && <span className="truncate">{item.label}</span>}
          </Link>
        );
      })}
    </div>
  );

  const workspaceItems = PRIMARY_NAVIGATION.filter((i) => i.group === "workspace");
  const workflowItems = PRIMARY_NAVIGATION.filter((i) => i.group === "workflow");

  const renderNavContent = (collapsed: boolean, onNavigate?: () => void) => (
    <div className="flex flex-1 flex-col justify-between overflow-y-auto px-2.5 py-4">
      <nav aria-label="Primary navigation" className="space-y-5">
        {renderNavGroup(workspaceItems, "Workspace", collapsed, onNavigate)}
        {renderNavGroup(
          workflowItems,
          activeProject ? "Active Project" : "Workflow Stages",
          collapsed,
          onNavigate
        )}
      </nav>

      {!collapsed && activeProject && (
        <div className="mt-4 rounded-[var(--cf-radius-md)] border border-[var(--cf-border)] bg-[var(--cf-surface-muted)]/50 p-3 text-xs">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-[var(--cf-text-muted)]">
            Open Project
          </p>
          <p className="mt-1 truncate font-semibold text-[var(--cf-text-primary)]">
            {activeProject.title}
          </p>
          <p className="mt-0.5 text-[11px] text-[var(--cf-text-secondary)]">
            {formatWorkflowStatus(activeProject.workflowStatus)} · {activeProject.sourceCount}{" "}
            source{activeProject.sourceCount === 1 ? "" : "s"}
          </p>
        </div>
      )}
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[var(--cf-bg)] text-[var(--cf-text-primary)]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[var(--cf-z-toast)] focus:rounded-[var(--cf-radius-md)] focus:bg-[var(--cf-primary)] focus:px-3 focus:py-2 focus:text-xs focus:font-semibold focus:text-[var(--cf-primary-foreground)]"
      >
        Skip to main content
      </a>

      {/* Desktop Collapsible Sidebar */}
      <aside
        aria-label="Sidebar"
        className={`hidden md:flex md:flex-col md:shrink-0 border-r border-[var(--cf-border)] bg-[var(--cf-surface)] transition-[width] duration-150 ${
          sidebarCollapsed
            ? "md:w-[var(--cf-sidebar-collapsed-width)]"
            : "md:w-[var(--cf-sidebar-width)]"
        }`}
      >
        <div className="flex h-[var(--cf-header-height)] items-center justify-between border-b border-[var(--cf-border)] px-3">
          {!sidebarCollapsed && (
            <Link
              to="/"
              className="flex items-center gap-2.5 min-w-0 rounded-[var(--cf-radius-sm)]"
            >
              <div
                aria-hidden="true"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[var(--cf-radius-md)] bg-[var(--cf-primary)] text-xs font-bold text-[var(--cf-primary-foreground)]"
              >
                CF
              </div>
              <span className="truncate text-sm font-semibold tracking-tight text-[var(--cf-text-primary)]">
                ClarifyFlow
              </span>
            </Link>
          )}
          <Button
            variant="ghost"
            size="icon"
            title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-expanded={!sidebarCollapsed}
            onClick={() => setSidebarCollapsed((prev) => !prev)}
          >
            {sidebarCollapsed ? (
              <PanelLeftOpen className="h-4 w-4" aria-hidden="true" />
            ) : (
              <PanelLeftClose className="h-4 w-4" aria-hidden="true" />
            )}
          </Button>
        </div>

        {renderNavContent(sidebarCollapsed)}
      </aside>

      {/* Mobile Navigation Drawer */}
      {mobileNavOpen && (
        <div
          ref={mobileDrawerRef}
          role="dialog"
          aria-modal="true"
          aria-label="Mobile navigation drawer"
          tabIndex={-1}
          className="fixed inset-0 z-[var(--cf-z-drawer)] flex md:hidden"
        >
          <div
            aria-hidden="true"
            className="fixed inset-0 bg-[var(--cf-backdrop)]"
            onClick={() => {
              setMobileNavOpen(false);
              mobileMenuBtnRef.current?.focus();
            }}
          />
          <aside
            aria-label="Mobile navigation"
            className="relative z-10 flex w-72 max-w-[85vw] flex-col border-r border-[var(--cf-border)] bg-[var(--cf-surface)] shadow-[var(--cf-shadow-lg)]"
          >
            <div className="flex h-[var(--cf-header-height)] items-center justify-between border-b border-[var(--cf-border)] px-4">
              <div className="flex items-center gap-2.5">
                <div
                  aria-hidden="true"
                  className="flex h-8 w-8 items-center justify-center rounded-[var(--cf-radius-md)] bg-[var(--cf-primary)] text-xs font-bold text-[var(--cf-primary-foreground)]"
                >
                  CF
                </div>
                <span className="text-sm font-semibold">ClarifyFlow</span>
              </div>
              <Button
                ref={mobileCloseBtnRef}
                variant="ghost"
                size="icon"
                aria-label="Close navigation menu"
                onClick={() => {
                  setMobileNavOpen(false);
                  mobileMenuBtnRef.current?.focus();
                }}
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>

            {renderNavContent(false, () => setMobileNavOpen(false))}

            {auth?.session && (
              <div className="border-t border-[var(--cf-border)] p-3 flex items-center justify-between gap-2">
                {auth.userEmail && (
                  <span className="truncate text-xs text-[var(--cf-text-muted)]">
                    {auth.userEmail}
                  </span>
                )}
                <Button
                  variant="outline"
                  size="sm"
                  aria-label="Sign out"
                  disabled={signingOut}
                  onClick={() => {
                    setMobileNavOpen(false);
                    void handleSignOut();
                  }}
                >
                  <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Sign Out</span>
                </Button>
              </div>
            )}
          </aside>
        </div>
      )}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-[var(--cf-z-sticky)] flex min-h-[var(--cf-header-height)] items-center justify-between gap-3 border-b border-[var(--cf-border)] bg-[var(--cf-surface)] px-4 py-2 sm:px-6">
          <div className="flex items-center gap-3 min-w-0">
            <Button
              ref={mobileMenuBtnRef}
              variant="ghost"
              size="icon"
              className="md:hidden shrink-0"
              aria-label="Open navigation menu"
              aria-expanded={mobileNavOpen}
              onClick={() => setMobileNavOpen(true)}
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </Button>
            <div className="flex flex-wrap items-center gap-2 min-w-0">
              <span className="text-sm font-semibold text-[var(--cf-text-primary)] truncate">
                {pageTitle}
              </span>
              {activeProject && (
                <Link
                  to={`/projects/new?projectId=${encodeURIComponent(activeProject.projectId)}`}
                  title={`Open ${activeProject.title}`}
                  className="hidden sm:inline-flex max-w-[16rem] items-center gap-1.5 rounded-full border border-[var(--cf-border)] bg-[var(--cf-surface-muted)] px-2.5 py-0.5 text-xs font-medium text-[var(--cf-text-secondary)] hover:border-[var(--cf-primary)] hover:text-[var(--cf-text-primary)] transition-colors"
                >
                  <FolderOpen
                    className="h-3 w-3 shrink-0 text-[var(--cf-primary)]"
                    aria-hidden="true"
                  />
                  <span className="truncate">{activeProject.title}</span>
                </Link>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2 sm:gap-3 shrink-0">
            <div className="hidden sm:flex items-center gap-2">{headerStatus}</div>
            {headerActions}
            {auth?.session && (
              <div className="hidden sm:flex items-center gap-2">
                {auth.userEmail && (
                  <span className="max-w-[10rem] truncate text-xs text-[var(--cf-text-muted)]">
                    {auth.userEmail}
                  </span>
                )}
                <Button
                  variant="ghost"
                  size="sm"
                  aria-label="Sign out"
                  disabled={signingOut}
                  onClick={() => void handleSignOut()}
                >
                  <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Sign Out</span>
                </Button>
              </div>
            )}
            <Button
              variant="ghost"
              size="icon"
              title={resolvedTheme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              aria-label={
                resolvedTheme === "dark" ? "Switch to light theme" : "Switch to dark theme"
              }
              onClick={toggleTheme}
            >
              {resolvedTheme === "dark" ? (
                <Sun className="h-4 w-4" aria-hidden="true" />
              ) : (
                <Moon className="h-4 w-4" aria-hidden="true" />
              )}
            </Button>
          </div>
        </header>

        <main
          id="main-content"
          tabIndex={-1}
          className="mx-auto w-full max-w-[var(--cf-content-max-width)] flex-1 px-4 py-6 sm:px-6 lg:py-8 focus:outline-none"
        >
          {children}
        </main>

        <footer className="border-t border-[var(--cf-border)] bg-[var(--cf-surface)]">
          <div className="mx-auto flex max-w-[var(--cf-content-max-width)] flex-col gap-1 px-4 py-4 text-xs text-[var(--cf-text-muted)] sm:flex-row sm:items-center sm:justify-between sm:px-6">
            <span>ClarifyFlow — Team Zero Dimension</span>
            <span>Clear requirements remain separate from AI proposals and client approvals.</span>
          </div>
        </footer>
      </div>
    </div>
  );
}
