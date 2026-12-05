# ClarifyFlow Domain & System Architecture

## 1. Data Flow Across the Four AI Engines

```mermaid
flowchart LR
  SRC["SourceRecord\n(written, email, call/meeting notes)"] --> E1["Engine 1\nRequirement Extraction"]
  E1 -->|"RequirementRecord + EvidenceRecord"| EV["Deterministic Evidence\nVerification"]
  EV --> E2["Engine 2\nAmbiguity Detection"]
  CAT["CategoryContext\n(config-driven)"] --> E2
  E2 -->|"Classifications + Conflicts + Decisions"| E3["Engine 3\nClarification Intelligence"]
  E3 -->|"ClarificationQuestion"| E4["Engine 4\nProject Brief Generation"]
  EV --> DF["Confirmed-Only\nDeliverables Filter"]
  DF --> E4
  E4 --> BRIEF["ProjectBrief\n(Draft / Editable)"]
```

## 2. Core Domain Models (`backend/app/schemas/`)

- **`Project`** (`project.py`): Top-level client engagement container tracking `workflow_status`, `sources`, `requirements`, `evidence`, `questions`, `decisions`, and an optional draft `brief`.
- **`SourceRecord`** (`source.py`): Preserves verbatim client messages, emails, call/meeting notes, client answers, and future document metadata (`filename`, `page_number`, `section`). New sources never overwrite earlier ones.
- **`EvidenceRecord`** (`evidence.py`): Links a requirement to an exact quote (and optional character offsets/document span) in a specific `SourceRecord`.
- **`RequirementRecord`** (`requirement.py`): Structured requirement holding `classification` (`confirmed`, `unclear`, `missing`), `scope_type` (`positive_requirement`, `explicit_exclusion`, `tentative_idea`, `developer_proposal`), `decision_owner`, `approval_state`, `review_status`, `evidence_ids`, and separate `has_conflict` / `conflict_note` fields.
- **`ClarificationQuestion`** (`clarification.py`): Prioritized (`blocking`, `important`, `preference`) question linked to a real `related_requirement_id`, with `answer_type` and `decision_ownership_options`.
- **`ClarificationResponse`, `DeveloperProposal`, `DecisionRecord`** (`decision.py`): Separate records for client answers, developer recommendations, and decision ownership.
- **`ProjectBrief`** (`brief.py`): Editable brief containing `confirmed_requirements`, `confirmed_deliverables`, `constraints`, `responsibilities`, `timeline`, `pending_decisions`, `clarification_questions`, `source_references`, `review_status`, and `approval_state`.

## 3. Key Invariants & Boundaries

1. **Sources vs. Requirements**: `SourceRecord` captures raw, immutable input and its channel (`written_message` vs. `phone_call_notes`). Freelancer-entered call/meeting notes default to `unverified` and cannot pose as `client_direct` written confirmation.
2. **Classification vs. Approval**: `RequirementClassification` (`confirmed` / `unclear` / `missing`) reflects what is known from sources; `ApprovalState` (`not_approved` / `awaiting_approval` / `approved` / `rejected`) reflects explicit client sign-off. Confirmed does not mean approved, and generating a `ProjectBrief` never implies client approval.
3. **Decision Ownership**: `DecisionOwner` (`client_decides`, `developer_proposes`, `decision_deferred`, `unassigned`) separates who makes a choice from whether it is approved. `decision_deferred` cannot be `approved`, and `developer_proposes` / `DeveloperProposal` cannot become `approved` without explicit client confirmation.
4. **Deterministic Evidence Verification** (`app/services/evidence_verification.py`): Verifies source existence, non-empty quotes, exact Unicode substring matching, and character offsets. Missing requirements cannot carry fabricated evidence. Exact-text matching confirms provenance only, not semantic correctness.
5. **Confirmed Deliverables Filtering** (`app/services/deliverables_filter.py`): `confirmed_deliverables` accepts only `confirmed` + `positive_requirement` items backed by verified client communication. Missing, unclear, excluded, tentative, unapproved proposals, and unsupported AI assumptions are excluded; items backed only by unverified meeting notes are separated into `pending_verification_deliverables`.
6. **Configuration-Driven Categories** (`app/core/categories.py`): `CategoryContext` is injected into Engine 2 so new service categories can be added without modifying engine code.
7. **Frontend / Backend Contract Sync**: Backend Pydantic schemas are the authoritative source of truth. `frontend/src/types/contracts.ts` mirrors them for Prompt 2–5 and will migrate to OpenAPI-generated TypeScript types once full domain endpoints stabilize. Business rules are enforced on the backend, never only in frontend UI filters.
8. **Project & Source Persistence Boundary** (`app/db/`): `ProjectRepository` defines the async CRUD contract for `Project` and its owned `SourceRecord` items (foreign-keyed via `project_id`, server-generated IDs, UTC timestamps, and source `revision`). Prompt 5 uses `InMemoryProjectRepository` for local development only (records reset on server restart) and is replaceable by a Supabase PostgreSQL repository without changing API routes or frontend components.
