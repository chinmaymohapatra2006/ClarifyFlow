import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../features/auth/AuthContext";
import { ActiveProjectProvider } from "../features/project-intake/ActiveProjectContext";
import { ToastProvider } from "../shared/components/ToastContext";
import { ThemeProvider } from "../theme/ThemeContext";
import type {
  AmbiguityAnalysisResult,
  ClarificationRunResult,
  ExtractionRunResult,
  Project,
  ProjectBrief,
  ReconciliationProposalsListResponse,
  SourceRecord,
  WorkflowStatusResponse,
} from "../types/contracts";

function makeStatefulBackendMock() {
  let savedProject: Project | null = null;
  let sources: SourceRecord[] = [];
  let extraction: ExtractionRunResult | null = null;
  let analysis: AmbiguityAnalysisResult | null = null;
  let clarifications: ClarificationRunResult | null = null;
  let reconcileState: ReconciliationProposalsListResponse | null = null;
  let brief: ProjectBrief | null = null;
  let nextBriefRev = 1;
  let failNextBriefSave = false;

  const buildWorkflow = (): WorkflowStatusResponse => ({
    project_id: savedProject?.project_id ?? "proj_ecom",
    project_title: savedProject?.title ?? "Clothing E-commerce Website",
    workflow_version: 1,
    project_workflow_status: savedProject?.workflow_status ?? "new_project",
    current_stage: brief
      ? "brief_review"
      : clarifications
        ? "clarification_responses"
        : analysis
          ? "clarification_generation"
          : extraction
            ? "analysis"
            : "extraction",
    source_count: sources.length,
    source_fingerprint: "fp_ecom",
    has_active_operation: false,
    active_stage: null,
    zero_issues_outcome: false,
    brief_approval_state: "not_approved",
    stages: [
      {
        stage: "intake",
        label: "Project Intake",
        status: sources.length > 0 ? "completed" : "ready",
        ready: true,
        is_running: false,
        is_stale: false,
        blocked_reasons: [],
        prerequisite_stages: [],
        prerequisite_run_ids: {},
        item_count: sources.length,
        notes: [],
        next_actions: [],
      },
      {
        stage: "extraction",
        label: "Requirement Extraction",
        status: extraction ? "completed" : sources.length > 0 ? "ready" : "blocked",
        ready: sources.length > 0,
        is_running: false,
        is_stale: false,
        blocked_reasons: sources.length > 0 ? [] : ["Add a source first."],
        prerequisite_stages: ["intake"],
        prerequisite_run_ids: {},
        item_count: extraction?.candidates.length ?? 0,
        notes: [],
        next_actions: [],
      },
      {
        stage: "analysis",
        label: "Ambiguity Analysis",
        status: analysis ? "completed" : extraction ? "ready" : "blocked",
        ready: Boolean(extraction),
        is_running: false,
        is_stale: false,
        blocked_reasons: extraction ? [] : ["Run extraction first."],
        prerequisite_stages: ["extraction"],
        prerequisite_run_ids: {},
        item_count: analysis?.summary.total_requirements ?? 0,
        notes: [],
        next_actions: [],
      },
      {
        stage: "clarification_generation",
        label: "Clarification Questions",
        status: clarifications ? "completed" : analysis ? "ready" : "blocked",
        ready: Boolean(analysis),
        is_running: false,
        is_stale: false,
        blocked_reasons: analysis ? [] : ["Run analysis first."],
        prerequisite_stages: ["analysis"],
        prerequisite_run_ids: {},
        item_count: clarifications?.questions.length ?? 0,
        notes: [],
        next_actions: [],
      },
      {
        stage: "clarification_responses",
        label: "Responses & Review",
        status:
          clarifications && clarifications.responses.length > 0
            ? "completed"
            : clarifications
              ? "ready"
              : "blocked",
        ready: Boolean(clarifications),
        is_running: false,
        is_stale: false,
        blocked_reasons: [],
        prerequisite_stages: ["clarification_generation"],
        prerequisite_run_ids: {},
        item_count: clarifications?.responses.length ?? 0,
        notes: [],
        next_actions: [],
      },
      {
        stage: "brief_generation",
        label: "Project Brief Draft",
        status: brief ? "completed" : analysis ? "ready" : "blocked",
        ready: Boolean(analysis),
        is_running: false,
        is_stale: false,
        blocked_reasons: [],
        prerequisite_stages: ["analysis"],
        prerequisite_run_ids: {},
        item_count: brief ? 1 : 0,
        notes: [],
        next_actions: [],
      },
      {
        stage: "brief_review",
        label: "Brief Review & Edits",
        status: brief ? "ready" : "not_started",
        ready: Boolean(brief),
        is_running: false,
        is_stale: false,
        blocked_reasons: [],
        prerequisite_stages: ["brief_generation"],
        prerequisite_run_ids: {},
        item_count: brief?.revision ?? 0,
        notes: [],
        next_actions: [],
      },
    ],
    recent_runs: [],
    next_actions: [],
    dependency_graph: {},
    invalidation_rules: {},
    evaluated_at: "2026-12-06T00:00:00Z",
  });

  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(String(init.body)) : null;

    if (url.endsWith("/api/config/storage-mode")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ storage_backend: "memory", auth_required: false }),
      };
    }
    if (url.endsWith("/api/health")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ status: "ok", service: "clarifyflow-backend", version: "0.1.0" }),
      };
    }
    if (url.endsWith("/api/projects") && method === "GET") {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          items: savedProject
            ? [
                {
                  project_id: savedProject.project_id,
                  title: savedProject.title,
                  description: savedProject.description,
                  category: savedProject.category,
                  workflow_status: savedProject.workflow_status,
                  source_count: sources.length,
                  created_at: savedProject.created_at,
                  updated_at: savedProject.updated_at,
                },
              ]
            : [],
          total: savedProject ? 1 : 0,
          storage_mode: "in_memory_development",
        }),
      };
    }
    if (url.endsWith("/api/projects") && method === "POST") {
      sources = (body.sources ?? []).map((s: Record<string, unknown>, idx: number) => ({
        source_id: `SRC-${idx + 1}`,
        project_id: "proj_ecom",
        source_type: s.source_type,
        title: s.title ?? null,
        content: s.content,
        entered_by: "freelancer",
        client_confirmation: "unverified",
        evidence_origin: s.evidence_origin,
        source_date: null,
        created_at: "2026-12-06T00:00:00Z",
        revision: 1,
        filename: null,
        page_number: null,
        section: null,
      }));
      savedProject = {
        project_id: "proj_ecom",
        title: body.title,
        description: body.description ?? "",
        category: body.category,
        workflow_status: sources.length > 0 ? "input_added" : "new_project",
        sources,
        requirements: [],
        evidence: [],
        questions: [],
        decisions: [],
        brief: null,
        created_at: "2026-12-06T00:00:00Z",
        updated_at: "2026-12-06T00:00:00Z",
        revision: 1,
      };
      return { ok: true, status: 201, json: async () => savedProject };
    }
    if (url.endsWith("/api/projects/proj_ecom/sources") && method === "POST") {
      const created: SourceRecord = {
        source_id: `SRC-${sources.length + 1}`,
        project_id: "proj_ecom",
        source_type: body.source_type,
        title: body.title ?? null,
        content: body.content,
        entered_by: "freelancer",
        client_confirmation: "unverified",
        evidence_origin: body.evidence_origin,
        source_date: null,
        created_at: "2026-12-06T00:00:00Z",
        revision: 1,
        filename: null,
        page_number: null,
        section: null,
      };
      sources = [...sources, created];
      if (savedProject) {
        savedProject = { ...savedProject, sources, workflow_status: "input_added" };
      }
      return { ok: true, status: 201, json: async () => created };
    }
    if (url.endsWith("/api/projects/proj_ecom") && method === "GET" && savedProject) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ ...savedProject, sources }),
      };
    }
    if (url.endsWith("/api/projects/proj_ecom/intake/complete") && method === "POST") {
      if (savedProject) {
        savedProject = { ...savedProject, workflow_status: "ready_for_analysis", sources };
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({
          project_id: "proj_ecom",
          is_valid: true,
          workflow_status: "ready_for_analysis",
          source_count: sources.length,
          errors: [],
          message: "Project intake validated.",
          project: savedProject,
        }),
      };
    }
    if (url.endsWith("/api/projects/proj_ecom/workflow")) {
      return { ok: true, status: 200, json: async () => buildWorkflow() };
    }
    if (url.endsWith("/api/projects/proj_ecom/extract") && method === "POST") {
      extraction = {
        run_id: "ext_ecom",
        project_id: "proj_ecom",
        extraction_status: "completed",
        source_fingerprint: "fp_ecom",
        is_stale: false,
        provider: "mock",
        model: "mock-v1",
        prompt_version: "extract-v2",
        fallback_used: false,
        retry_count: 0,
        candidates: [
          {
            candidate_id: "REQ-1",
            project_id: "proj_ecom",
            title: "Online payment functionality",
            description: "Customers can make online payments.",
            extraction_category: "functional",
            scope_type: "positive_requirement",
            stated_actor: "client",
            review_status: "pending_review",
            approval_state: "not_approved",
            has_valid_evidence: true,
            is_potential_conflict: false,
            conflict_note: null,
            validation_warnings: [],
            evidence: [
              {
                evidence: {
                  evidence_id: "EVD-1",
                  requirement_id: "REQ-1",
                  source_id: "SRC-1",
                  quoted_text: "make online payments",
                  start_offset: null,
                  end_offset: null,
                  page_number: null,
                  section: null,
                  verification_status: "verified_exact_match",
                },
                source_type: "written_message",
                evidence_origin: "client_direct",
                client_confirmation: "unverified",
                source_revision: 1,
                requires_human_review: false,
                verification_reasons: [],
              },
            ],
          },
          {
            candidate_id: "REQ-EX",
            project_id: "proj_ecom",
            title: "Loyalty program exclusion",
            description: "Loyalty program is explicitly excluded.",
            extraction_category: "exclusion",
            scope_type: "explicit_exclusion",
            stated_actor: "client",
            review_status: "pending_review",
            approval_state: "not_approved",
            has_valid_evidence: true,
            is_potential_conflict: false,
            conflict_note: null,
            validation_warnings: [],
            evidence: [],
          },
        ],
        rejected_candidates: [],
        warnings: [],
        storage_notice: "Memory",
        created_at: "2026-12-06T00:00:00Z",
      };
      return { ok: true, status: 200, json: async () => extraction };
    }
    if (url.endsWith("/api/projects/proj_ecom/extract/latest")) {
      return extraction
        ? { ok: true, status: 200, json: async () => extraction }
        : { ok: false, status: 404, json: async () => ({ error: { message: "Not found" } }) };
    }
    if (url.endsWith("/api/projects/proj_ecom/analyze-ambiguity") && method === "POST") {
      analysis = {
        analysis_id: "amb_ecom",
        project_id: "proj_ecom",
        project_category: "website_development",
        extraction_run_id: "ext_ecom",
        analysis_status: "completed",
        source_fingerprint: "fp_ecom",
        source_revisions: {},
        is_stale: false,
        provider: "mock",
        model: "mock-v1",
        prompt_version: "amb-v2",
        fallback_used: false,
        retry_count: 0,
        summary: {
          total_requirements: 2,
          confirmed_count: 1,
          unclear_count: 1,
          missing_count: 1,
          conflict_count: 1,
          blocking_count: 1,
          important_count: 1,
          preference_count: 0,
        },
        assessments: [
          {
            requirement_id: "REQ-1",
            project_id: "proj_ecom",
            title: "Online payment functionality",
            description: "Customers pay online.",
            extraction_category: "functional",
            scope_type: "positive_requirement",
            stated_actor: "client",
            classification: "confirmed",
            reason: "Clear in client message.",
            ambiguity_notes: [],
            vague_terms: [],
            priority: "important",
            review_required: true,
            review_status: "pending_review",
            approval_state: "not_approved",
            decision_owner: "unassigned",
            is_tentative: false,
            is_explicit_exclusion: false,
            has_conflict: false,
            related_conflict_ids: [],
            source_ids: ["SRC-1"],
            has_valid_evidence: true,
            requires_human_review: false,
            evidence: [],
          },
          {
            requirement_id: "REQ-DEADLINE",
            project_id: "proj_ecom",
            title: "ASAP completion timeline",
            description: "Website should be completed ASAP.",
            extraction_category: "timeline",
            scope_type: "positive_requirement",
            stated_actor: "client",
            classification: "unclear",
            reason: "ASAP has no target calendar date.",
            ambiguity_notes: ["Clarify launch date."],
            vague_terms: ["ASAP"],
            priority: "important",
            review_required: true,
            review_status: "pending_review",
            approval_state: "not_approved",
            decision_owner: "unassigned",
            is_tentative: false,
            is_explicit_exclusion: false,
            has_conflict: false,
            related_conflict_ids: [],
            source_ids: ["SRC-2"],
            has_valid_evidence: true,
            requires_human_review: true,
            evidence: [],
          },
        ],
        missing_decisions: [
          {
            issue_id: "ISS-PAY",
            project_id: "proj_ecom",
            title: "Payment provider selection",
            reason: "Gateway has not been chosen.",
            classification: "missing",
            category_topic: "payment_provider",
            checklist_source: "hybrid",
            related_requirement_ids: ["REQ-1"],
            evidence_ids: [],
            priority: "important",
            priority_reason: "Required for checkout integration.",
            workflow_status: "pending_clarification",
            review_status: "pending_review",
            approval_state: "not_approved",
            suggested_decision_owner: "developer_proposes",
            developer_can_recommend: true,
          },
        ],
        conflicts: [
          {
            conflict_id: "CNF-PAGES",
            project_id: "proj_ecom",
            title: "Page count conflict: 5 vs 6 pages",
            conflict_type: "scope_revision",
            description: "Call notes mention 5 pages while follow-up email expects 6 pages.",
            related_requirement_ids: ["REQ-1"],
            source_ids: ["SRC-2", "SRC-3"],
            evidence_ids: [],
            statements: ["Five main pages", "Six main pages instead of five"],
            priority: "blocking",
            priority_reason: "Impacts page structure.",
            is_possible_revision: true,
            requires_human_review: true,
            review_status: "pending_review",
          },
        ],
        warnings: [],
        rejected_issues: [],
        storage_notice: "Memory",
        created_at: "2026-12-06T00:00:00Z",
      };
      return { ok: true, status: 200, json: async () => analysis };
    }
    if (url.endsWith("/api/projects/proj_ecom/analyze-ambiguity/latest")) {
      return analysis
        ? { ok: true, status: 200, json: async () => analysis }
        : { ok: false, status: 404, json: async () => ({ error: { message: "Not found" } }) };
    }
    if (url.endsWith("/api/projects/proj_ecom/clarifications/generate") && method === "POST") {
      clarifications = {
        clarification_run_id: "clr_ecom",
        project_id: "proj_ecom",
        project_category: "website_development",
        analysis_run_id: "amb_ecom",
        extraction_run_id: "ext_ecom",
        generation_status: "completed",
        source_fingerprint: "fp_ecom",
        source_revisions: {},
        is_stale: false,
        provider: "mock",
        model: "mock-v1",
        prompt_version: "clr-v1",
        fallback_used: false,
        retry_count: 0,
        max_questions_limit: 10,
        total_unresolved_issues: 2,
        deferred_issue_ids: [],
        remaining_unresolved_issue_ids: [],
        questions: [
          {
            question_id: "QUE-PAY",
            project_id: "proj_ecom",
            related_requirement_id: "REQ-1",
            related_requirement_ids: ["REQ-1"],
            related_issue_ids: ["ISS-PAY"],
            question_text: "Which payment gateway should be integrated, or should we propose one?",
            reason: "Gateway undecided.",
            priority: "important",
            question_type: "missing_information",
            question_group: "integrations",
            answer_type: "multiple_choice",
            decision_ownership_options: [
              "client_specifies",
              "developer_proposes",
              "decide_later",
              "not_required",
            ],
            status: "pending",
            approval_state: "not_approved",
            client_confirmation: "unverified",
            decision_owner: "unassigned",
            response_count: 0,
          },
        ],
        decisions: [
          {
            decision_id: "DEC-PAY",
            project_id: "proj_ecom",
            related_question_id: "QUE-PAY",
            requirement_id: "REQ-1",
            decision_owner: "unassigned",
            decision_status: "unresolved",
            proposed_solution: null,
            approval_state: "not_approved",
            origin_of_decision: "ai_proposed",
            review_status: "pending_review",
          },
        ],
        responses: [],
        warnings: [],
        rejected_questions: [],
        storage_notice: "Memory",
        created_at: "2026-12-06T00:00:00Z",
        updated_at: "2026-12-06T00:00:00Z",
      };
      return { ok: true, status: 200, json: async () => clarifications };
    }
    if (url.endsWith("/api/projects/proj_ecom/clarifications") && method === "GET") {
      return clarifications
        ? { ok: true, status: 200, json: async () => clarifications }
        : { ok: false, status: 404, json: async () => ({ error: { message: "Not found" } }) };
    }
    if (
      url.endsWith("/api/projects/proj_ecom/clarifications/QUE-PAY/responses") &&
      method === "POST"
    ) {
      const resp = {
        response_id: "RES-1",
        question_id: "QUE-PAY",
        project_id: "proj_ecom",
        related_requirement_id: "REQ-1",
        answer_type: body.decision_option ?? "developer_proposes",
        decision_option: body.decision_option ?? "developer_proposes",
        decision_owner: "developer_proposes" as const,
        response_text: body.response_text ?? null,
        proposal_text: body.proposal_text ?? null,
        selected_option: body.decision_option ?? "developer_proposes",
        responded_by: "freelancer",
        response_source_type: body.response_source_type ?? "phone_call_notes",
        provided_by_client_directly: false,
        client_confirmation: "unverified" as const,
        approval_state: "not_approved" as const,
        responded_at: "2026-12-06T00:00:00Z",
        creates_conflict: false,
        conflict_summary: null,
      };
      if (clarifications) {
        clarifications = {
          ...clarifications,
          questions: clarifications.questions.map((q) => ({
            ...q,
            status: "answered",
            decision_owner: "developer_proposes",
            approval_state: "awaiting_approval",
            response_count: 1,
          })),
          responses: [resp],
        };
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({
          response: resp,
          question: clarifications?.questions[0],
          decision: clarifications?.decisions[0],
          message: "Recorded response.",
        }),
      };
    }
    if (
      url.endsWith("/api/projects/proj_ecom/clarifications/QUE-PAY/reconcile") &&
      method === "POST"
    ) {
      const nextReconcile: ReconciliationProposalsListResponse = {
        project_id: "proj_ecom",
        is_stale: false,
        source_fingerprint: "fp_ecom",
        interpretations: [
          {
            interpretation_id: "INT-1",
            project_id: "proj_ecom",
            question_id: "QUE-PAY",
            response_id: "RES-1",
            response_ids: ["RES-1"],
            analysis_run_id: "amb_ecom",
            completeness: "complete",
            addresses_question: true,
            interpreted_facts: [
              { field: "gateway", value: "Stripe recommended", confidence_note: "Proposal" },
            ],
            remaining_uncertainties: [],
            detected_conflicts: [],
            cross_question_matches: [],
            follow_up_questions: [],
            decision_ownership_effect: "developer_proposes",
            requires_human_review: true,
            source_fingerprint: "fp_ecom",
            created_at: "2026-12-06T00:00:00Z",
          },
        ],
        proposals: [
          {
            proposal_id: "PROP-1",
            reconciliation_run_id: "rec_1",
            project_id: "proj_ecom",
            response_id: "RES-1",
            question_id: "QUE-PAY",
            related_requirement_ids: ["REQ-1"],
            related_issue_ids: ["ISS-PAY"],
            change_type: "resolve_missing_decision",
            current_value: "Online payment gateway undecided",
            proposed_value: "Recommend Stripe for checkout (awaiting client approval)",
            reason: "Developer recommendation recorded.",
            evidence_ids: [],
            source_fingerprint: "fp_ecom",
            requirement_revision: 1,
            revision: 1,
            is_stale: false,
            review_status: "pending_review",
            applied_to_draft: false,
            approval_state: "not_approved",
            client_confirmation: "unverified",
            created_at: "2026-12-06T00:00:00Z",
            updated_at: "2026-12-06T00:00:00Z",
          },
        ],
        working_draft_requirements: [],
        revision_history: [],
        storage_notice: "Memory",
      };
      reconcileState = nextReconcile;
      return {
        ok: true,
        status: 200,
        json: async () => ({
          reconciliation_run_id: "rec_1",
          project_id: "proj_ecom",
          question_id: "QUE-PAY",
          response_ids: ["RES-1"],
          clarification_run_id: "clr_ecom",
          analysis_run_id: "amb_ecom",
          source_fingerprint: "fp_ecom",
          is_stale: false,
          provider: "mock",
          model: "mock-v1",
          prompt_version: "rec-v1",
          fallback_used: false,
          retry_count: 0,
          interpretation: nextReconcile.interpretations[0],
          proposals: nextReconcile.proposals,
          warnings: [],
          rejected_proposals: [],
          storage_notice: "Memory",
          created_at: "2026-12-06T00:00:00Z",
        }),
      };
    }
    if (url.endsWith("/api/projects/proj_ecom/reconciliation-proposals")) {
      return reconcileState
        ? { ok: true, status: 200, json: async () => reconcileState }
        : {
            ok: true,
            status: 200,
            json: async () => ({
              project_id: "proj_ecom",
              is_stale: false,
              source_fingerprint: "fp_ecom",
              proposals: [],
              working_draft_requirements: [],
              revision_history: [],
              interpretations: [],
              storage_notice: "Memory",
            }),
          };
    }
    if (url.endsWith("/api/projects/proj_ecom/briefs/generate") && method === "POST") {
      brief = {
        brief_id: "brf_ecom",
        project_id: "proj_ecom",
        version: 1,
        revision: 1,
        title: "Clothing E-commerce Website",
        overview: "Online clothing store draft brief.",
        project_objectives: ["Browse products", "Search clothing", "Online payments"],
        target_users: "Customers",
        confirmed_requirements: [],
        confirmed_deliverables: [],
        preliminary_deliverables: [
          {
            requirement_id: "REQ-1",
            title: "Online payment functionality",
            description: "Customers can pay online.",
            provenance_note: "Written request; unapproved.",
            requires_client_verification: true,
            evidence_ids: [],
            approval_state: "not_approved",
          },
        ],
        functional_requirements: [],
        non_functional_requirements: [],
        pending_scope: [],
        constraints: [],
        technical_constraints: [],
        responsibilities: ["Client: Provide product photographs."],
        client_responsibilities: [
          {
            item_id: "R1",
            owner: "client",
            statement: "Provide product photographs.",
            related_requirement_id: null,
            evidence_ids: [],
            source_ids: ["SRC-1"],
            provenance_note: "Written request",
            requires_confirmation: false,
          },
        ],
        developer_responsibilities: [],
        unassigned_responsibilities: [],
        timeline: "To be confirmed.",
        explicit_exclusions: [
          {
            requirement_id: "REQ-EX",
            title: "Loyalty program",
            description: "We do not need a loyalty program.",
            evidence_ids: [],
            source_ids: ["SRC-1"],
            provenance_note: "Direct exclusion",
            has_conflict: false,
          },
        ],
        tentative_future_scope: [],
        pending_decisions: [],
        unresolved_decisions: [
          {
            issue_id: "ISS-PAY",
            title: "Payment provider selection",
            reason: "Gateway undecided.",
            priority: "important",
            decision_status: "Awaiting client approval",
            decision_owner: "developer_proposes",
            related_requirement_ids: ["REQ-1"],
            related_question_id: "QUE-PAY",
            question_text: "Which payment gateway?",
            proposed_solution: "Stripe",
            approval_state: "not_approved",
          },
        ],
        clarification_questions: [],
        conflicts: [],
        assumptions_and_proposals: [],
        source_references: ["SRC-1", "SRC-2", "SRC-3"],
        evidence_links: [],
        section_notes: {},
        is_stale: false,
        review_status: "pending_review",
        approval_state: "not_approved",
        status: "draft_pending_review",
        storage_notice: "Memory",
      };
      return { ok: true, status: 200, json: async () => brief };
    }
    if (url.endsWith("/api/projects/proj_ecom/briefs") && method === "GET") {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          project_id: "proj_ecom",
          is_stale: false,
          latest_brief: brief,
          items: brief ? [brief] : [],
          storage_notice: "Memory",
        }),
      };
    }
    if (url.endsWith("/api/projects/proj_ecom/briefs/brf_ecom") && method === "PATCH") {
      if (failNextBriefSave) {
        failNextBriefSave = false;
        return {
          ok: false,
          status: 503,
          json: async () => ({
            error: {
              code: "TEMPORARY_UNAVAILABLE",
              message: "Temporary save failure. Your draft edits are preserved.",
            },
          }),
        };
      }
      nextBriefRev += 1;
      if (brief) {
        brief = { ...brief, overview: body.overview, revision: nextBriefRev };
      }
      return { ok: true, status: 200, json: async () => brief };
    }

    return { ok: false, status: 404, json: async () => ({ error: { message: "Not found" } }) };
  });

  return {
    fetchMock,
    setFailNextBriefSave: (val: boolean) => {
      failNextBriefSave = val;
    },
  };
}

