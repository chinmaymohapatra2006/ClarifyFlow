import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AuthProvider } from "./features/auth/AuthContext";
import { BriefPage } from "./pages/BriefPage";
import { ClarificationsPage } from "./pages/ClarificationsPage";
import { ComponentShowcasePage } from "./pages/ComponentShowcasePage";
import { NewProjectPage } from "./pages/NewProjectPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { OverviewPage } from "./pages/OverviewPage";
import { ProjectsPage } from "./pages/ProjectsPage";
import { ToastProvider } from "./shared/components/ToastContext";
import { ThemeProvider } from "./theme/ThemeContext";

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<OverviewPage />} />
      <Route path="/projects" element={<ProjectsPage />} />
      <Route path="/projects/new" element={<NewProjectPage />} />
      <Route path="/clarifications" element={<ClarificationsPage />} />
      <Route path="/brief" element={<BriefPage />} />
      <Route path="/dev/components" element={<ComponentShowcasePage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}

export function App() {
  return (
    <ThemeProvider>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </ThemeProvider>
  );
}

export default App;
