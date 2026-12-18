import { useState, useEffect, type FC, type CSSProperties } from 'react';
import { Card, Tag, Spin, Button, Typography } from 'antd';
import { getPipelineRunReport } from '@/api/projectApi';

/** Single stage entry in the pipeline run report.
 *
 * Mirrors backend `_VALID_STATUSES` in
 * pipeline_run_report.py: ("success" | "failed" | "skipped" | "partial" | "reused").
 * `reused` is emitted when the user passes `--from-stage` to skip earlier
 * stages — those stages inherit upstream output from a previous run
 * (status displayed as grey "Reused" tag in the frontend).
 */
export interface PipelineStage {
  stage_name: string;
  status: 'success' | 'failed' | 'skipped' | 'partial' | 'reused' | 'pending';
  input_count: number;
  output_count: number;
  dropped: unknown[];
  duration_ms: number;
  skipped_reason: string | null;
  impact: string | null;
  errors: Array<{ error: string }>;
}

/** Single artifact entry in the harness ↔ executor consistency audit. */
export interface ConsistencyArtifactEntry {
  name: string;
  stage: string;
  path_pattern?: string;
  consumer: string;
  status:
    | 'aligned'
    | 'partial'
    | 'aligned-via-alternate'
    | 'harness-internal'
    | 'generated-not-consumed'
    | 'consumed-not-generated';
  runtime_source?: string;
  exists?: boolean;
  notes?: string;
}

/** Schema alignment between pydantic models and exported JSON schema. */
export interface SchemaAlignment {
  pydantic_hash: string;
  json_schema_hash: string;
  drift_risk: 'low' | 'medium' | 'high';
  remediation_hint?: string;
}

/** Harness ↔ executor consistency audit section of the pipeline run report. */
export interface ConsistencyAudit {
  artifacts: ConsistencyArtifactEntry[];
  summary: {
    aligned: number;
    partial: number;
    aligned_via_alternate: number;
    harness_internal: number;
    generated_not_consumed: number;
    consumed_not_generated: number;
    total: number;
  };
  overall_status: 'ok' | 'warning' | 'error';
  schema_alignment?: SchemaAlignment;
}

/** By-repair-action breakdown of the active repair summary. */
export interface ByRepairAction {
  A_rescan_semantic_snapshot: number;
  B_template_branch_added: number;
  C_prompt_rewrite_rule_added: number;
}

/** By-pattern breakdown of the active repair summary. */
export interface ByPattern {
  positional_row: number;
  positional_column: number;
  positional_tab: number;
  container_ref: number;
  dynamic_element: number;
}

/** Sample repaired case entry shown in the active repair summary. */
export interface SampleRepairedCase {
  scenario_id: string;
  page: string;
  label_before: string | null;
  label_after: string | null;
  row_spec: string | null;
  repair_actions_taken: string[];
}

/** Active repair summary section of the pipeline run report. */
export interface ActiveRepairSummary {
  total_cases_repaired: number;
  total_cases_dropped_after_repair_fail: number;
  repair_success_rate: number;
  by_repair_action: ByRepairAction;
  by_pattern: ByPattern;
  sample_repaired_cases: SampleRepairedCase[];
}

/** Check 12 — Standardize ambiguity warning summary (predicted prompt rule conflicts). */
export interface StandardizeAmbiguitySummary {
  total_warnings: number;
  total_cases_affected: number;
  by_conflict_type: {
    'AMBIG-1': number;
    'AMBIG-1b': number;
    'AMBIG-2': number;
    'AMBIG-3': number;
    'AMBIG-4': number;
    unknown: number;
  };
  sample_warnings: Array<{
    case_name: string;
    step_no: number;
    action: string;
    conflict_id: string;
    warning_message: string;
  }>;
}

/** Check 13 — Template AST audit summary (per-executor architectural defects).
 *
 * Detects 3 classes of bugs at harness time using AST analysis:
 *  - SHARED_HELPER_NOT_PREPENDED: executor omits the shared_ui_helpers.py.tpl
 *    prepend → shared sync/async helpers (e.g., _resolve_value_and_column)
 *    become NameError at runtime. Root cause of runGuid=b94efd7c Step3.
 *  - UNDEFINED_REFERENCE: template calls a shared helper that doesn't exist
 *    (typo / post-rename leftover).
 *  - PLACEHOLDER_RESIDUE: SCREAMING_SNAKE_CASE placeholder not substituted
 *    (e.g., {FAST_TIMEOUT}) → 100% NameError at runtime.
 */
