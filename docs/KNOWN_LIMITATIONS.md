# ClarifyFlow — Known Limitations & Scope Boundaries

This document distinguishes what is **fully implemented & verified**, **tested with deterministic fixtures**, **blocked by missing external credentials**, and **explicitly out of MVP scope**.

---

## 1. Functional & Verified (Automated Suites & Local Verification)
- Full React + TypeScript frontend (`OverviewPage`, `ProjectsPage`, `NewProjectPage`, `RequirementsPage`, `AmbiguityPage`, `ClarificationsPage`, `BriefPage`).
- Full FastAPI backend, strict Pydantic contracts, security headers, rate limiting, and fail-secure configuration validation.
- Four isolated engines (Engine 1–4) + `WorkflowService` orchestrator + evidence verification + deliverables eligibility filter + Decision Ownership + reconciliation + versioned brief editing.
- Cross-user authorization & ownership isolation (`User A` vs `User B`) verified across automated FastAPI suites.
- Supabase PostgREST caller-JWT adapters (`SupabaseProjectRepository`, `SupabaseExtractionRunStore`, `SupabaseAmbiguityRunStore`, `SupabaseClarificationStore`, `SupabaseReconciliationStore`, `SupabaseBriefStore`, `SupabaseWorkflowLedger`) verified against HTTP `MockTransport` simulations + SQL migrations `0001`–`0006`.

---

## 2. Verified With Deterministic Fixtures Only (Not Live-Verified Here)
- **Live Gemini & Groq Inference**: No live `GEMINI_API_KEY` or `GROQ_API_KEY` exists in local environment files during build/test; live model behavior on real network endpoints could not be executed in this workspace.
- **Live Supabase Cloud Database & Hosted Auth**: No live `SUPABASE_URL` or `SUPABASE_PUBLISHABLE_KEY` project credentials are configured locally; SQL migrations `0001`–`0006` and PostgREST RLS behavior were verified structurally and via `httpx.MockTransport` HTTP contract tests rather than against a live cloud PostgreSQL instance.
- **Public Cloud Hosting (Vercel & Render)**: Platform deployment configs (`frontend/vercel.json`, `render.yaml`, `backend/Dockerfile`, `.github/workflows/ci.yml`) are implemented and preflight-verified, but no Vercel, Render, or Supabase CLI/account credentials were available to execute live cloud deployment.

---

## 3. MVP Product & Architectural Boundaries (Not Implemented)
- **No Automated Audio/Call Transcription**: Phone calls and meetings (`phone_call_notes`, `virtual_meeting_notes`, `in_person_meeting_notes`) are manually entered freelancer notes only.
- **No External Client Sign-Off Portal**: Clients do not log in independently to click formal legal sign-off (`approval_state` protects against AI/freelancer fabrication of client approval; `confirmed_deliverables` remains empty until genuine client verification provenance exists).
- **No File/Document Upload Parsing**: While `SourceRecord` includes optional `filename`, `page_number`, and `section` metadata fields, binary PDF/DOCX upload parsing and Supabase Storage buckets are deferred beyond MVP.
- **No Binary PDF/DOCX File Download**: Project briefs can be previewed in-app and copied as structured Markdown or plain text; binary `.pdf`/`.docx` export is not implemented.
- **Single-Instance Rate Limiting**: `SlidingWindowRateLimiter` protects a single backend process cleanly (`render.yaml` configures single web service concurrency). Horizontal multi-replica scaling should add edge/API-gateway rate limiting.
- **Hosted Cold Starts & Dev Dependencies**: Render free-tier web instances sleep when inactive (cold wake ~30–60s). `npm audit --omit=dev` shows **0** runtime production vulnerabilities; dev-only `vitest` (`^3.0.4`, running `v3.2.7`) reports 3 dev advisories (`@vitest/mocker`, `tinypool`, `vitest`, excluded from `frontend/dist/`).
