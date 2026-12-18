/**
 * Spec: visualize-complex-scenario-process — artifact shapes.
 *
 * These interfaces mirror the REAL shapes of the harness JSON artifacts read
 * through `readHarnessArtifact` (MCP port 8002, GET /api/harness-artifact/read).
 * Sources of truth (do not guess):
 *   - notes/{project}/harness/scenario_yield_matrix.json
 *   - notes/{project}/harness/pipeline_run_report.json  (db_comparison)
 *   - notes/{project}/harness/stage_funnel.json
 *   - notes/{project}/harness/supervision_report.json
 *   - notes/{project}/harness/case_semantic_audit.json
 *   - notes/{project}/harness/rejected_cases.json
 *   - notes/{project}/harness/narrative_journey_candidates.draft.json
 *   - notes/{project}/harness/generated_cases_v2_resolved.json
 *
 * All fields that only exist in some run variants are optional so the UI can
 * degrade gracefully for projects whose artifacts are older / missing keys.
 */

// ─── scenario_yield_matrix.json ──────────────────────────────────────────────

export type YieldMatrixDropped = Record<string, number>;

export interface YieldMatrixRow {
  routed: number;
  generated: number;
  /** reason key → count (journey_skip / fault_gate / dedup_* / ...) */
  dropped: YieldMatrixDropped;
  dropped_total: number;
}

export interface YieldMatrixSummary {
  total_generated?: number;
  total_dropped?: YieldMatrixDropped;
  dropped_total_sum?: number;
  over_12_step_cases?: number;
  produced_count?: number;
  unattributed_residual?: number;
  p71_pending_approval?: number;
  p71_hint?: string;
}

export interface ScenarioYieldMatrix {
  generated_at?: string;
  rows: Record<string, YieldMatrixRow>;
  summary?: YieldMatrixSummary;
}

// ─── pipeline_run_report.json (only fields this feature consumes) ────────────

export interface DbComparison {
  expected_to_db?: number;
  actual_to_db?: number;
  expected_import?: number;
  actual_import?: number;
}

export interface PipelineRunReportArtifact {
  db_comparison?: DbComparison;
  unique_dropped_count?: number;
  unique_dropped?: { case: string; reasons: string[] }[];
}

// ─── stage_funnel.json ────────────────────────────────────────────────────────

export interface StageFunnelDrop {
  case_id: string;
  reason: string;
}

export interface StageFunnelStage {
  name: string;
  input_count?: number;
  output_count?: number;
  dropped: StageFunnelDrop[];
}

export interface StageFunnel {
  total_input?: number;
  total_output?: number;
  total_dropped?: number;
  stages: StageFunnelStage[];
  generated_at?: string;
}

// ─── supervision_report.json ─────────────────────────────────────────────────

export interface SupervisionCheck {
  check_id?: number;
  check_name: string;
  passed: boolean;
  severity?: 'reject' | 'warn' | string;
  message?: string;
  failed_cases?: string[];
}

export interface SupervisionReport {
  checks: SupervisionCheck[];
  total_passed?: number;
  total_failed?: number;
  blocked?: boolean;
  summary?: string;
}

// ─── case_semantic_audit.json (only fields this feature consumes) ────────────

export interface SemanticAuditStep {
  step_no?: number;
  action?: string;
  failures?: string[];
  warnings?: string[];
  passed?: boolean;
}

export interface SemanticAuditCase {
  case_name: string;
  passed: boolean;
  step_count?: number;
  steps?: SemanticAuditStep[];
}

export interface CaseSemanticAudit {
  case_audits: SemanticAuditCase[];
}

// ─── rejected_cases.json ─────────────────────────────────────────────────────

export interface RejectedCasesArtifact {
  rejected_count?: number;
  /** Items are plain case-name strings in some variants, objects in others. */
  rejected_cases: unknown[];
}

// ─── journey_skip_records.json / fault_skip_records.json ────────────────────
// Written by case_generator_v2 when a scenario flow/page pair is skipped
// before any case exists (matrix "journey_skip" / "fault_gate" drop reasons).
// Records are per-FLOW, not per-case — there is no case_id, so the drill-down
// synthesises a stable display id from the flow/page descriptor.

export interface JourneySkipRecord {
  scenario_id?: string;
  parent_page?: string;
  child_page?: string;
  reason?: string;
  detail?: string;
}

export interface FaultSkipRecord {
  scenario_id?: string;
  page?: string;
  reason?: string;
  detail?: string;
}

// ─── narrative_journey_candidates.draft.json ─────────────────────────────────

export interface NarrativeConfirmation {
  status?: string;
  approved: boolean;
  confirmed_by?: string | null;
  confirmed_at?: string | null;
}

export interface NarrativeCandidateStep {
  order?: number;
  kind?: string;
  client_fn?: string | null;
  action_en?: string;
  expected_en?: string;
  page?: string | null;
  page_unit?: string | null;
}

export interface NarrativeCandidate {
  cq_id: string;
  title_en?: string;
  title_zh?: string;
  role?: string;
  goal_en?: string;
  goal_zh?: string;
  steps: NarrativeCandidateStep[];
  confirmation: NarrativeConfirmation;
}

export interface NarrativeJourneyDraft {
  project?: string;
  generated_at?: string;
  status?: string;
  spec?: string;
  caveats?: string[];
  candidates: NarrativeCandidate[];
}

// ─── generated_cases_v2_resolved.json ────────────────────────────────────────

export interface IntentHint {
  context?: string;
  action?: string;
  target_type?: string;
  label?: string;
  value?: string;
  /** Assertion expectation of a verify step (boolean / string / object). */
  expected?: unknown;
  wait_navigation?: boolean;
  llm_fallback_eligible?: boolean;
  resolved_url?: string;
  resolved_menu_path?: string;
  target?: { type?: string; label?: string };
}

export interface ResolvedStep {
  step_no: number;
  action: string;
  /** Standard cases use `expected`, narrative-journey cases use `expectation`. */
  expected?: string;
  expectation?: string;
  intent?: string;
  target?: string;
  client_fn?: string;
  parameter?: string;
  intent_hint?: IntentHint;
}

export interface ResolvedCase {
  case_name: string;
  case_type?: string;
  scenario_id?: string;
  scenario_name?: string;
  page_name?: string;
  template_type?: string;
  description?: string;
  steps: ResolvedStep[];
}

export interface GeneratedCasesResolved {
  generated_at?: string;
  case_count?: number;
  cases: ResolvedCase[];
}
