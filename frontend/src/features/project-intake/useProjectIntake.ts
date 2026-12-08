import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { ApiClientError } from "../../api/client";
import {
  addProjectSource,
  completeProjectIntake,
  createProject,
  deleteProject,
  deleteProjectSource,
  getProject,
  listProjects,
  updateProject,
  updateProjectSource,
} from "../../api/projects";
import { PROJECT_CATEGORIES } from "../../config/categories";
import type {
  IntakeValidationResponse,
  Project,
  ProjectSummaryResponse,
} from "../../types/contracts";
import {
  fromBackendProject,
  fromBackendSourceRecord,
  mapWrittenChannelToSourceType,
  toProjectCreateRequest,
} from "./serialization";
import type {
  IntakeSourceRecord,
  MeetingNotesInput,
  ProjectIntakeDraft,
  ProjectMetadataDraft,
  WrittenSourceInput,
} from "./types";

interface IntakeState {
  draft: ProjectIntakeDraft;
  nextSourceCounter: number;
  editingSourceId: string | null;
}

type IntakeAction =
  | { type: "UPDATE_METADATA"; payload: Partial<ProjectMetadataDraft>; timestamp: string }
  | { type: "ADD_LOCAL_WRITTEN"; payload: WrittenSourceInput; timestamp: string }
  | {
      type: "UPDATE_LOCAL_WRITTEN";
      sourceId: string;
      payload: WrittenSourceInput;
      timestamp: string;
    }
  | { type: "ADD_LOCAL_MEETING"; payload: MeetingNotesInput; timestamp: string }
  | {
      type: "UPDATE_LOCAL_MEETING";
      sourceId: string;
      payload: MeetingNotesInput;
      timestamp: string;
    }
  | { type: "REMOVE_LOCAL_SOURCE"; sourceId: string; timestamp: string }
  | { type: "MOVE_SOURCE"; sourceId: string; direction: "up" | "down"; timestamp: string }
  | { type: "SET_EDITING_SOURCE"; sourceId: string | null }
  | { type: "SYNC_FROM_BACKEND"; project: Project }
  | { type: "APPEND_BACKEND_SOURCE"; source: IntakeSourceRecord }
  | { type: "REPLACE_BACKEND_SOURCE"; source: IntakeSourceRecord }
  | { type: "RESET_DRAFT"; timestamp: string };

function formatSourceId(counter: number): string {
  return `SRC-${String(counter).padStart(3, "0")}`;
}

function createInitialState(timestamp = new Date().toISOString()): IntakeState {
  return {
    draft: {
      project_id: "PROJ-DRAFT-001",
      isBackendSynced: false,
      workflowStatus: "new_project",
      created_at: timestamp,
      updated_at: timestamp,
      metadata: {
        title: "",
        description: "",
        category: PROJECT_CATEGORIES[0].id,
      },
      sources: [],
    },
    nextSourceCounter: 1,
    editingSourceId: null,
  };
}

