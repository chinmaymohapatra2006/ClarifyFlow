import { LogOut, Menu, Moon, PanelLeftClose, PanelLeftOpen, Sun, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { PRIMARY_NAVIGATION } from "../../config/navigation";
import { useOptionalAuth } from "../../features/auth/AuthContext";
import { useTheme } from "../../theme/ThemeContext";
import { Button } from "../components/Button";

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
  const { resolvedTheme, toggleTheme } = useTheme();
  const auth = useOptionalAuth();

  useEffect(() => {
    if (!mobileNavOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMobileNavOpen(false);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [mobileNavOpen]);

  const renderNavItems = (collapsed: boolean, onNavigate?: () => void) => (
    <nav aria-label="Primary navigation" className="flex-1 space-y-1 px-2.5 py-4">
      {PRIMARY_NAVIGATION.map((item) => {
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
              {!collapsed && item.badge && (
                <span className="rounded bg-[var(--cf-surface-muted)] px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide">
                  {item.badge}
                </span>
              )}
            </div>
          );
        }

        return (
          <NavLink
            key={item.id}
            to={item.path}
            end
            onClick={onNavigate}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-[var(--cf-radius-md)] px-3 py-2 text-sm font-medium transition-colors ${
                collapsed ? "justify-center" : ""
              } ${
                isActive
                  ? "bg-[var(--cf-primary-subtle)] text-[var(--cf-primary)]"
                  : "text-[var(--cf-text-secondary)] hover:bg-[var(--cf-surface-muted)] hover:text-[var(--cf-text-primary)]"
              }`
            }
          >
            <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
            {!collapsed && <span className="truncate">{item.label}</span>}
          </NavLink>
        );
      })}
    </nav>
  );

  return (
    <div className="flex min-h-screen bg-[var(--cf-bg)] text-[var(--cf-text-primary)]">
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
            <div className="flex items-center gap-2.5 min-w-0">
              <div
                aria-hidden="true"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[var(--cf-radius-md)] bg-[var(--cf-primary)] text-xs font-bold text-[var(--cf-primary-foreground)]"
              >
                CF
              </div>
              <span className="truncate text-sm font-semibold tracking-tight">ClarifyFlow</span>
            </div>
          )}
          <Button
            variant="ghost"
            size="icon"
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

        {renderNavItems(sidebarCollapsed)}
      </aside>

      {/* Mobile Navigation Drawer */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-[var(--cf-z-drawer)] flex md:hidden" role="presentation">
          <div
            aria-hidden="true"
            className="fixed inset-0 bg-slate-950/60"
            onClick={() => setMobileNavOpen(false)}
          />
          <aside
            aria-label="Mobile navigation"
            className="relative z-10 flex w-64 max-w-[80vw] flex-col border-r border-[var(--cf-border)] bg-[var(--cf-surface)] shadow-[var(--cf-shadow-lg)]"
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
                variant="ghost"
                size="icon"
                aria-label="Close navigation menu"
                onClick={() => setMobileNavOpen(false)}
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>

            {renderNavItems(false, () => setMobileNavOpen(false))}
          </aside>
        </div>
      )}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-[var(--cf-z-sticky)] flex h-[var(--cf-header-height)] items-center justify-between gap-3 border-b border-[var(--cf-border)] bg-[var(--cf-surface)] px-4 sm:px-6">
          <div className="flex items-center gap-3 min-w-0">
            <Button
              variant="ghost"
              size="icon"
              className="md:hidden"
              aria-label="Open navigation menu"
              aria-expanded={mobileNavOpen}
              onClick={() => setMobileNavOpen(true)}
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </Button>
            <div className="flex items-center gap-2 min-w-0">
              <span className="text-sm font-semibold text-[var(--cf-text-primary)] truncate">
                {pageTitle}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2 sm:gap-3 shrink-0">
            {headerStatus}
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
                  onClick={() => void auth.signOut()}
                >
                  <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Sign Out</span>
                </Button>
              </div>
            )}
            <Button
              variant="ghost"
              size="icon"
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

        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 lg:py-8">
          {children}
        </main>

        <footer className="border-t border-[var(--cf-border)] bg-[var(--cf-surface)]">
          <div className="mx-auto flex max-w-6xl flex-col gap-1 px-4 py-4 text-xs text-[var(--cf-text-muted)] sm:flex-row sm:items-center sm:justify-between sm:px-6">
            <span>ClarifyFlow — Team Zero Dimension</span>
            <span>Confirmed requirements remain separate from AI proposals.</span>
          </div>
        </footer>
      </div>
    </div>
  );
}
