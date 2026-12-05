# ClarifyFlow — Four AI Engines & Provider Infrastructure

ClarifyFlow uses a provider-agnostic **AI Infrastructure Layer** (`backend/app/providers/`) powering four strictly isolated domain engines (`backend/app/engines/`). It does **not** use custom-trained or fine-tuned local models.

---

## 1. Shared AI Provider Infrastructure (`backend/app/providers/`)

- **Central Orchestrator (`manager.py` — `AIProviderManager`)**:
  - Enforces `max_input_chars` (default `40,000`), `max_input_messages` (`20`), and global bounded concurrency (`asyncio.Semaphore(max_concurrent_requests=3)`).
  - Applies exponential retries (`max_retries=2`) on transient failures (`ProviderTimeout`, `ProviderUnavailable`, `RateLimitExceeded`, `EmptyProviderResponse`), plus single validation retry (`max_validation_retries=1`) on malformed structured JSON.
  - Supports controlled fallback from primary (`GeminiProvider`, default `gemini-2.5-flash`) to compatible fallback (`GroqProvider`, default `meta-llama/llama-4-scout-17b-16e-instruct`) when enabled (`ai_enable_fallback=true`), never silently substituting `MockProvider` in live failures and never retrying/falling back on `AuthenticationFailure` or `UsageLimitExceeded`.
  - Records sanitized `AITelemetryRecord` telemetry (engine, provider, token counts, latency) without logging prompts, source contents, or API keys.
- **Structured Output (`structured_output.py`)**: Enforces strict Pydantic schemas (`extra="forbid"`, no unsupported OpenAPI union/default ambiguities across Gemini `responseSchema` and Groq strict `json_schema`).
- **Prompt-Injection Defense (`prompts/base.py`)**: Wraps untrusted source/response text in `<untrusted_client_source source_id="...">` blocks and neutralizes case-insensitive tag breakouts (`sanitize_source_text`) and ASCII control characters.

---

## 2. The Four Engines

### Engine 1 — Requirement Extraction (`engines/extraction.py`)
- **Input**: Ordered project `SourceRecord` items (`written_message`, `email`, `phone_call_notes`, `virtual_meeting_notes`, `in_person_meeting_notes`).
- **Prompt & Schema**: `EXTRACTION_PROMPT_V2` -> `LLMExtractionResponse`.
- **Safeguards**: `evidence_verification.py` checks exact Unicode substring presence against real source IDs; rejects ungrounded AI claims, preserves `scope_type` (`positive_requirement`, `explicit_exclusion`, `tentative_idea`), flags possible duplicates/conflicts cleanly (`extraction_dedup.py`), and never assigns `approval_state='approved'`.

### Engine 2 — Ambiguity Detection (`engines/ambiguity.py`)
- **Input**: Validated Engine 2 handoff from non-stale Engine 1 run (`Engine2HandoffPayload`) + category context (`core/categories.py`, `ambiguity_checklists.py`).
- **Prompt & Schema**: `AMBIGUITY_PROMPT_V2` -> `LLMAmbiguityAnalysisResponse`.
- **Safeguards (`ambiguity_verify.py`, `ambiguity_rules.py`, `ambiguity_conflicts.py`)**:
  - Classifies each valid candidate as `confirmed` (clear & evidence-backed, still not client-approved) or `unclear` (vague adjectives, unquantified `"ASAP"`, ambiguous pronouns).
  - Identifies category-relevant `missing_decisions` without emitting unrelated features or suppressing explicit exclusions (e.g., excluding loyalty suppresses loyalty follow-up questions).
  - Separates contradictions (`5 pages vs 6 pages`) into `ConflictIssue` records with >= 2 requirement references without silently discarding either statement.

### Engine 3 — Clarification Intelligence & Reconciliation (`engines/clarification.py`, `reconciliation.py`)
- **Question Generation**: `CLARIFICATION_PROMPT_V2` -> prioritized, deduplicated, single-topic client questions grouped by topic and bounded (`max_questions`).
- **Decision Ownership (`clarification_ownership.py`)**: Tracks `client_specifies`, `developer_proposes`, `decide_later`, and `not_required` separately from approval (`developer_proposes` sets `awaiting_approval`, never `approved`).
- **Response Reconciliation (`reconciliation.py`, `reconciliation_rules.py`, `reconciliation_verify.py`)**: Interprets recorded responses (`complete`, `partial`, `ambiguous`, `conflicting`, `deferred`, `unrelated`), detects cross-question answers, and emits draft `ReconciliationProposal` updates requiring explicit human review (`accept_for_draft`, `reject`, `defer_review`).

### Engine 4 — Project Brief Generation (`engines/brief.py`)
- **Deterministic Construction (`brief_rules.py`, `brief_document.py`, `brief_templates.py`)**: Builds an export-ready 19-section `ProjectBrief` purely from verified Engine 1–3 records—even when open decisions remain (`"To be confirmed."` preserved).
- **Deliverables Filter (`deliverables_filter.py`)**: Only items with verified client-approved policy provenance appear in `confirmed_deliverables`; verified client-stated or unverified items stay in `preliminary_deliverables` (and exclusions/tentative items remain strictly separated).
- **Optional Narrative Wording (`brief_wording.py`)**: When `use_ai_wording=true`, sends sanitized JSON brief context to `BRIEF_WORDING_PROMPT_V1` (`AIProviderManager`) and verifies via `verify_ai_wording_fidelity` that NO ungrounded technologies (`Stripe`, `React`, etc.), calendar dates, currency amounts, or false `"client-approved"` claims were introduced—falling back cleanly to the deterministic draft on any violation.
- **Versioning & Quality (`brief_versioning.py`, `brief_quality.py`)**: Supports optimistic revision edits on allow-listed fields (`overview`, `project_objectives`, `target_users`, `timeline`, `section_notes`) and version comparison (`v1` vs `v2`).
