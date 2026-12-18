import React from 'react';
import { Card, Table, Tag, Tooltip, Empty, Space, Typography, Alert, Descriptions } from 'antd';
import {
  CheckCircleOutlined,
  CloseCircleOutlined,
  LoadingOutlined,
  MinusOutlined,
  WarningOutlined,
  InfoCircleOutlined,
} from '@ant-design/icons';

/**
 * Pipeline Stage Map — shows the 11 canonical pipeline stages in order
 * with their current status. Before any run, all stages show — (pending).
 * During a run, stages update live. After a run, stages show final status.
 *
 * Spec: harness-console-ux-fixes/spec.md Task 11.
 * Updated 2026-08-14: added scenario_coverage_check stage (Stage 5.5,
 * between case_generator and validation) to match backend STAGE_ORDER.
 * Also added template_size_budget stage (Stage 7.6, runs after the main
 * pipeline loop, BLOCKING on over-budget tuples).
 * Also added per-stage "Key Outputs" contract — what DB fields / JSON
 * files this stage produces, so users know what to expect when resuming
 * from a specific stage (--from-stage).
 *
 * Mode-aware (cases-driven vs source-driven):
 *   - source-driven: all 11 stages run (incl. scenario_coverage_check +
 *     template_size_budget)
 *   - cases-driven: source_probe + runtime_census are skipped by the
 *     pipeline (--cases-only CLI flag). The UI shows a "will be skipped"
 *     hint before any run starts, and an Alert at the top explaining the
 *     difference between the two modes.
 */

const { Text } = Typography;

// Type of a stage output contract entry.
//   - db_field: writes a column on TestCaseEntity (or related) DB table
//   - json_file: writes a JSON artifact under notes/{project}/harness/
//   - in_memory: only kept in-memory (no persisted artifact)
type OutputKind = 'db_field' | 'json_file' | 'in_memory';

interface KeyOutput {
  /** Field name (DB column) or file name (JSON artifact). */
  name: string;
  kind: OutputKind;
  /** Short description of what this output contains / why it matters. */
  desc: string;
  /** Who consumes it downstream (Runtime? Next stage? Harness internal?). */
  consumer?: string;
}