function intakeReducer(state: IntakeState, action: IntakeAction): IntakeState {
  switch (action.type) {
    case "UPDATE_METADATA":
      return {
        ...state,
        draft: {
          ...state.draft,
          updated_at: action.timestamp,
          metadata: {
            ...state.draft.metadata,
            ...action.payload,
          },
        },
      };

    case "ADD_LOCAL_WRITTEN": {
      const newSource: IntakeSourceRecord = {
        source_id: formatSourceId(state.nextSourceCounter),
        project_id: state.draft.project_id,
        source_type: mapWrittenChannelToSourceType(action.payload.channel),
        channel_kind: "written",
        title: action.payload.title?.trim() || null,
        content: action.payload.content,
        entered_by: "freelancer",
        evidence_origin: "client_direct",
        client_confirmation: "unverified",
        source_date: null,
        created_at: action.timestamp,
      };
      return {
        ...state,
        nextSourceCounter: state.nextSourceCounter + 1,
        draft: {
          ...state.draft,
          workflowStatus: "input_added",
          updated_at: action.timestamp,
          sources: [...state.draft.sources, newSource],
        },
      };
    }

    case "UPDATE_LOCAL_WRITTEN":
      return {
        ...state,
        editingSourceId: null,
        draft: {
          ...state.draft,
          updated_at: action.timestamp,
          sources: state.draft.sources.map((src) =>
            src.source_id === action.sourceId
              ? {
                  ...src,
                  source_type: mapWrittenChannelToSourceType(action.payload.channel),
                  title: action.payload.title?.trim() || null,
                  content: action.payload.content,
                }
              : src
          ),
        },
      };

    case "ADD_LOCAL_MEETING": {
      const dateStr = action.payload.meetingDate?.trim() || null;
      const newSource: IntakeSourceRecord = {
        source_id: formatSourceId(state.nextSourceCounter),
        project_id: state.draft.project_id,
        source_type: action.payload.meetingType,
        channel_kind: "meeting",
        title: action.payload.title?.trim() || null,
        content: action.payload.notes,
        entered_by: "freelancer",
        evidence_origin: "freelancer_meeting_notes",
        client_confirmation: "unverified",
        source_date: dateStr,
        created_at: action.timestamp,
      };
      return {
        ...state,
        nextSourceCounter: state.nextSourceCounter + 1,
        draft: {
          ...state.draft,
          workflowStatus: "input_added",
          updated_at: action.timestamp,
          sources: [...state.draft.sources, newSource],
        },
      };
    }

    case "UPDATE_LOCAL_MEETING": {
      const dateStr = action.payload.meetingDate?.trim() || null;
      return {
        ...state,
        editingSourceId: null,
        draft: {
          ...state.draft,
          updated_at: action.timestamp,
          sources: state.draft.sources.map((src) =>
            src.source_id === action.sourceId
              ? {
                  ...src,
                  source_type: action.payload.meetingType,
                  title: action.payload.title?.trim() || null,
                  source_date: dateStr,
                  content: action.payload.notes,
                }
              : src
          ),
        },
      };
    }

    case "REMOVE_LOCAL_SOURCE": {
      const remaining = state.draft.sources.filter((src) => src.source_id !== action.sourceId);
      return {
        ...state,
        editingSourceId: state.editingSourceId === action.sourceId ? null : state.editingSourceId,
        draft: {
          ...state.draft,
          workflowStatus: remaining.length > 0 ? "input_added" : "new_project",
          updated_at: action.timestamp,
          sources: remaining,
        },
      };
    }

    case "MOVE_SOURCE": {
      const index = state.draft.sources.findIndex((src) => src.source_id === action.sourceId);
      if (index === -1) return state;
      const targetIndex = action.direction === "up" ? index - 1 : index + 1;
      if (targetIndex < 0 || targetIndex >= state.draft.sources.length) return state;

      const updated = [...state.draft.sources];
      const [moved] = updated.splice(index, 1);
      updated.splice(targetIndex, 0, moved);

      return {
        ...state,
        draft: {
          ...state.draft,
          updated_at: action.timestamp,
          sources: updated,
        },
      };
    }

    case "SET_EDITING_SOURCE":
      return { ...state, editingSourceId: action.sourceId };

    case "SYNC_FROM_BACKEND":
      return {
        ...state,
        editingSourceId: null,
        draft: fromBackendProject(action.project),
      };

    case "APPEND_BACKEND_SOURCE":
      return {
        ...state,
        draft: {
          ...state.draft,
          workflowStatus:
            state.draft.workflowStatus === "new_project"
              ? "input_added"
              : state.draft.workflowStatus,
          sources: [...state.draft.sources, action.source],
        },
      };

    case "REPLACE_BACKEND_SOURCE":
      return {
        ...state,
        editingSourceId: null,
        draft: {
          ...state.draft,
          sources: state.draft.sources.map((src) =>
            src.source_id === action.source.source_id ? action.source : src
          ),
        },
      };

    case "RESET_DRAFT":
      return createInitialState(action.timestamp);

    default:
      return state;
  }
}

function extractErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiClientError) {
    const errors = err.details?.errors;
    if (Array.isArray(errors) && errors.length > 0 && typeof errors[0] === "string") {
      return `${err.message} (${errors.join("; ")})`;
    }
    return err.message;
  }
  return fallback;
}

