import { lazy, Suspense } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AuthProvider } from "./features/auth/AuthContext";
import { ActiveProjectProvider } from "./features/project-intake/ActiveProjectContext";
import { NewProjectPage } from "./pages/NewProjectPage";
import { OverviewPage } from "./pages/OverviewPage";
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

const LazyProjectsPage = lazy(() =>
  import("./pages/ProjectsPage").then((m) => ({ default: m.ProjectsPage }))
);
const LazyRequirementsPage = lazy(() =>
  import("./pages/RequirementsPage").then((m) => ({ default: m.RequirementsPage }))
);
const LazyAmbiguityPage = lazy(() =>
  import("./pages/AmbiguityPage").then((m) => ({ default: m.AmbiguityPage }))
);
const LazyClarificationsPage = lazy(() =>
  import("./pages/ClarificationsPage").then((m) => ({ default: m.ClarificationsPage }))
);
const LazyBriefPage = lazy(() =>
  import("./pages/BriefPage").then((m) => ({ default: m.BriefPage }))
);
const LazyNotFoundPage = lazy(() =>
  import("./pages/NotFoundPage").then((m) => ({ default: m.NotFoundPage }))
);

export function AppRoutes() {
  return (
    <Suspense fallback={null}>
      <Routes>
        <Route path="/" element={<OverviewPage />} />
        <Route path="/projects" element={<LazyProjectsPage />} />
        <Route path="/projects/new" element={<NewProjectPage />} />
        <Route path="/requirements" element={<LazyRequirementsPage />} />
        <Route path="/ambiguity" element={<LazyAmbiguityPage />} />
        <Route path="/clarifications" element={<LazyClarificationsPage />} />
        <Route path="/brief" element={<LazyBriefPage />} />
        {LazyComponentShowcasePage && (
          <Route path="/dev/components" element={<LazyComponentShowcasePage />} />
        )}
        <Route path="*" element={<LazyNotFoundPage />} />
      </Routes>
    </Suspense>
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