// Canonical stage list (from pipeline_run_report.py STAGE_DEFINITIONS
// + run_pipeline.py STAGE_ORDER).
// `desc` is the short stage purpose shown as a tooltip on the Stage cell.
// `inMeaning` / `outMeaning` explain what the In/Out numbers measure for
// THIS specific stage — they differ per stage (e.g. source_probe output
// is "source elements discovered" while case_generator output is "test
// cases generated"). Surfacing this prevents the user from misreading a
// number like 562 (ontology entries) as 562 test cases.
// `keyOutputs` documents what this stage produces — when resuming from
// a specific stage (--from-stage), users can verify these outputs exist
// by checking the DB columns or JSON files listed here.
// Exported so the HarnessPrinciple page reuses the canonical stage list
// (names + descriptions) instead of duplicating it.
export const CANONICAL_STAGES: Array<{
  key: string;
  name: string;
  desc: string;
  inMeaning: string;
  outMeaning: string;
  keyOutputs: KeyOutput[];
}> = [
  {
    key: 'prerun_check',
    name: 'Pre-run Check',
    desc: 'Validate prerequisites (DB, backend, frontend services are reachable).',
    inMeaning: 'Always 0 — this stage only validates prerequisites, no items enter.',
    outMeaning: 'Always 0 — the stage returns ok/fail status only, no items are produced.',
    keyOutputs: [
      {
        name: 'prerun_checklist.json',
        kind: 'json_file',
        desc: 'Pass/fail status of env vars (HARNESS_LOGIN_USER, etc.), service health (backend + MCP + frontend), Playwright install.',
        consumer: 'harness internal — aborts pipeline before stage 1 if any check fails',
      },
    ],
  },
  {
    key: 'source_probe',
    name: 'Source Probe',
    desc: 'Scan source code for components, routes, forms, hooks.',
    inMeaning: 'Always 0 — the stage scans source code from scratch (no upstream stage feeds it).',
    outMeaning: 'Number of source elements discovered (components, routes, forms, hooks).',
    keyOutputs: [
      {
        name: 'static_probe_results.json',
        kind: 'json_file',
        desc: 'Source-code facts: framework prefix, package.json deps, route list, forms.',
        consumer: 'semantic_builder + semantic_finalize',
      },
      {
        name: 'nav_menu_inventory.json',
        kind: 'json_file',
        desc: 'Header/side menu structure (route → label → parent).',
        consumer: 'IntentResolver (DNA) — resolves menu_path → URL at runtime',
      },
      {
        name: 'element_registry.json',
        kind: 'json_file',
        desc: 'Per-page element catalog (forms, tables, modals, buttons).',
        consumer: 'case_generator + semantic_builder',
      },
      {
        name: 'triples.json',
        kind: 'json_file',
        desc: 'Ontology triples (subject-predicate-object) from business_flow_ontology.',
        consumer: 'semantic_builder',
      },
      // Spec Task 8 — entity_classification.json is the 4-layer entity
      // classification verdict (business vs technical) emitted by Stage 1.5
      // after source_probe scans the entities. Listed here because the
      // upstream scan happens in source_probe; the actual classification
      // runs in the dedicated Stage 1.5 below.
      {
        name: 'entity_classification.json',
        kind: 'json_file',
        desc: '4-layer entity classification results — business vs technical.',
        consumer: 'entity_classification (Stage 1.5) + semantic_builder (filters out technical entities)',
      },
    ],
  },
  {
    key: 'entity_classification',
    name: 'Entity Classification',
    desc: 'Stage 1.5 — apply the 4-layer classification standard (heuristic → LLM → project override → persistent cache) and filter technical entities out before ontology construction.',
    inMeaning: 'Number of entities discovered by source_probe (input from upstream).',
    outMeaning: 'Number of business entities that pass classification and are forwarded to semantic_builder (technical entities are filtered out).',
    keyOutputs: [
      {
        name: 'entity_classification.json',
        kind: 'json_file',
        desc: '4-layer entity classification results — business vs technical. One entry per scanned entity with verdict + reasoning + layer that decided (heuristic / llm / override / cache).',
        consumer: 'semantic_builder (filters out technical entities) + Harness Console Outcome Card (Business/Technical/Gray Zone counts)',
      },
    ],
  },
  {
    key: 'cq_quality_assurance',
    name: 'CQ Quality Assurance',
    desc: 'Stage 1.6 — build ontology_rebuilt.json (entity→page mapping) then run CQ 3-phase validation (R1-R8) + LLM Reference augmentation (when coverage gaps exist) + emit cq_quality_report.json with 4 core KPIs (coverage / executable_rate / pass_rate / answer_rate).',
    inMeaning: 'Number of business entities from Stage 1.5 (input for CQ generation).',
    outMeaning: 'Number of CQs in the inventory after R1-R8 validation (compliant competency questions ready for coverage mapping).',
    keyOutputs: [
      {
        name: 'ontology_rebuilt.json',
        kind: 'json_file',
        desc: 'Rebuilt ontology with entity→page mapping (from routes.config.tsx + business_flows_raw.json). Consumed by cq_generator._check_coverage() to compute the coverage KPI — without this file coverage defaults to 0.0.',
        consumer: 'cq_generator (coverage KPI) + cq_to_scenario_mapper (entity→page lookup)',
      },
      {
        name: 'cq_inventory.json',
        kind: 'json_file',
        desc: 'CQs that passed R1-R8 validation (competency questions ready for case generation).',
        consumer: 'case_generator (DomainCQ) + cq_to_scenario_mapper',
      },
      {
        name: 'cq_rejected.json',
        kind: 'json_file',
        desc: 'CQs rejected by R1-R5 quality gate (semantic duplicate, no verb, no noun, too short/long, non-executable).',
        consumer: 'Audit trail (Harness Console)',
      },
      {
        name: 'cq_coverage_gaps.json',
        kind: 'json_file',
        desc: 'Coverage gap report — entity_gaps (no CQ covers entity) + crud_gaps (missing CRUD actions) + page_gaps (no CQ targets page).',
        consumer: 'cq_llm_augment (Reference — gap-filling) + Dashboard',
      },
      {
        name: 'cq_quality_report.json',
        kind: 'json_file',
        desc: 'CQ quality KPI report — 4 core indicators: coverage / executable_rate / pass_rate / answer_rate. pass_rate / answer_rate are "pending" until the first batch run completes.',
        consumer: 'Dashboard / Harness Console Outcome Card (CQ Quality Report Collapse panel)',
      },
    ],
  },
  {
    key: 'runtime_census',
    name: 'Runtime Census',
    desc: 'Open app in browser, catalog DOM test points per page.',
    inMeaning: 'Always 0 — the stage launches the app and catalogs the DOM from scratch.',
    outMeaning: 'Number of unique pages cataloged in the runtime DOM census.',
    keyOutputs: [
      {
        name: 'runtime_dom_inventory.json',
        kind: 'json_file',
        desc: 'Live DOM census: per-page form/table/modal/button counts, CSS prefix evidence.',
        consumer: 'semantic_finalize (validates snapshot against live DOM)',
      },
      {
        name: 'test_points.json',
        kind: 'json_file',
        desc: 'P1/P2/P3/P4 test points per page (used to seed case_generator).',
        consumer: 'case_generator + quality_gate (validates cases cover ≥1 test_point per page)',
      },
    ],
  },
  {
    key: 'semantic_builder',
    name: 'Semantic Builder',
    desc: 'Build ontology from source_probe + runtime_census data.',
    inMeaning: 'Always 0 — the stage synthesizes ontology from upstream outputs (combined, not piped).',
    outMeaning: 'Number of ontology entries (intents) built from source + runtime data.',
    keyOutputs: [
      {
        name: 'semantic_layer_bundle/intent_hints.json',
        kind: 'json_file',
        desc: 'Per-page element intent_hints (action+label+target_type+context).',
        consumer: 'case_generator + standardize (LLM) + IntentHintLoader (runtime)',
      },
      {
        name: 'business_rules.json',
        kind: 'json_file',
        desc: 'Verify rules (operator + expected + field).',
        consumer: 'verify_runtime.py.tpl (runtime verify engine)',
      },
      {
        name: 'operation_registry.json',
        kind: 'json_file',
        desc: 'Action → executor template dispatch map.',
        consumer: 'runtime — templates/{action}_template.py.tpl dispatches by intent_hint.action',
      },
      {
        name: 'constraint_registry.json',
        kind: 'json_file',
        desc: 'Preconditions (e.g. row must exist before delete).',
        consumer: 'StepValidator.cs (runtime C# backend)',
      },
      {
        name: 'roles_config.json',
        kind: 'json_file',
        desc: 'Role-based access control matrix (which role can run which case).',
        consumer: 'harness internal',
      },
    ],
  },
  {
    key: 'semantic_finalize',
    name: 'Semantic Finalize',
    desc: 'Finalize ontology.yaml + intent_hints.json per page.',
    inMeaning: 'Number of total pages from runtime_census that need finalization.',
    outMeaning: 'Number of pages fully finalized (intent_hints.json + element aliases complete).',
    keyOutputs: [
      {
        name: 'snapshot.json',
        kind: 'json_file',
        desc: 'Finalized semantic_snapshot: css_prefix, table/modal/form container selectors.',
        consumer: 'CRITICAL — runtime config_loader.get_semantic_snapshot() reads this. Executors + audit_dom + collect_heal_signal all depend on it.',
      },
      {
        name: 'semantic_layer_manifest.json',
        kind: 'json_file',
        desc: 'Manifest of all semantic layer artifacts (file → consumer → status).',
        consumer: 'consistency_audit + harness internal',
      },
      {
        name: 'template_extensions/manifest.json',
        kind: 'json_file',
        desc: 'Project template extensions (new action builders needed).',
        consumer: 'executor_extender (import_postprocess stage)',
      },
    ],
  },
  {
    key: 'case_generator',
    name: 'Case Generator',
    desc: 'Generate test cases from ontology (P1/P2/P3/P4 patterns per entity/flow).',
    inMeaning: 'Always 0 — the stage generates cases from ontology (per-entity/flow pattern expansion).',
    outMeaning: 'Number of test cases generated (variants per entity/flow — can exceed ontology entries).',
    keyOutputs: [
      {
        name: 'generated_cases_v2.json',
        kind: 'json_file',
        desc: 'Test cases with steps + intent_hint per step. Primary output — downstream stages consume this.',
        consumer: 'scenario_coverage_check + validation + import_postprocess',
      },
      {
        name: 'search_inventory.json',
        kind: 'json_file',
        desc: 'Per-page search input selectors.',
        consumer: 'verify_runtime.py.tpl (search-aware verify)',
      },
      {
        name: 'supervision_report.json',
        kind: 'json_file',
        desc: 'Supervision gate pass/fail (cases with < 3 steps rejected).',
        consumer: 'harness internal',
      },
      {
        name: 'dna_handshake_report.json',
        kind: 'json_file',
        desc: 'Element DNA handshake (locator strategy per element).',
        consumer: 'executor runtime',
      },
      // ── CQ (Competency Question) quality-assurance outputs ──
      // Produced by the CQ quality gate that runs inside case_generator
      // (R1-R8 validation + supervision gate + coverage reporter). These
      // 8 JSON artifacts feed the Dashboard KPIs and the LLM Review /
      // Feedback loops. See spec: cq-quality-assurance-and-supervision-gate.
      {
        name: 'cq_inventory.json',
        kind: 'json_file',
        desc: 'CQ inventory after the R1-R8 quality gate — compliant competency questions ready for coverage mapping.',
        consumer: 'cq_coverage_reporter (matches CQs against generated cases)',
      },
      {
        name: 'cq_rejected.json',
        kind: 'json_file',
        desc: 'CQs rejected by the R1-R8 quality gate — one entry per rejected CQ with failure reason + rule id.',
        consumer: 'harness internal + Dashboard (CQ Rejected KPI)',
      },
      {
        name: 'cq_quality_report.json',
        kind: 'json_file',
        desc: 'CQ quality KPI report — 4 core indicators: coverage / executable_rate / pass_rate / answer_rate.',
        consumer: 'Dashboard / home page KPI display',
      },
      {
        name: 'cq_coverage_report.json',
        kind: 'json_file',
        desc: 'Per-domain CQ coverage matrix — which CQs are covered by ≥1 generated case, plus zero-coverage gaps.',
        consumer: 'cq_to_scenario_mapper + Dashboard (CQ Covered KPI)',
      },
      {
        name: 'cq_coverage_gaps.json',
        kind: 'json_file',
        desc: 'Zero-coverage CQ gaps fed to the LLM Reference augmentation loop (synthesizes missing-coverage case stubs).',
        consumer: 'cq_llm_augment (LLM Reference gap-filling)',
      },
      {
        name: 'cq_rejected_cases.json',
        kind: 'json_file',
        desc: 'CQ cases rejected by the supervision gate (steps < 3, missing preconditions, etc.) — one entry per rejected case with reason.',
        consumer: 'harness internal + Dashboard (CQ Rejected cases KPI)',
      },
      {
        name: 'cq_review_suggestions.json',
        kind: 'json_file',
        desc: 'LLM Review suggestions — proposed rewrites / fixes for CQ cases flagged by the semantic auditor.',
        consumer: 'LLM Review feedback loop (human-in-the-loop curation)',
      },
      {
        name: 'cq_mapping_suggestions.json',
        kind: 'json_file',
        desc: 'LLM Feedback mapping suggestions — proposed CQ→case re-mapping for cases that drifted from their seed CQ.',
        consumer: 'LLM Feedback loop (cq_to_scenario_mapper refinement)',
      },
    ],
  },
  {
    key: 'supervision_gate',
    name: 'Supervision Gate',
    desc: 'Stage 5b.6 — supervision gate inside case_generator that rejects low-quality cases (steps < 3, missing preconditions, etc.) before they propagate downstream.',
    inMeaning: 'Number of cases produced by case_generator (input from upstream sub-stages).',
    outMeaning: 'Number of cases that pass the supervision gate and continue to scenario_coverage_check.',
    keyOutputs: [
      {
        name: 'cq_rejected_cases.json',
        kind: 'json_file',
        desc: 'CQ cases rejected by supervision gate.',
        consumer: 'harness internal + Dashboard (CQ Rejected cases KPI) + Harness Console Outcome Card',
      },
    ],
  },
  {
    key: 'scenario_coverage_check',
    name: 'Scenario Coverage Check',
    desc: 'Scan 8 LLM-fallback scenarios, synthesize CoverageCheck probe cases for missing scenarios.',
    inMeaning: 'Number of cases from case_generator (input from upstream).',
    outMeaning: 'Number of cases after appending synthesized CoverageCheck probes (input + synthesized).',
    keyOutputs: [
      {
        name: 'scenario_coverage_report.json',
        kind: 'json_file',
        desc: '8-scenario coverage matrix + list of synthesized gap-filling cases.',
        consumer: 'harness internal + UI CoverageCheck badge',
      },
      {
        name: 'generated_cases_v2.json (appended)',
        kind: 'json_file',
        desc: '5 CoverageCheck probe cases appended (one per missing scenario). Each step has llm_fallback_eligible=true.',
        consumer: 'validation + import_postprocess',
      },
      {
        name: 'is_coverage_check (case flag)',
        kind: 'in_memory',
        desc: 'Case-level flag set on synthesized cases — causes quality_gate + audit to skip structural checks (1-5) and only run menu_path validation.',
        consumer: 'case_quality_gate.py + case_semantic_auditor.py',
      },
    ],
  },
  {
    key: 'validation',
    name: 'Validation',
    desc: 'Dry-run cases, classify failures (A-E).',
    inMeaning: 'Number of cases to dry-run (input from case_generator + scenario_coverage_check output).',
    outMeaning: 'Number of cases that passed the dry-run validation.',
    keyOutputs: [
      {
        name: 'case_semantic_audit.json',
        kind: 'json_file',
        desc: 'Per-case audit: verb_matches_intent, has_intent_hint, page_in_registry.',
        consumer: 'harness internal',
      },
      {
        name: 'dry_run_report.json',
        kind: 'json_file',
        desc: 'Per-case dry-run result (passed/failed + reason).',
        consumer: 'precheck stage (filters out failed cases)',
      },
      {
        name: 'rejected_cases.json',
        kind: 'json_file',
        desc: 'Cases rejected at this stage (with reason).',
        consumer: 'harness internal',
      },
    ],
  },
  {
    key: 'precheck',
    name: 'Pre-check',
    desc: 'Final validation before DB import.',
    inMeaning: 'Number of cases to precheck before DB import (input from validation output).',
    outMeaning: 'Number of cases that passed precheck (imported normally; includes skipped ones).',
    keyOutputs: [
      {
        name: 'precheck_results.json',
        kind: 'json_file',
        desc: 'Per-case precheck verdict (passed/failed/skipped/not_run + failed_step + reason).',
        consumer: 'import_postprocess (case_importer stamps PrecheckResult + RunStatus=Blocked for failed)',
      },
    ],
  },
  {
    key: 'import_postprocess',
    name: 'Import & Post-process',
    desc: 'Import cases to DB (TestCaseEntity table), post-process.',
    inMeaning: 'Number of cases to import to DB (input from precheck output).',
    outMeaning: 'Number of cases actually inserted + updated in TestCaseEntity table.',
    keyOutputs: [
      {
        name: 'TestCaseEntity.IntentHints',
        kind: 'db_field',
        desc: 'CRITICAL — JSON array of per-step IntentHint (action + target + llm_fallback_eligible). Read by IntentHintLoader at runtime when IntentHintSource=db.',
        consumer: 'IntentHintLoader.ApplyDbIntentHintsAsync (runtime, Run From Start + Run Standard)',
      },
      {
        name: 'TestCaseEntity.IntentHintObtainedAt',
        kind: 'db_field',
        desc: 'Timestamp when IntentHints was populated (harness run time). Used to detect stale intent_hint data.',
        consumer: 'UI (TestCaseDetail page) + IntentHintLoader freshness check',
      },
      {
        name: 'TestCaseEntity.LlmFallbackEligible',
        kind: 'db_field',
        desc: 'CRITICAL — Case-level aggregate (ANY step true). When True, IntentDirect failure on this case may invoke LLM fallback (subject to RPM quota). When False, IntentDirect failure goes directly to diagnostic SOP without LLM.',
        consumer: 'OrchestratorStepExecutor (runtime LLM fallback trigger)',
      },
      {
        name: 'TestCaseEntity.PrecheckResult',
        kind: 'db_field',
        desc: "Per-case precheck verdict ('passed' / 'failed' / 'skipped' / 'not_run').",
        consumer: 'UI (Library page badge)',
      },
      {
        name: 'TestCaseEntity.PrecheckFailedStep',
        kind: 'db_field',
        desc: 'Step number where precheck failed (NULL if passed).',
        consumer: 'UI (TestCaseDetail precheck panel)',
      },
      {
        name: 'TestCaseEntity.PrecheckFailedReason',
        kind: 'db_field',
        desc: 'Reason text for precheck failure.',
        consumer: 'UI (TestCaseDetail precheck panel)',
      },
      {
        name: 'TestCaseEntity.RunStatus',
        kind: 'db_field',
        desc: 'Blocked (6) when precheck failed — AutoJob skips Blocked cases. NoRun (0) otherwise.',
        consumer: 'AutoJob scheduler + UI (case status)',
      },
      {
        name: 'case_import_report.json',
        kind: 'json_file',
        desc: 'Per-case import result (inserted/updated/skipped/error).',
        consumer: 'harness internal + UI (PipelineRunReportModal)',
      },
      {
        name: 'pre_sediment_report.json',
        kind: 'json_file',
        desc: 'FastPath pre-sediment: known step patterns → CapabilityLearned table.',
        consumer: 'CapabilityLearnedBLL (runtime FastPath)',
      },
    ],
  },
  {
    key: 'template_size_budget',
    name: 'Template Size Budget',
    desc: 'Audit per-tuple script size against MCP script_size_manifest_<project>.json. Stays after pipeline completes (Stage 7.6).',
    inMeaning: 'Number of (context, action, target_type) tuples emitted by MCP executor (script_size_manifest).',
    outMeaning: 'Number of tuples within size budget (failed tuples over budget are reported, not dropped).',
    keyOutputs: [
      {
        name: 'script_size_manifest_<project>.json',
        kind: 'json_file',
        desc: 'MCP-emitted per-tuple script size (bytes). Single source of truth — harness does NOT replicate AST slicing.',
        consumer: 'template_size_budget_auditor (reads this to detect over-budget tuples)',
      },
      {
        name: 'pipeline_run_report.json (template_size_budget stage entry)',
        kind: 'json_file',
        desc: 'Stage 7.6 entry in pipeline_run_report — status="failed" + impact="N unique tuple(s) over budget" when any tuple exceeds budget. BLOCKING (exit code 1).',
        consumer: 'harness internal + UI (PipelineRunReportModal)',
      },
    ],
  },
];