export function useProjectIntake(options?: { initialProjectId?: string | null }) {
  const initialProjectId = options?.initialProjectId ?? null;
  const [state, dispatch] = useReducer(intakeReducer, undefined, () => createInitialState());
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [apiError, setApiError] = useState<string | null>(null);
  const [intakeResult, setIntakeResult] = useState<IntakeValidationResponse | null>(null);

  const [sessionProjects, setSessionProjects] = useState<ProjectSummaryResponse[]>([]);
  const [sessionListLoading, setSessionListLoading] = useState(false);
  const [sessionListError, setSessionListError] = useState<string | null>(null);

  const inFlightRef = useRef(false);
  const loadedBackendProjectIdRef = useRef<string | null>(null);
  const syncedMetadataRef = useRef<{ title: string; description: string; category: string } | null>(
    null
  );

  const syncMetadataSnapshot = (project: Project) => {
    syncedMetadataRef.current = {
      title: project.title.trim(),
      description: (project.description ?? "").trim(),
      category: project.category,
    };
  };

  const refreshSessionProjects = useCallback(async () => {
    setSessionListLoading(true);
    setSessionListError(null);
    try {
      const response = await listProjects();
      setSessionProjects(response.items);
    } catch (err) {
      setSessionListError(extractErrorMessage(err, "Unable to load session projects."));
    } finally {
      setSessionListLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshSessionProjects();
  }, [refreshSessionProjects]);

  useEffect(() => {
    if (!initialProjectId) return;
    if (loadedBackendProjectIdRef.current === initialProjectId) return;
    let active = true;
    void (async () => {
      setIsSubmitting(true);
      setApiError(null);
      try {
        const loaded = await getProject(initialProjectId);
        if (active) {
          loadedBackendProjectIdRef.current = loaded.project_id;
          syncMetadataSnapshot(loaded);
          dispatch({ type: "SYNC_FROM_BACKEND", project: loaded });
        }
      } catch (err) {
        if (active) {
          setApiError(extractErrorMessage(err, "Unable to retrieve project from backend."));
        }
      } finally {
        if (active) {
          setIsSubmitting(false);
        }
      }
    })();
    return () => {
      active = false;
    };
  }, [initialProjectId]);

  const clearApiError = useCallback(() => setApiError(null), []);

  const updateMetadata = useCallback((payload: Partial<ProjectMetadataDraft>) => {
    setIntakeResult(null);
    dispatch({ type: "UPDATE_METADATA", payload, timestamp: new Date().toISOString() });
  }, []);

  const saveProjectToBackend = useCallback(async (): Promise<Project | null> => {
    if (inFlightRef.current) return null;
    inFlightRef.current = true;
    setIsSubmitting(true);
    setApiError(null);

    try {
      const saved = state.draft.isBackendSynced
        ? await updateProject(state.draft.project_id, {
            title: state.draft.metadata.title.trim(),
            description: state.draft.metadata.description.trim(),
            category: state.draft.metadata.category,
            expected_revision: state.draft.revision,
          })
        : await createProject(toProjectCreateRequest(state.draft));

      loadedBackendProjectIdRef.current = saved.project_id;
      syncMetadataSnapshot(saved);
      dispatch({ type: "SYNC_FROM_BACKEND", project: saved });
      void refreshSessionProjects();
      return saved;
    } catch (err) {
      setApiError(extractErrorMessage(err, "Unable to save project to backend."));
      return null;
    } finally {
      inFlightRef.current = false;
      setIsSubmitting(false);
    }
  }, [state.draft, refreshSessionProjects]);

  const loadProjectFromBackend = useCallback(async (projectId: string): Promise<Project | null> => {
    if (inFlightRef.current) return null;
    inFlightRef.current = true;
    setIsSubmitting(true);
    setApiError(null);
    setIntakeResult(null);

    try {
      const project = await getProject(projectId);
      loadedBackendProjectIdRef.current = project.project_id;
      syncMetadataSnapshot(project);
      dispatch({ type: "SYNC_FROM_BACKEND", project });
      return project;
    } catch (err) {
      setApiError(extractErrorMessage(err, "Unable to retrieve project from backend."));
      return null;
    } finally {
      inFlightRef.current = false;
      setIsSubmitting(false);
    }
  }, []);

  const deleteBackendProject = useCallback(
    async (projectId: string): Promise<boolean> => {
      if (inFlightRef.current) return false;
      inFlightRef.current = true;
      setIsSubmitting(true);
      setApiError(null);

      try {
        await deleteProject(projectId);
        if (state.draft.isBackendSynced && state.draft.project_id === projectId) {
          loadedBackendProjectIdRef.current = null;
          dispatch({ type: "RESET_DRAFT", timestamp: new Date().toISOString() });
          setIntakeResult(null);
        }
        await refreshSessionProjects();
        return true;
      } catch (err) {
        setApiError(extractErrorMessage(err, "Unable to delete project."));
        return false;
      } finally {
        inFlightRef.current = false;
        setIsSubmitting(false);
      }
    },
    [state.draft.isBackendSynced, state.draft.project_id, refreshSessionProjects]
  );

  const addWrittenSource = useCallback(
    async (payload: WrittenSourceInput): Promise<boolean> => {
      setApiError(null);
      setIntakeResult(null);
      if (!state.draft.isBackendSynced) {
        dispatch({ type: "ADD_LOCAL_WRITTEN", payload, timestamp: new Date().toISOString() });
        return true;
      }

      if (inFlightRef.current) return false;
      inFlightRef.current = true;
      setIsSubmitting(true);
      try {
        const created = await addProjectSource(state.draft.project_id, {
          source_type: mapWrittenChannelToSourceType(payload.channel),
          title: payload.title?.trim() || null,
          content: payload.content,
          entered_by: "freelancer",
          client_confirmation: "unverified",
          evidence_origin: "client_direct",
        });
        dispatch({ type: "APPEND_BACKEND_SOURCE", source: fromBackendSourceRecord(created) });
        void refreshSessionProjects();
        return true;
      } catch (err) {
        setApiError(extractErrorMessage(err, "Unable to add written source."));
        return false;
      } finally {
        inFlightRef.current = false;
        setIsSubmitting(false);
      }
    },
    [state.draft.isBackendSynced, state.draft.project_id, refreshSessionProjects]
  );

  const updateWrittenSource = useCallback(
    async (sourceId: string, payload: WrittenSourceInput): Promise<boolean> => {
      setApiError(null);
      setIntakeResult(null);
      if (!state.draft.isBackendSynced) {
        dispatch({
          type: "UPDATE_LOCAL_WRITTEN",
          sourceId,
          payload,
          timestamp: new Date().toISOString(),
        });
        return true;
      }

      if (inFlightRef.current) return false;
      inFlightRef.current = true;
      setIsSubmitting(true);
      try {
        const existing = state.draft.sources.find((s) => s.source_id === sourceId);
        const updated = await updateProjectSource(state.draft.project_id, sourceId, {
          source_type: mapWrittenChannelToSourceType(payload.channel),
          title: payload.title?.trim() || null,
          content: payload.content,
          expected_revision: existing?.revision,
        });
        dispatch({ type: "REPLACE_BACKEND_SOURCE", source: fromBackendSourceRecord(updated) });
        void refreshSessionProjects();
        return true;
      } catch (err) {
        setApiError(extractErrorMessage(err, "Unable to update written source."));
        return false;
      } finally {
        inFlightRef.current = false;
        setIsSubmitting(false);
      }
    },
    [
      state.draft.isBackendSynced,
      state.draft.project_id,
      state.draft.sources,
      refreshSessionProjects,
    ]
  );

  const addMeetingNotes = useCallback(
    async (payload: MeetingNotesInput): Promise<boolean> => {
      setApiError(null);
      setIntakeResult(null);
      if (!state.draft.isBackendSynced) {
        dispatch({ type: "ADD_LOCAL_MEETING", payload, timestamp: new Date().toISOString() });
        return true;
      }

      if (inFlightRef.current) return false;
      inFlightRef.current = true;
      setIsSubmitting(true);
      try {
        const dateStr = payload.meetingDate?.trim() || null;
        const created = await addProjectSource(state.draft.project_id, {
          source_type: payload.meetingType,
          title: payload.title?.trim() || null,
          content: payload.notes,
          entered_by: "freelancer",
          client_confirmation: "unverified",
          evidence_origin: "freelancer_meeting_notes",
          source_date: dateStr ? `${dateStr}T00:00:00Z` : null,
        });
        dispatch({ type: "APPEND_BACKEND_SOURCE", source: fromBackendSourceRecord(created) });
        void refreshSessionProjects();
        return true;
      } catch (err) {
        setApiError(extractErrorMessage(err, "Unable to add meeting notes."));
        return false;
      } finally {
        inFlightRef.current = false;
        setIsSubmitting(false);
      }
    },
    [state.draft.isBackendSynced, state.draft.project_id, refreshSessionProjects]
  );

  const updateMeetingNotes = useCallback(
    async (sourceId: string, payload: MeetingNotesInput): Promise<boolean> => {
      setApiError(null);
      setIntakeResult(null);
      if (!state.draft.isBackendSynced) {
        dispatch({
          type: "UPDATE_LOCAL_MEETING",
          sourceId,
          payload,
          timestamp: new Date().toISOString(),
        });
        return true;
      }

      if (inFlightRef.current) return false;
      inFlightRef.current = true;
      setIsSubmitting(true);
      try {
        const existing = state.draft.sources.find((s) => s.source_id === sourceId);
        const dateStr = payload.meetingDate?.trim() || null;
        const updated = await updateProjectSource(state.draft.project_id, sourceId, {
          source_type: payload.meetingType,
          title: payload.title?.trim() || null,
          content: payload.notes,
          source_date: dateStr ? `${dateStr}T00:00:00Z` : null,
          clear_source_date: dateStr === null,
          expected_revision: existing?.revision,
        });
        dispatch({ type: "REPLACE_BACKEND_SOURCE", source: fromBackendSourceRecord(updated) });
        void refreshSessionProjects();
        return true;
      } catch (err) {
        setApiError(extractErrorMessage(err, "Unable to update meeting notes."));
        return false;
      } finally {
        inFlightRef.current = false;
        setIsSubmitting(false);
      }
    },
    [
      state.draft.isBackendSynced,
      state.draft.project_id,
      state.draft.sources,
      refreshSessionProjects,
    ]
  );

  const removeSource = useCallback(
    async (sourceId: string): Promise<boolean> => {
      setApiError(null);
      setIntakeResult(null);
      if (!state.draft.isBackendSynced) {
        dispatch({ type: "REMOVE_LOCAL_SOURCE", sourceId, timestamp: new Date().toISOString() });
        return true;
      }

      if (inFlightRef.current) return false;
      inFlightRef.current = true;
      setIsSubmitting(true);
      try {
        await deleteProjectSource(state.draft.project_id, sourceId);
        const refreshed = await getProject(state.draft.project_id);
        dispatch({ type: "SYNC_FROM_BACKEND", project: refreshed });
        void refreshSessionProjects();
        return true;
      } catch (err) {
        setApiError(extractErrorMessage(err, "Unable to remove source."));
        return false;
      } finally {
        inFlightRef.current = false;
        setIsSubmitting(false);
      }
    },
    [state.draft.isBackendSynced, state.draft.project_id, refreshSessionProjects]
  );

  const runCompleteIntake = useCallback(async (): Promise<IntakeValidationResponse | null> => {
    if (inFlightRef.current) return null;
    inFlightRef.current = true;
    setIsSubmitting(true);
    setApiError(null);

    try {
      let targetProjectId = state.draft.project_id;
      if (!state.draft.isBackendSynced) {
        const created = await createProject(toProjectCreateRequest(state.draft));
        loadedBackendProjectIdRef.current = created.project_id;
        syncMetadataSnapshot(created);
        dispatch({ type: "SYNC_FROM_BACKEND", project: created });
        targetProjectId = created.project_id;
      } else {
        const currentMeta = {
          title: state.draft.metadata.title.trim(),
          description: state.draft.metadata.description.trim(),
          category: state.draft.metadata.category,
        };
        const synced = syncedMetadataRef.current;
        if (
          synced &&
          (synced.title !== currentMeta.title ||
            synced.description !== currentMeta.description ||
            synced.category !== currentMeta.category)
        ) {
          const updated = await updateProject(targetProjectId, {
            ...currentMeta,
            expected_revision: state.draft.revision,
          });
          syncMetadataSnapshot(updated);
          dispatch({ type: "SYNC_FROM_BACKEND", project: updated });
        }
      }
      const response = await completeProjectIntake(targetProjectId);
      loadedBackendProjectIdRef.current = response.project.project_id;
      syncMetadataSnapshot(response.project);
      dispatch({ type: "SYNC_FROM_BACKEND", project: response.project });
      setIntakeResult(response);
      void refreshSessionProjects();
      return response;
    } catch (err) {
      setApiError(extractErrorMessage(err, "Unable to complete project intake."));
      return null;
    } finally {
      inFlightRef.current = false;
      setIsSubmitting(false);
    }
  }, [state.draft, refreshSessionProjects]);

  const moveSource = useCallback((sourceId: string, direction: "up" | "down") => {
    dispatch({ type: "MOVE_SOURCE", sourceId, direction, timestamp: new Date().toISOString() });
  }, []);

  const startEditingSource = useCallback((sourceId: string | null) => {
    dispatch({ type: "SET_EDITING_SOURCE", sourceId });
  }, []);

  const resetDraft = useCallback(() => {
    loadedBackendProjectIdRef.current = null;
    syncedMetadataRef.current = null;
    setApiError(null);
    setIntakeResult(null);
    dispatch({ type: "RESET_DRAFT", timestamp: new Date().toISOString() });
  }, []);

  const editingSource =
    state.draft.sources.find((src) => src.source_id === state.editingSourceId) ?? null;

  return {
    draft: state.draft,
    editingSource,
    isSubmitting,
    apiError,
    clearApiError,
    intakeResult,
    sessionProjects,
    sessionListLoading,
    sessionListError,
    refreshSessionProjects,
    updateMetadata,
    saveProjectToBackend,
    loadProjectFromBackend,
    deleteBackendProject,
    addWrittenSource,
    updateWrittenSource,
    addMeetingNotes,
    updateMeetingNotes,
    removeSource,
    moveSource,
    startEditingSource,
    runCompleteIntake,
    resetDraft,
  };
}