export interface TemplateAstWarningSummary {
  executors_audited: number;
  executors_passed: number;
  executors_failed: number;
  total_errors: number;
  total_warnings: number;
  by_category: Record<string, number>;
  by_project: Record<
    string,
    {
      total: number;
      passed: number;
      failed: number;
      errors: number;
      total_warnings: number;
    }
  >;
  sample_errors: Array<{
    project: string;
    executor: string;
    category: string;
    detail: string;
    line?: number;
    severity: string;
  }>;
}

/** Check 14 — Manifest duplicate audit summary (anti-proliferation gatekeeper).
 *
 * Uses ratchet pattern: current duplicates are baseline tech debt,
 * NEW duplicates (above baseline) trigger warnings. Prevents future projects
 * from introducing copy-paste helper duplication.
 */
export interface ManifestDuplicateWarningSummary {
  duplicates_count: number;
  dead_code_count: number;
  new_duplicates_count: number;
  new_dead_code_count: number;
  baseline_established: boolean;
  passed: boolean;
  new_duplicates: Array<{
    helper_name: string;
    defined_in: string[];
    detail: string;
  }>;
  new_dead_code: Array<{
    helper_name: string;
    detail: string;
  }>;
  total_warnings: number;
}

/** Failure Classification summary (P-Fix-SelectMenuItemRoute 2026-08-11).
 *
 * Aggregates failure_classification_report.json into a per-class (A-E)
 * breakdown so the Home report can surface "what kind of failures
 * occurred" and "where to fix them" — including the new routing_error
 * (Class 9, letter C).
 *
 * Produced by: PipelineRunReport.record_failure_classification()
 * Source file: notes/{project}/harness/failure_classification_report.json
 */
export interface FailureClassificationSummary {
  total_failures: number;
  by_letter: {
    A: number;
    B: number;
    C: number;
    D: number;
    E: number;
  };
  by_class: Record<string, number>;
  by_fix_target: Record<string, number>;
  top_suggested_fixes: Array<{
    classification_name: string;
    count: number;
    suggested_action: string;
  }>;
  routing_error_count: number;
}

/** Harness Consistency KPIs (Phase A of harness-dual-entry spec).
 *
 * Reflects how much the runtime is consuming harness-produced knowledge.
 * Each metric has `has_data` so the UI can show "No runtime data" in grey
 * when the project has no runtime activity yet.
 *
 * Produced by: PipelineRunReport.record_consistency_kpis()
 */
export interface ConsistencyKpis {
  b1_routing_consumption: {
    has_data: boolean;
    consulted: number;
    total_failed_steps: number;
    rate: number;
  };
  b2_failure_classification: {
    has_data: boolean;
    surfaced: number;
    total_failed_cases: number;
    rate: number;
  };
  consistency_penetration: {
    has_data: boolean;
    aligned: number;
    total: number;
    rate: number;
  };
}