// Stages skipped in cases-driven mode (--cases-only CLI flag in run_pipeline.py).
// Spec Task 8 — entity_classification + cq_quality_assurance are source-driven
// (they depend on source_probe's entity scan), so they are also skipped in
// cases-driven mode. supervision_gate runs as a sub-stage of case_generator
// and is NOT skipped (case_generator runs in both modes).
// Exported so the HarnessPrinciple page can reuse the same skip set for
// its stage-difference comparison table (single source of truth — no copy).
export const CASES_DRIVEN_SKIP_STAGES = new Set([
  'source_probe',
  'entity_classification',
  'cq_quality_assurance',
  'runtime_census',
]);

export interface PipelineStageRow {
  key: string;
  name: string;
  // 'partial' = stage ran but some cases were dropped (e.g. dry_run failures).
  // Distinct from 'failed' (stage crashed) and 'success' (all cases passed).
  status: 'success' | 'failed' | 'partial' | 'skipped' | 'running' | 'pending';
  inputCount?: number;
  outputCount?: number;
  droppedCount?: number;
  duration?: string;
  skipReason?: string;
}

interface PipelineStageMapProps {
  stages?: PipelineStageRow[];
  loading?: boolean;
  /** Current pipeline mode. When 'cases-driven', source_probe +
   * runtime_census are expected to be skipped — the UI shows a "will be
   * skipped" hint before any run starts. */
  mode?: 'source-driven' | 'cases-driven' | null;
  /** Cross-stage deduped dropped-case count (2026-09-02). The per-stage
   * Dropped column SUMS entries, so a case dropped in both
   * whole_case_validation and import_postprocess counts twice there.
   * uniqueDroppedCount counts each case once; droppedEntriesCount is the
   * raw entry sum shown for comparison. Only rendered when BOTH are
   * provided and at least one dropped entry exists. */
  uniqueDroppedCount?: number;
  /** Raw sum of per-stage dropped entries (denominator of the summary). */
  droppedEntriesCount?: number;
}

