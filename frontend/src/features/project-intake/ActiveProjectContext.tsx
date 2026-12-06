import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useOptionalAuth } from "../auth/AuthContext";

export interface ActiveProjectSummary {
  projectId: string;
  title: string;
  category: string;
  workflowStatus: string;
  sourceCount: number;
}

interface ActiveProjectContextValue {
  activeProject: ActiveProjectSummary | null;
  setActiveProject: (project: ActiveProjectSummary | null) => void;
  clearActiveProject: () => void;
}

const STORAGE_KEY = "clarifyflow_active_project_v1";
const ActiveProjectContext = createContext<ActiveProjectContextValue | null>(null);

function readStoredProject(): ActiveProjectSummary | null {
  try {
    if (typeof window === "undefined" || !window.sessionStorage) return null;
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<ActiveProjectSummary>;
    if (parsed && typeof parsed.projectId === "string" && typeof parsed.title === "string") {
      return {
        projectId: parsed.projectId,
        title: parsed.title,
        category: typeof parsed.category === "string" ? parsed.category : "website_development",
        workflowStatus:
          typeof parsed.workflowStatus === "string" ? parsed.workflowStatus : "new_project",
        sourceCount: typeof parsed.sourceCount === "number" ? parsed.sourceCount : 0,
      };
    }
    return null;
  } catch {
    return null;
  }
}

export function ActiveProjectProvider({ children }: { children: ReactNode }) {
  const auth = useOptionalAuth();
  const [activeProject, setActiveProjectState] = useState<ActiveProjectSummary | null>(() =>
    readStoredProject()
  );
  const previousUserIdRef = useRef<string | null>(auth?.session?.user?.id ?? null);

  const setActiveProject = useCallback((project: ActiveProjectSummary | null) => {
    setActiveProjectState(project);
    try {
      if (typeof window !== "undefined" && window.sessionStorage) {
        if (project) {
          window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(project));
        } else {
          window.sessionStorage.removeItem(STORAGE_KEY);
        }
      }
    } catch {
      // Ignore storage failures in restricted contexts
    }
  }, []);

  const clearActiveProject = useCallback(() => {
    setActiveProject(null);
  }, [setActiveProject]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const handleCleared = () => {
      clearActiveProject();
    };
    window.addEventListener("clarifyflow:session-cleared", handleCleared);
    return () => {
      window.removeEventListener("clarifyflow:session-cleared", handleCleared);
    };
  }, [clearActiveProject]);

  const authLoading = auth?.isLoading ?? false;
  const authRequired = auth?.authRequired ?? false;
  const authSession = auth?.session ?? null;
  const currentUserId = authSession?.user?.id ?? null;

  useEffect(() => {
    if (!auth || authLoading) return;
    if (authRequired && !authSession) {
      clearActiveProject();
    } else if (
      previousUserIdRef.current !== null &&
      currentUserId !== null &&
      previousUserIdRef.current !== currentUserId
    ) {
      clearActiveProject();
    }
    previousUserIdRef.current = currentUserId;
  }, [auth, authLoading, authRequired, authSession, currentUserId, clearActiveProject]);

  return (
    <ActiveProjectContext.Provider value={{ activeProject, setActiveProject, clearActiveProject }}>
      {children}
    </ActiveProjectContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useOptionalActiveProject(): ActiveProjectContextValue | null {
  return useContext(ActiveProjectContext);
}
