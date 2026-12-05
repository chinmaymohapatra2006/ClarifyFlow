# Frontend Feature Modules

Each feature owns its components, hooks, and local state without importing internal implementation details from other features. Shared primitives live in `src/shared/`, API transport in `src/api/`, and contracts in `src/types/`.

Planned feature areas for subsequent prompts:

1. `request-input/` — Client Request Input (written messages, emails)
2. `meeting-notes/` — Manual Call and Meeting Notes
3. `requirements-review/` — Requirements Review & Classification
4. `evidence-viewer/` — Evidence Viewer
5. `clarification-questions/` — Clarification Questions
6. `decision-ownership/` — Decision Ownership
7. `brief-editor/` — Project Brief Editor
8. `project-history/` — Optional Project History
