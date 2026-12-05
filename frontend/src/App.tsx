import { lazy, Suspense } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AuthProvider } from "./features/auth/AuthContext";
import { ActiveProjectProvider } from "./features/project-intake/ActiveProjectContext";
import { AmbiguityPage } from "./pages/AmbiguityPage";
import { BriefPage } from "./pages/BriefPage";
import { ClarificationsPage } from "./pages/ClarificationsPage";
import { NewProjectPage } from "./pages/NewProjectPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { OverviewPage } from "./pages/OverviewPage";
import { ProjectsPage } from "./pages/ProjectsPage";
import { RequirementsPage } from "./pages/RequirementsPage";
import { ToastProvider } from "./shared/components/ToastContext";
import { ThemeProvider } from "./theme/ThemeContext";

const SHOW_DEV_SHOWCASE = import.meta.env.DEV || import.meta.env.MODE === "test";
const ComponentShowcaseModule = SHOW_DEV_SHOWCASE
  ? import("./pages/ComponentShowcasePage").then((m) => ({
      default: m.ComponentShowcasePage,
    }))
  : null;
const LazyComponentShowcasePage = ComponentShowcaseModule
  ? lazy(() => ComponentShowcaseModule)
  : null;

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<OverviewPage />} />
      <Route path="/projects" element={<ProjectsPage />} />
      <Route path="/projects/new" element={<NewProjectPage />} />
      <Route path="/requirements" element={<RequirementsPage />} />
      <Route path="/ambiguity" element={<AmbiguityPage />} />
      <Route path="/clarifications" element={<ClarificationsPage />} />
      <Route path="/brief" element={<BriefPage />} />
      {LazyComponentShowcasePage && (
        <Route
          path="/dev/components"
          element={
            <Suspense fallback={null}>
              <LazyComponentShowcasePage />
            </Suspense>
          }
        />
      )}
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}

export function App() {
  return (
    <ThemeProvider>
      <ToastProvider>
        <AuthProvider>
          <ActiveProjectProvider>
            <BrowserRouter>
              <AppRoutes />
            </BrowserRouter>
          </ActiveProjectProvider>
        </AuthProvider>
      </ToastProvider>
    </ThemeProvider>
  );
}

export default App;