/** Root shape of notes/{project}/harness/pipeline_run_report.json. */
export interface PipelineRunReport {
  project: string;
  /** Harness run GUID when present (SaveReport / pipeline finalize). */
  run_guid?: string;
  run_timestamp?: string;
  generated_at?: string;
  stages: PipelineStage[];
  /** Cross-stage deduped dropped-case count (2026-09-02): the same case
   *  recorded as dropped in multiple stages (e.g. whole_case_validation
   *  threshold_gate AND import_postprocess pre_import) counts once.
   *  Optional — absent on reports produced before the dedup was added;
   *  the UI degrades to the raw per-stage entry sum. */
  unique_dropped_count?: number;
  /** Per-case dedup detail backing unique_dropped_count. */
  unique_dropped?: Array<{
    case: string;
    reasons: string[];
    stages: string[];
  }>;
  db_comparison: {
    expected_to_db: number;
    actual_to_db: number;
    expected_import: number;
    actual_import: number;
  };
  consistency_audit?: ConsistencyAudit;
  active_repair_summary?: ActiveRepairSummary;
  standardize_ambiguity?: StandardizeAmbiguitySummary;
  template_ast_warnings?: TemplateAstWarningSummary;
  manifest_duplicate_warnings?: ManifestDuplicateWarningSummary;
  failure_classification?: FailureClassificationSummary;
  /** Spec: harness-dual-entry-and-home-report-indicators Phase A. */
  consistency_kpis?: ConsistencyKpis;
  /** Spec: harness-dual-entry Phase C1 — STAGE_DESCRIPTIONS registry. */
  stage_descriptions?: Record<string, string>;
  /** Spec: harness-dual-entry Phase B1 — "source_driven" | "cases_only". */
  scenario?: string;
  /** P-Monitor-StageMapVisibility (2026-09-02) — post-persist round-trip
   *  check written by the pipeline itself at finalize time (FULL runs
   *  only): did the Stage Map API actually return THIS run as the latest
   *  full report? ok=false means this full run is shadowed (the DealForce
   *  run9 bug class — case-level reports overwriting the full-run Stage
   *  Map). Absent on backends/runs that predate the monitor or on
   *  case-level runs (which legitimately never run the check). */
  stage_map_visibility?: {
    checked: boolean;
    ok: boolean;
    detail: string;
    shown_run_timestamp?: string;
    expected_run_timestamp?: string;
  };
  /** Spec: harness-dual-entry Phase D1 — artifact drill-down section. */
  artifact_drilldown?: {
    total_found: number;
    total_missing: number;
    artifacts: Array<{
      name: string;
      stage: string;
      description?: string;
      exists: boolean;
      size_bytes?: number;
      metrics?: Record<string, unknown>;
      suggested_fix?: { description: string; command: string };
    }>;
  };
  /** Spec: llm-fallback-classifier-rule-resync Task 6 — LLM fallback prompt
   * standardization changes. Populated by case_semantic_auditor when any
   * step has intent_hint.llm_fallback_eligible=True. */
  llm_fallback_standardization?: {
    total_changes: number;
    changed_prompts: number;
    unchanged_prompts: number;
    reason_counts: Record<string, number>;
  };
  /** Per-step prompt change records (original → standardized). */
  prompt_changes?: Array<{
    case_name: string;
    step_no: number;
    reason: string;
    original_action: string;
    standardized_action: string;
    changed: boolean;
    fields?: Record<string, unknown>;
  }>;
  /** Spec Task 15.6 — Incremental skip summary emitted when the harness is
   *  invoked with staleOnly=true (or any filter that causes cases to be
   *  skipped as "fresh"). Reports how many cases were skipped (already up
   *  to date) vs standardized (stale / never harnessed). Optional — only
   *  present when the harness run actually applied a stale-only filter. */
  incremental_skip_summary?: {
    total_cases: number;
    skipped_fresh: number;
    standardized_stale: number;
    /** ISO timestamp of the filter evaluation (for audit trail). */
    evaluated_at?: string;
    /** Strategy that produced this skip summary. */
    strategy?: string;
  };
  /** Spec: cq-quality-assurance-and-supervision-gate — CQ (Competency
   * Question) quality summary surfaced in the pipeline run report.
   * Populated by the CQ quality gate that runs inside the case_generator
   * stage (R1-R8 validation + supervision gate + coverage reporter).
   * Entirely OPTIONAL — absent when CQ assurance is disabled or the
   * backend predates CQ support; the UI degrades gracefully to 0. */
  cq_quality_summary?: {
    /** Total CQs in the inventory after the quality gate (cq_inventory.json). */
    total_cqs: number;
    /** CQs covered by ≥1 generated case (cq_coverage_report.json covered_cqs). */
    covered_cqs: number;
    /** CQs rejected by R1-R8 validation (cq_rejected.json). */
    rejected_cqs: number;
    /** CQ cases rejected by supervision_gate (cq_rejected_cases.json count). */
    rejected_cases: number;
    /** 4 core KPIs from cq_quality_report.json (each 0..1).
     *  pass_rate / answer_rate are emitted as the literal string "pending"
     *  before any batch run has executed (first-write in SubTask 4.1);
     *  post-batch they become numeric. */
    kpis: {
      coverage: number;
      executable_rate: number;
      pass_rate: number | 'pending';
      answer_rate: number | 'pending';
    };
    /** Spec Task 8 — Entity Classification counts (4-layer standard).
     *  Optional: absent on backend versions that predate Stage 1.5; the
     *  UI degrades gracefully to 0. Source: entity_classification.json
     *  aggregated by the CQ quality gate. */
    business_entities?: number;
    /** Technical entities filtered out (e.g. TestCaseTempEntity). */
    technical_entities?: number;
    /** Gray-zone entities (heuristic inconclusive — defaulted to business
     *  when LLM is disabled). Surfaced as a warning when > 3. */
    gray_zone?: number;
    /** Spec Task 8 — LLM 3-scheme invocation counts (Reference / Review /
     *  Feedback). Optional: absent when LLM augmentation is disabled or
     *  the backend predates CQ support; the UI degrades to 0. */
    reference_calls?: number;
    review_calls?: number;
    feedback_calls?: number;
  };
}