const STATUS_ICON: Record<string, React.ReactNode> = {
  success: <CheckCircleOutlined style={{ color: '#52c41a' }} />,
  failed: <CloseCircleOutlined style={{ color: '#ff4d4f' }} />,
  // partial = warning (stage completed but some cases dropped)
  partial: <WarningOutlined style={{ color: '#faad14' }} />,
  skipped: <MinusOutlined style={{ color: '#bfbfbf' }} />,
  running: <LoadingOutlined style={{ color: '#1890ff' }} />,
  pending: <MinusOutlined style={{ color: '#d9d9d9' }} />,
};

const STATUS_TAG_COLOR: Record<string, string> = {
  success: 'success',
  failed: 'error',
  partial: 'warning',
  skipped: 'default',
  running: 'processing',
  pending: 'default',
};

export const PipelineStageMap: React.FC<PipelineStageMapProps> = ({
  stages,
  loading,
  mode,
  uniqueDroppedCount,
  droppedEntriesCount,
}) => {
  const hasRunData = stages && stages.length > 0;

  // P-StageComplete: ALWAYS show all 11 canonical stages.
  // If backend returned fewer stages (e.g. only 6), pad with "skipped"
  // entries and explain why (not run in this mode / not reached / upstream
  // failed). This ensures the stage map is consistent across runs.
  const buildRows = (): PipelineStageRow[] => {
    if (!hasRunData) {
      // No run data — show all 11 as pending (or skipped in cases-driven mode)
      return CANONICAL_STAGES.map((s) => ({
        key: s.key,
        name: s.name,
        status:
          mode === 'cases-driven' && CASES_DRIVEN_SKIP_STAGES.has(s.key)
            ? ('skipped' as const)
            : ('pending' as const),
        skipReason:
          mode === 'cases-driven' && CASES_DRIVEN_SKIP_STAGES.has(s.key)
            ? 'Will be skipped — cases-driven mode reads cases from DB Library instead of scanning source code.'
            : undefined,
      }));
    }

    // Has run data — merge backend stages into canonical 11-stage list.
    // Backend may return only stages that ran (e.g. 6 in cases-driven mode).
    // Missing stages are marked "skipped" with a reason.
    const rows: PipelineStageRow[] = [];

    for (const canonical of CANONICAL_STAGES) {
      const backendStage = stages!.find((s) => s.key === canonical.key);
      if (backendStage) {
        // Backend returned this stage — use its data.
        rows.push(backendStage);
      } else {
        // Backend didn't return this stage — mark as skipped + explain why.
        let skipReason: string;
        if (mode === 'cases-driven' && CASES_DRIVEN_SKIP_STAGES.has(canonical.key)) {
          skipReason = '本次不涉及 — cases-driven 模式跳过此阶段（从 DB 读取 case，不扫描源码）/ Skipped — cases-driven mode reads cases from DB.';
        } else {
          // Check if an upstream stage failed — if so, downstream stages
          // were never reached.
          const upstreamFailed = rows.some(
            (r) => r.status === 'failed' || r.status === 'partial'
          );
          if (upstreamFailed) {
            skipReason = '本次不涉及 — 上游阶段失败，此阶段未执行 / Skipped — upstream stage failed, this stage was not reached.';
          } else {
            skipReason = '本次不涉及 — 后端未返回此阶段数据 / Skipped — backend did not return data for this stage.';
          }
        }
        rows.push({
          key: canonical.key,
          name: canonical.name,
          status: 'skipped',
          skipReason,
        });
      }
    }

    return rows;
  };

  const rows = buildRows();

  // Merge canonical descriptions + per-stage In/Out meanings.
  // `inMeaning` / `outMeaning` are surfaced as per-cell tooltips on the
  // In/Out columns so the user can hover any number and see exactly what
  // it measures for THAT stage (e.g. 562 in semantic_builder Out means
  // "562 ontology entries", NOT 562 test cases).
  const rowsWithDesc = rows.map((r) => {
    const canonical = CANONICAL_STAGES.find((s) => s.key === r.key);
    return {
      ...r,
      desc: canonical?.desc || '',
      inMeaning: canonical?.inMeaning || 'Items entering this stage.',
      outMeaning: canonical?.outMeaning || 'Items leaving this stage successfully.',
    };
  });

  // Reusable column-header tooltip icon. Keeps the column title compact
  // while still providing hover documentation.
  const HeaderWithTip: React.FC<{ label: string; tip: string }> = ({ label, tip }) => (
    <Space size={4}>
      <span>{label}</span>
      <Tooltip title={tip}>
        <InfoCircleOutlined style={{ fontSize: 11, color: '#8c8c8c' }} />
      </Tooltip>
    </Space>
  );

  const columns = [
    {
      title: '#',
      width: 40,
      render: (_: any, __: any, idx: number) => (
        <Text type="secondary">{idx + 1}</Text>
      ),
    },
    {
      title: 'Stage',
      dataIndex: 'name',
      key: 'name',
      width: 160,
      render: (name: string, row: PipelineStageRow) => (
        <Tooltip title={(row as any).desc || name}>
          <Text strong={row.status === 'running'}>{name}</Text>
        </Tooltip>
      ),
    },
    {
      title: (
        <HeaderWithTip
          label="Status"
          tip="success = stage completed without errors. partial = stage ran but some items were dropped (e.g. dry_run failures). failed = stage crashed. skipped = stage was skipped (--skip flag or cases-driven mode). running = stage currently executing. pending = stage not yet started."
        />
      ),
      dataIndex: 'status',
      key: 'status',
      width: 110,
      render: (status: string, row: PipelineStageRow) => (
        <Tooltip title={row.skipReason}>
          <Space size={4}>
            {STATUS_ICON[status]}
            <Tag color={STATUS_TAG_COLOR[status] || 'default'}>
              {status}
            </Tag>
          </Space>
        </Tooltip>
      ),
    },
    {
      title: (
        <HeaderWithTip
          label="Reason"
          tip="当 status=skipped 时，显示跳过原因（cases-driven 模式 / 上游失败 / 后端未返回）。"
        />
      ),
      dataIndex: 'skipReason',
      key: 'skipReason',
      width: 200,
      render: (reason?: string) =>
        reason ? (
          <Text type="secondary" style={{ fontSize: 11 }}>
            {reason}
          </Text>
        ) : (
          <Text type="secondary" style={{ fontSize: 11 }}>
            —
          </Text>
        ),
    },
    {
      title: (
        <HeaderWithTip
          label="In"
          tip="Items entering this stage. The meaning depends on the stage — hover any number in this column to see what it measures for THAT stage. Stages like source_probe / runtime_census / case_generator show 0 because they start from scratch (no upstream stage feeds them items)."
        />
      ),
      dataIndex: 'inputCount',
      key: 'inputCount',
      width: 60,
      render: (v: number | undefined, row: PipelineStageRow) => {
        const meaning = (row as any).inMeaning as string | undefined;
        const display = v !== undefined ? v : '—';
        return meaning ? (
          <Tooltip title={meaning}>
            <span style={{ cursor: 'help' }}>{display}</span>
          </Tooltip>
        ) : (
          <span>{display}</span>
        );
      },
    },
    {
      title: (
        <HeaderWithTip
          label="Out"
          tip="Items leaving this stage successfully. The meaning depends on the stage — hover any number in this column to see what it measures for THAT stage. For example: source_probe Out = source elements discovered; semantic_builder Out = ontology entries built; case_generator Out = test cases generated; import_postprocess Out = rows inserted into the TestCaseEntity DB table."
        />
      ),
      dataIndex: 'outputCount',
      key: 'outputCount',
      width: 60,
      render: (v: number | undefined, row: PipelineStageRow) => {
        const meaning = (row as any).outMeaning as string | undefined;
        const display = v !== undefined ? v : '—';
        return meaning ? (
          <Tooltip title={meaning}>
            <span style={{ cursor: 'help' }}>{display}</span>
          </Tooltip>
        ) : (
          <span>{display}</span>
        );
      },
    },
    {
      title: (
        <HeaderWithTip
          label="Dropped"
          tip="Items that entered the stage but were discarded (did not propagate to the next stage). Common reasons: dry_run_failed (script error during validation), pre_import:dry_run_failed, page_name not in intent_hints. A non-zero value here means some cases were silently lost — click 'View Details' on the stage below to see per-case drop reasons."
        />
      ),
      dataIndex: 'droppedCount',
      key: 'droppedCount',
      width: 70,
      render: (v?: number) => (v !== undefined && v > 0 ? <Text type="danger">{v}</Text> : v || 0),
    },
    {
      title: (
        <HeaderWithTip
          label="Exec Time"
          tip="Wall-clock duration of the stage. Stages like runtime_census (66s) and case_generator (627s) take minutes because they drive a real browser / iterate over all ontology entries. Stages like semantic_finalize (502ms) are fast in-memory operations."
        />
      ),
      dataIndex: 'duration',
      key: 'duration',
      width: 90,
      render: (v?: string) =>
        v ? (
          <Text code style={{ fontSize: 11 }}>
            {v}
          </Text>
        ) : (
          '—'
        ),
    },
  ];

  return (
    <Card
      title="Pipeline Stage Map"
      size="small"
      loading={loading}
      style={{ marginBottom: 16 }}
    >
      {/* Mode comparison alert — explains the difference between
          source-driven and cases-driven modes. Only shown when a mode
          is selected and no run has started yet (after run starts, the
          stage statuses themselves communicate the skip). */}
      {!hasRunData && mode === 'cases-driven' && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message="Cases-Driven mode — 10 of 14 stages will run"
          description={
            <div style={{ fontSize: 12, lineHeight: 1.6 }}>
              <Text strong>Source Probe</Text>, <Text strong>Entity Classification</Text>,{' '}
              <Text strong>CQ Quality Assurance</Text>, and <Text strong>Runtime Census</Text> will be
              skipped because cases-driven mode reads test cases from the DB Library
              instead of scanning source code. The remaining 10 stages
              (Semantic Builder → Template Size Budget) run as normal.
              <br />
              <Text type="secondary">
                Comparison: source-driven runs all 14 stages (incl. source
                code scan + entity classification + CQ quality assurance +
                runtime DOM census) to generate cases from scratch.
                Cases-driven reuses existing DB cases and skips the
                source/entity/CQ/runtime stages.
              </Text>
            </div>
          }
        />
      )}
      {!hasRunData && mode === 'source-driven' && (
        <Alert
          type="success"
          showIcon
          style={{ marginBottom: 12 }}
          message="Source-Driven mode — all 14 stages will run"
          description={
            <div style={{ fontSize: 12, lineHeight: 1.6 }}>
              The pipeline will scan source code, classify entities, run CQ
              quality assurance, perform a runtime DOM census, build ontology,
              generate cases, validate scenario coverage, dry-run, precheck,
              import to DB, and audit template size budget.
              <br />
              <Text type="secondary">
                Comparison: cases-driven mode skips Source Probe +
                Entity Classification + CQ Quality Assurance + Runtime Census
                (10 of 14 stages) and reads cases from the DB Library instead
                of generating from source.
              </Text>
            </div>
          }
        />
      )}
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 8 }}
        message={
          <Text style={{ fontSize: 12 }}>
            Click the <Text strong>+</Text> icon on any stage row to see its{' '}
            <Text strong>Key Outputs contract</Text> — the DB fields and JSON
            files this stage produces. Use this to verify expected outputs exist
            before resuming the pipeline from a specific stage
            (<Text code>--from-stage {`<stage>`}</Text>).
          </Text>
        }
      />
      {/* Cross-stage dropped-case dedup summary (2026-09-02). The Dropped
          column sums per-stage entries, which double-counts a case dropped
          in multiple stages (e.g. whole_case_validation threshold_gate AND
          import_postprocess pre_import). Show the unique case total next
          to the raw entry count so 168 entries reads as 61 lost cases. */}
      {uniqueDroppedCount !== undefined &&
        droppedEntriesCount !== undefined &&
        droppedEntriesCount > 0 && (
          <div style={{ marginBottom: 8, fontSize: 12 }}>
            <Tooltip title="The same case can be recorded as dropped in multiple stages (e.g. whole_case_validation AND import_postprocess). Entries = sum of all per-stage dropped records; unique = the same case counted once across stages.">
              <WarningOutlined style={{ color: '#faad14', marginRight: 4 }} />
            </Tooltip>
            <Text type="danger" strong>
              Dropped (unique): {uniqueDroppedCount}
            </Text>
            <Text type="secondary"> / entries: {droppedEntriesCount}</Text>
          </div>
        )}
      <Table
        dataSource={rowsWithDesc}
        columns={columns}
        pagination={false}
        size="small"
        rowKey="key"
        locale={{
          emptyText: <Empty description="No pipeline run yet — stages will appear here." />,
        }}
        expandable={{
          // Each stage row expands to show its "Key Outputs" contract —
          // the DB fields / JSON files this stage produces. Click the
          // expand icon (+) on the left of any row to see what outputs
          // to expect. This helps when resuming from a specific stage
          // (--from-stage): users can verify the expected outputs exist
          // before resuming.
          //
          // Why this matters: when you resume the pipeline from a specific
          // stage (e.g. --from-stage validation), the upstream stages are
          // REUSED — their outputs must already exist in DB / on disk.
          // The Key Outputs panel lets you verify those outputs exist
          // (e.g. check TestCaseEntity.IntentHints column for
          // import_postprocess, or check notes/{project}/harness/snapshot.json
          // for semantic_finalize) before resuming.
          expandedRowRender: (record: PipelineStageRow) => {
            const canonical = CANONICAL_STAGES.find((s) => s.key === record.key);
            const outputs = canonical?.keyOutputs ?? [];
            if (outputs.length === 0) {
              return <Text type="secondary">No key outputs documented for this stage.</Text>;
            }
            return (
              <Descriptions
                size="small"
                column={1}
                bordered
                labelStyle={{ width: 220, fontSize: 12 }}
                contentStyle={{ fontSize: 12 }}
              >
                {outputs.map((out) => (
                  <Descriptions.Item
                    key={out.name}
                    label={
                      <Space size={4} wrap>
                        <Tag
                          color={
                            out.kind === 'db_field'
                              ? 'blue'
                              : out.kind === 'json_file'
                                ? 'orange'
                                : 'default'
                          }
                          style={{ fontSize: 11 }}
                        >
                          {out.kind === 'db_field'
                            ? 'DB field'
                            : out.kind === 'json_file'
                              ? 'JSON file'
                              : 'in-memory'}
                        </Tag>
                        <Text code style={{ fontSize: 11 }}>
                          {out.name}
                        </Text>
                      </Space>
                    }
                  >
                    <div>
                      <Text style={{ fontSize: 12 }}>{out.desc}</Text>
                      {out.consumer && (
                        <div style={{ marginTop: 4 }}>
                          <Text type="secondary" style={{ fontSize: 11 }}>
                            Consumer: {out.consumer}
                          </Text>
                        </div>
                      )}
                    </div>
                  </Descriptions.Item>
                ))}
              </Descriptions>
            );
          },
          rowExpandable: (record: PipelineStageRow) => {
            const canonical = CANONICAL_STAGES.find((s) => s.key === record.key);
            return (canonical?.keyOutputs?.length ?? 0) > 0;
          },
        }}
      />
    </Card>
  );
};