function renderWalkthrough(initialEntries: string[]) {
  return render(
    <ThemeProvider>
      <ToastProvider>
        <AuthProvider>
          <ActiveProjectProvider>
            <MemoryRouter initialEntries={initialEntries}>
              <AppRoutes />
            </MemoryRouter>
          </ActiveProjectProvider>
        </AuthProvider>
      </ToastProvider>
    </ThemeProvider>
  );
}

describe("Prompt 17 End-to-End Acceptance Walkthrough (Clothing E-commerce Website)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    try {
      window.sessionStorage.clear();
    } catch {
      // ignore
    }
  });

  it("completes the full discovery workflow, preserves provenance & approval boundaries, recovers from save errors, and restores state on reopen", async () => {
    const backend = makeStatefulBackendMock();
    vi.stubGlobal("fetch", backend.fetchMock);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: vi.fn().mockResolvedValue(undefined) },
      configurable: true,
    });

    const first = renderWalkthrough(["/"]);

    // 1-4. Overview -> Start New Project Intake
    expect(
      await screen.findByText("Turn unclear client requests into clear project requirements.")
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Start New Project Intake/i }));

    // 5-9. Create project and add Written Request, Phone Call Notes, and Email
    const titleInput = await screen.findByLabelText(/Project Title/i);
    fireEvent.change(titleInput, { target: { value: "Clothing E-commerce Website" } });

    fireEvent.change(screen.getByLabelText(/Client Written Request/i), {
      target: {
        value:
          "I want an online clothing store where customers can browse products, search for clothing, and make online payments.",
      },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add Written Source/i }));

    fireEvent.click(screen.getByRole("tab", { name: "Call & Meeting Notes" }));
    fireEvent.change(screen.getByRole("textbox", { name: /Meeting Notes/i }), {
      target: {
        value: "The client mentioned five main pages. They have not selected a payment gateway.",
      },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add Meeting Notes/i }));

    fireEvent.click(screen.getByRole("tab", { name: "Written Client Request" }));
    fireEvent.change(screen.getByLabelText(/Written Source Type/i), {
      target: { value: "email" },
    });
    fireEvent.change(screen.getByLabelText(/Client Written Request/i), {
      target: { value: "We now expect six main pages instead of five." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add Written Source/i }));

    // 10-11. Confirm provenance distinction on source cards and save to backend
    expect(screen.getAllByText(/Written Source · Unapproved/i)).toHaveLength(2);
    expect(screen.getByText(/Freelancer Note · Unverified/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Save Project Draft to Backend/i }));
    await screen.findByText(/Active Backend Project: proj_ecom/i);

    // 12-16. Complete intake, run Engine 1, inspect evidence
    fireEvent.click(screen.getByRole("button", { name: /Review Information/i }));
    fireEvent.click(screen.getByRole("button", { name: /Complete Intake Validation/i }));
    await screen.findByText(/Intake Completed · Ready for Requirement Extraction/i);

    fireEvent.click(screen.getByRole("tab", { name: /3\. Extract Requirements/i }));
    fireEvent.click(screen.getByRole("button", { name: /Extract Requirements/i }));
    expect(await screen.findByText("Online payment functionality")).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: /View Evidence/i })[0]);
    expect(await screen.findByText("make online payments")).toBeInTheDocument();

    // 17-19. Run Engine 2, inspect Confirmed/Unclear/Missing/Conflicts
    fireEvent.click(screen.getByRole("button", { name: /Proceed to Ambiguity Analysis/i }));
    fireEvent.click(screen.getByRole("button", { name: /Analyze Requirements/i }));
    expect(await screen.findByText("Payment provider selection")).toBeInTheDocument();
    expect(screen.getByText(/Page count conflict: 5 vs 6 pages/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /Unclear \(1\)/i }));
    expect(screen.getByText("ASAP completion timeline")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: /Conflicts \(1\)/i }));
    expect(screen.getByText(/Page count conflict/i)).toBeInTheDocument();

    // 20-26. Engine 3: Generate questions, copy, Developer Will Recommend, record answer, Reconcile
    fireEvent.click(screen.getByRole("button", { name: /Proceed to Clarifications/i }));
    fireEvent.click(
      screen.getAllByRole("button", { name: /Generate Clarification Questions/i })[0]
    );
    expect(
      await screen.findByText(/Which payment gateway should be integrated/i)
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Copy$/i }));
    expect(await screen.findByText(/Copied 1 question/i)).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText(/Developer Will Recommend/i));
    fireEvent.change(
      screen.getByLabelText(/Developer recommendation \(remains awaiting client approval\)/i),
      { target: { value: "Recommend Stripe" } }
    );
    fireEvent.change(screen.getByLabelText(/Record answer or client note/i), {
      target: { value: "Client asked for a recommendation." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Decision & Response/i }));
    expect(await screen.findByText(/Saved with unverified provenance/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Reconcile Answer/i }));
    expect(
      await screen.findByText(/Reconciliation Proposals \(Before \/ After Review\)/i)
    ).toBeInTheDocument();

    // 27-32 & 38-40. Engine 4: Brief generation, deliverables separation, edit failure recovery + save
    fireEvent.click(screen.getByRole("tab", { name: /6\. Project Brief/i }));
    fireEvent.click(screen.getAllByRole("button", { name: /Generate Project Brief/i })[0]);
    expect(await screen.findByText(/Client-Approved Deliverables \(0\)/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Preliminary Deliverables — Awaiting Approval \(1\)/i)
    ).toBeInTheDocument();
    expect(screen.getByText(/We do not need a loyalty program/i)).toBeInTheDocument();

    backend.setFailNextBriefSave(true);
    fireEvent.click(screen.getByRole("button", { name: /Edit Brief/i }));
    const overviewBox = screen.getByRole("textbox", { name: /Project Overview/i });
    fireEvent.change(overviewBox, { target: { value: "Polished clothing store brief overview." } });
    fireEvent.click(screen.getByRole("button", { name: /Save Changes/i }));

    // Failure feedback preserves user edit and allows clean retry
    expect(await screen.findByText(/Temporary save failure/i)).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: /Project Overview/i })).toHaveValue(
      "Polished clothing store brief overview."
    );

    fireEvent.click(screen.getByRole("button", { name: /Save Changes/i }));
    expect(await screen.findByText(/Saved draft revision 2\./i)).toBeInTheDocument();

    // 33-35. Reopen project fresh -> state restores without automatic AI POSTs
    first.unmount();
    const postCallsBeforeReopen = backend.fetchMock.mock.calls.filter(
      ([, opts]) => (opts?.method ?? "GET") === "POST"
    ).length;

    renderWalkthrough(["/projects/new?projectId=proj_ecom&tab=brief"]);
    expect(await screen.findByText("Polished clothing store brief overview.")).toBeInTheDocument();

    await waitFor(() => {
      const postCallsAfterReopen = backend.fetchMock.mock.calls.filter(
        ([, opts]) => (opts?.method ?? "GET") === "POST"
      ).length;
      expect(postCallsAfterReopen).toBe(postCallsBeforeReopen);
    });
  }, 20000);
});