interface PipelineRunReportBlockProps {
  projectId: string | null;
  onOpenModal: () => void;
}

// --- Glassmorphism styles (designed for the hero gradient background) ---
const containerStyle: CSSProperties = {
  background: 'rgba(255, 255, 255, 0.1)',
  backdropFilter: 'blur(12px)',
  WebkitBackdropFilter: 'blur(12px)',
  border: '1px solid rgba(255, 255, 255, 0.18)',
  borderRadius: 14,
  marginBottom: 16,
  cursor: 'pointer',
  transition: 'background 0.2s ease, border-color 0.2s ease',
};

const statTileStyle: CSSProperties = {
  background: 'rgba(255, 255, 255, 0.08)',
  borderRadius: 10,
  padding: '12px 14px',
};

const statLabelStyle: CSSProperties = {
  fontSize: 11,
  fontWeight: 600,
  textTransform: 'uppercase',
  letterSpacing: '0.8px',
  color: 'rgba(255, 255, 255, 0.65)',
  marginBottom: 4,
};

const statValueBaseStyle: CSSProperties = {
  fontSize: 22,
  fontWeight: 700,
  lineHeight: 1.1,
};

/** Compact stat tile used inside the report block. */
const StatTile: FC<{ label: string; value: string | number; valueColor?: string }> = ({
  label,
  value,
  valueColor = '#fff',
}) => (
  <div style={statTileStyle}>
    <div style={statLabelStyle}>{label}</div>
    <div style={{ ...statValueBaseStyle, color: valueColor }}>{value}</div>
  </div>
);

/** Unwraps the API response, handling both raw JSON and the standard { Tag, Data } envelope. */
function unwrapReport(res: unknown): PipelineRunReport | null {
  if (!res || typeof res !== 'object') return null;
  const outer = (res as { data?: unknown }).data ?? res;
  if (!outer || typeof outer !== 'object') return null;
  if ('Data' in outer) {
    const inner = (outer as { Data?: PipelineRunReport }).Data;
    return inner ?? null;
  }
  // Assume the outer object IS the report (has stages / db_comparison).
  if ('stages' in outer || 'db_comparison' in outer) {
    return outer as PipelineRunReport;
  }
  return null;
}

const PipelineRunReportBlock: FC<PipelineRunReportBlockProps> = ({ projectId, onOpenModal }) => {
  const [loading, setLoading] = useState(false);
  const [report, setReport] = useState<PipelineRunReport | null>(null);

  useEffect(() => {
    if (!projectId) {
      setReport(null);
      return;
    }
    let cancelled = false;
    const fetchReport = async () => {
      setLoading(true);
      try {
        // Bounded fetch — the C# report endpoint takes ~5s (54KB payload);
        // 30s ceiling guarantees the spinner can never hang forever.
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 30000);
        const res = await getPipelineRunReport(projectId, { signal: controller.signal });
        clearTimeout(timeoutId);
        if (cancelled) return;
        setReport(unwrapReport(res));
      } catch {
        if (!cancelled) setReport(null);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    fetchReport();
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  // --- Loading state ---
  if (loading) {
    return (
      <Card style={{ ...containerStyle, cursor: 'default' }} bodyStyle={{ padding: 16 }}>
        <Spin size="small" />
        <Typography.Text style={{ color: 'rgba(255,255,255,0.85)', marginLeft: 12, fontSize: 14 }}>
          Loading pipeline report...
        </Typography.Text>
      </Card>
    );
  }

  // --- No report ---
  if (!report) {
    return (
      <Card style={{ ...containerStyle, cursor: 'default' }} bodyStyle={{ padding: 16 }}>
        <Typography.Text style={{ color: 'rgba(255,255,255,0.7)', fontSize: 14 }}>
          No pipeline run report yet. Run harness pipeline to generate.
        </Typography.Text>
      </Card>
    );
  }

  // --- Compute summary stats ---
  const stages = report.stages ?? [];
  const totalStages = stages.length;
  const successCount = stages.filter((s) => s.status === 'success').length;
  const totalDropped = stages.reduce((sum, s) => sum + (s.dropped?.length ?? 0), 0);
  const totalErrors = stages.reduce((sum, s) => sum + (s.errors?.length ?? 0), 0);
  const dbComparison = report.db_comparison;
  const expectedToDb = dbComparison?.expected_to_db ?? 0;
  const actualToDb = dbComparison?.actual_to_db ?? 0;

  const hasFailures = stages.some((s) => s.status === 'failed');
  const allSuccess = totalStages > 0 && stages.every((s) => s.status === 'success');

  const projectName = report.project || projectId || 'Unknown';
  const timestamp = report.run_timestamp ?? report.generated_at ?? '';

  const accentColor = hasFailures
    ? 'rgba(252, 165, 165, 0.6)'
    : allSuccess
      ? 'rgba(134, 239, 172, 0.6)'
      : 'rgba(255, 255, 255, 0.18)';

  const statusTag = hasFailures
    ? { color: 'red' as const, label: 'Issues Found' }
    : allSuccess
      ? { color: 'green' as const, label: 'All Passed' }
      : { color: 'orange' as const, label: 'Partial' };

  return (
    <Card
      style={{ ...containerStyle, borderColor: accentColor }}
      bodyStyle={{ padding: 16 }}
      onClick={onOpenModal}
    >
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          marginBottom: 14,
          flexWrap: 'wrap',
          gap: 8,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <Typography.Text style={{ color: '#fff', fontSize: 15, fontWeight: 700 }}>
            Pipeline Run Report
          </Typography.Text>
          <Tag color={statusTag.color} style={{ margin: 0 }}>
            {projectName}
          </Tag>
          <Tag color={statusTag.color} style={{ margin: 0 }}>
            {statusTag.label}
          </Tag>
          {timestamp && (
            <Typography.Text style={{ color: 'rgba(255,255,255,0.65)', fontSize: 12 }}>
              {timestamp}
            </Typography.Text>
          )}
        </div>
        <Button
          size="small"
          style={{
            background: 'rgba(255,255,255,0.15)',
            border: '1px solid rgba(255,255,255,0.3)',
            color: '#fff',
          }}
          onClick={(e) => {
            e.stopPropagation();
            onOpenModal();
          }}
        >
          View Details
        </Button>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 12 }}>
        <StatTile label="Stages" value={`${successCount}/${totalStages}`} />
        <StatTile label="Generated" value={expectedToDb} />
        <StatTile label="DB" value={actualToDb} />
        <StatTile label="Dropped" value={totalDropped} valueColor={totalDropped > 0 ? '#fbbf24' : '#fff'} />
        <StatTile label="Errors" value={totalErrors} valueColor={totalErrors > 0 ? '#fca5a5' : '#fff'} />
        <StatTile
          label="Repaired"
          value={report.active_repair_summary?.total_cases_repaired ?? 0}
          valueColor={
            (report.active_repair_summary?.total_cases_repaired ?? 0) > 0 ? '#86efac' : '#fff'
          }
        />
        <StatTile
          label="Unrepairable"
          value={report.active_repair_summary?.total_cases_dropped_after_repair_fail ?? 0}
          valueColor={
            (report.active_repair_summary?.total_cases_dropped_after_repair_fail ?? 0) > 0
              ? '#fca5a5'
              : '#fff'
          }
        />
        {report.consistency_audit?.summary && (
          <StatTile
            label="Consistency"
            value={
              (report.consistency_audit.summary.generated_not_consumed ?? 0) > 0
                ? `${'\u26A0\uFE0F'} ${report.consistency_audit.summary.generated_not_consumed} gaps`
                : `${'\u2705'} Aligned`
            }
            valueColor={
              (report.consistency_audit.summary.generated_not_consumed ?? 0) > 0 ? '#fca5a5' : '#86efac'
            }
          />
        )}
        {report.consistency_kpis?.b1_routing_consumption?.has_data && (
          <StatTile
            label="B1 Routing"
            value={`${report.consistency_kpis.b1_routing_consumption.consulted}/${report.consistency_kpis.b1_routing_consumption.total_failed_steps}`}
            valueColor={
              report.consistency_kpis.b1_routing_consumption.rate < 30 ? '#fca5a5' : '#86efac'
            }
          />
        )}
        {report.consistency_kpis?.b2_failure_classification?.has_data && (
          <StatTile
            label="B2 Classification"
            value={`${report.consistency_kpis.b2_failure_classification.surfaced}/${report.consistency_kpis.b2_failure_classification.total_failed_cases}`}
            valueColor={
              report.consistency_kpis.b2_failure_classification.rate < 30 ? '#fca5a5' : '#86efac'
            }
          />
        )}
        {report.consistency_kpis?.consistency_penetration?.has_data && (
          <StatTile
            label="Penetration"
            value={`${report.consistency_kpis.consistency_penetration.rate}%`}
            valueColor={
              report.consistency_kpis.consistency_penetration.rate < 30 ? '#fca5a5' : '#86efac'
            }
          />
        )}
        {report.standardize_ambiguity && report.standardize_ambiguity.total_warnings > 0 && (
          <StatTile
            label="Prompt Ambiguity"
            value={`${'\u26A0\uFE0F'} ${report.standardize_ambiguity.total_warnings}`}
            valueColor="#fbbf24"
          />
        )}
        {report.standardize_ambiguity && report.standardize_ambiguity.total_warnings > 0 && (
          <StatTile
            label="Ambiguity Cases"
            value={report.standardize_ambiguity.total_cases_affected}
            valueColor="#fbbf24"
          />
        )}
        {report.template_ast_warnings &&
          report.template_ast_warnings.executors_audited > 0 && (
            <StatTile
              label="AST Audit"
              value={
                report.template_ast_warnings.total_errors > 0
                  ? `${'\u274C'} ${report.template_ast_warnings.total_errors} err`
                  : `${'\u2705'} ${report.template_ast_warnings.executors_passed}/${report.template_ast_warnings.executors_audited}`
              }
              valueColor={
                report.template_ast_warnings.total_errors > 0 ? '#fca5a5' : '#86efac'
              }
            />
          )}
        {report.manifest_duplicate_warnings &&
          (report.manifest_duplicate_warnings.duplicates_count > 0 ||
            report.manifest_duplicate_warnings.baseline_established) && (
            <StatTile
              label="Dup Ratchet"
              value={
                report.manifest_duplicate_warnings.new_duplicates_count > 0 ||
                report.manifest_duplicate_warnings.new_dead_code_count > 0
                  ? `${'\u274C'} +${report.manifest_duplicate_warnings.new_duplicates_count + report.manifest_duplicate_warnings.new_dead_code_count} new`
                  : `${'\u2705'} ${report.manifest_duplicate_warnings.duplicates_count} base`
              }
              valueColor={
                report.manifest_duplicate_warnings.new_duplicates_count > 0 ||
                report.manifest_duplicate_warnings.new_dead_code_count > 0
                  ? '#fca5a5'
                  : '#86efac'
              }
            />
          )}
        {report.failure_classification &&
          report.failure_classification.total_failures > 0 && (
            <StatTile
              label="Fail Class"
              value={`${'\u26A0\uFE0F'} ${report.failure_classification.total_failures}`}
              valueColor="#fbbf24"
            />
          )}
        {report.failure_classification &&
          report.failure_classification.routing_error_count > 0 && (
            <StatTile
              label="Routing Err"
              value={`${'\u274C'} ${report.failure_classification.routing_error_count}`}
              valueColor="#fca5a5"
            />
          )}
        {report.consistency_audit?.schema_alignment &&
          report.consistency_audit.schema_alignment.drift_risk === 'high' && (
            <StatTile
              label="Schema Drift"
              value={`${'\u26A0\uFE0F'} HIGH`}
              valueColor="#fca5a5"
            />
          )}
        {report.incremental_skip_summary &&
          report.incremental_skip_summary.total_cases > 0 && (
            <StatTile
              label="Skipped Fresh"
              value={report.incremental_skip_summary.skipped_fresh}
              valueColor={
                report.incremental_skip_summary.skipped_fresh > 0 ? '#fbbf24' : '#fff'
              }
            />
          )}
        {report.incremental_skip_summary &&
          report.incremental_skip_summary.total_cases > 0 && (
            <StatTile
              label="Standardized"
              value={report.incremental_skip_summary.standardized_stale}
              valueColor="#86efac"
            />
          )}
      </div>
    </Card>
  );
};

export default PipelineRunReportBlock;
