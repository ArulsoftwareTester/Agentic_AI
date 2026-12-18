import axios from 'axios';

/**
 * Project Overview API (Phase P5, spec
 * add-journey-e2e-cases-project-overview-verdict-taxonomy).
 * Served by MCP server on port 8002 at /api2/project-overview.
 *
 * Loads the packaged notes/{project}/harness/project_overview.json produced
 * by scripts/semantic_harness/_95_project_overview/packager.py. The endpoint
 * is read-only and unauthenticated (same pattern as /api2/helper-manifest),
 * so we use a plain axios instance pointed at the MCP server — NOT the
 * backend's auth-aware axiosInstance.
 *
 * report_found=false means the package was never generated: the UI must show
 * the empty state ("无数据 / no data") and never fabricate content.
 */

const MCP_BASE_URL =
  (import.meta.env.VITE_MCP_BASE_URL as string | undefined) || 'http://localhost:8002';

const mcpAxios = axios.create({
  baseURL: MCP_BASE_URL,
  timeout: 30000,
});

/** One source-artifact reference recorded by the packager (traceability). */
export interface OverviewSourceRef {
  path: string;
  found: boolean;
}

/** Probe evidence attached to a permission-matrix cell. */
export interface OverviewEvidence {
  artifact: string;
  timestamp: string;
  notes?: string | null;
}

/** Block 1 entry: one page + the test account's write capability on it. */
export interface PageInventoryEntry {
  page: string;
  menu_label?: string | null;
  element_count: number;
  write_capability: string;
  writable: boolean;
  evidence_artifact?: string | null;
  census?: {
    probed?: number | null;
    visible_ratio?: number | null;
    unreliable?: boolean | null;
  } | null;
}

/** Block 1: page inventory with writability. */
export interface PageInventoryBlock {
  found: boolean;
  total_pages: number;
  writable_page_count: number;
  pages: PageInventoryEntry[];
}

/** Block 2 cell: page-level capability (v1 matrix). */
export interface PageCapabilityCell {
  page: string;
  capability: string;
  evidence?: OverviewEvidence | null;
}

/** Block 2 cell: role × page capability (v2 matrix). */
export interface RoleCapabilityCell {
  role: string;
  page: string;
  capability: string;
  evidence?: OverviewEvidence | null;
  pending_confirmation?: boolean;
}

/** Block 2 entry: write action waiting for role forensics. */
export interface NeedsRoleEvidenceEntry {
  page: string;
  action?: string | null;
  reason: string;
  first_seen?: string | null;
  last_seen?: string | null;
}

/** Block 2: role × page permission matrix (echo of the config seed). */
export interface PermissionMatrixBlock {
  found: boolean;
  source_path?: string;
  version?: string | null;
  generated_at?: string | null;
  accounts?: Record<string, string>;
  pages: PageCapabilityCell[];
  role_capabilities: RoleCapabilityCell[];
  needs_role_evidence: NeedsRoleEvidenceEntry[];
  notes?: string | null;
}

/** Block 3: scenario coverage map per page. */
export interface CoverageMapBlock {
  found: boolean;
  source_cases?: string | null;
  total_cases: number;
  unmapped_case_count: number;
  covered_pages: { page: string; case_count: number; scenario_ids: string[] }[];
  uncovered_pages: {
    page: string;
    permission_blocked: boolean;
    reason?: string | null;
  }[];
  missing_scenarios: string[];
}

/** Block 4: verdict pass-rate breakdown (functional-only headline). */
export interface VerdictBreakdownBlock {
  report_found: boolean;
  report_path?: string | null;
  report_generated_at?: string | null;
  total: number;
  breakdown: Record<string, number>;
  verdict_counts: Record<string, number>;
  headline_functional_pass_rate: number | null;
}

/** Block 5 entry: one writable or permission-blocked page-pair. */
export interface PagePairEntry {
  page: string;
  role?: string | null;
  action?: string | null;
  capability?: string | null;
  state?: string | null;
  evidence_artifact?: string | null;
  reason: string;
}

/** Block 5: dual page-pair lists (writable vs permission-blocked). */
export interface PagePairsBlock {
  found: boolean;
  writable: PagePairEntry[];
  permission_blocked: PagePairEntry[];
}

/** Block 6 stage row: one generation-funnel stage with aggregated drops. */
export interface CasePipelineStage {
  name: string;
  input_count: number | null;
  output_count: number | null;
  dropped_count: number;
  top_drop_reasons: { reason: string; count: number }[];
}

/** Block 6a: case generation funnel (stage_funnel.json). */
export interface CaseGenerationSummary {
  found: boolean;
  source_path?: string | null;
  total_input: number | null;
  total_output: number | null;
  total_dropped: number | null;
  latest_run_at?: string | null;
  stages: CasePipelineStage[];
}

/** Block 6b: DB import summary (case_import_report.json). */
export interface CaseImportSummary {
  found: boolean;
  source_path?: string | null;
  mode?: string | null;
  total: number | null;
  inserted: number | null;
  updated: number | null;
  skipped: number | null;
  error_count: number | null;
}

/** Block 6c failure row: one failing case from the platform snapshot. */
export interface PlatformFailureEntry {
  test_case_id: number | null;
  test_name: string | null;
  end_run_time: string | null;
  failure_category?: string | null;
  deferred_reason?: string | null;
}

/** Block 6c: platform execution truth (platform_execution_summary.json,
 * snapshotted from the .NET platform DB by fetch_platform_execution.py —
 * same latest-row logic as the Suite page display). */
export interface PlatformExecutionBlock {
  found: boolean;
  source_path?: string | null;
  suite_id?: number | null;
  environment_id?: number | null;
  suite_cases_total: number | null;
  executed: number | null;
  pass_rate: number | null;
  result_counts: {
    success: number;
    failure: number;
    cancelled: number;
    blocked: number;
    not_run: number;
  };
  failures: PlatformFailureEntry[];
  run_window?: {
    earliest_end_run_time: string | null;
    latest_end_run_time: string | null;
  } | null;
  snapshot_at?: string | null;
}

/** Block 6: case lifecycle — generation funnel + DB import (execution
 * outcomes live in VerdictBreakdownBlock, no duplication). */
export interface CasePipelineBlock {
  found: boolean;
  generation: CaseGenerationSummary;
  import: CaseImportSummary;
  /** schema v2.1+. Optional so an older package still renders. */
  platform_execution?: PlatformExecutionBlock;
}

/** Block 7a: ontology freshness audit (ontology_freshness_report.json). */
export interface OntologyFreshnessSummary {
  found: boolean;
  source_path?: string | null;
  verdict?: string | null;
  drift_rate: number | null;
  threshold: number | null;
  total_registry_elements: number | null;
  confirmed_count: number | null;
  missing_count: number | null;
  new_unregistered_count: number | null;
  expected_hidden_count: number | null;
  census_probe_time?: string | null;
  checked_at?: string | null;
}

/** Block 7b: ontology scale (ontology_gap_report.json summary). */
export interface OntologyScaleSummary {
  found: boolean;
  source_path?: string | null;
  entity_count: number | null;
  core_flow_count: number | null;
  cross_object_flow_count: number | null;
  census_test_points: number | null;
  census_pages_count: number | null;
}

/** Block 7 entry: one open ontology gap. */
export interface OntologyGapEntry {
  type: string;
  detail: string;
}

/** Block 7: ontology usage — freshness + scale + open gaps. */
export interface OntologyUsageBlock {
  found: boolean;
  freshness: OntologyFreshnessSummary;
  scale: OntologyScaleSummary;
  gap_count: number;
  gaps: OntologyGapEntry[];
}

/** Full packaged overview (project_overview.json). */
export interface ProjectOverview {
  schema_version: number;
  spec: string;
  project: string;
  generated_at: string;
  sources: OverviewSourceRef[];
  page_inventory: PageInventoryBlock;
  permission_matrix: PermissionMatrixBlock;
  coverage_map: CoverageMapBlock;
  verdict_breakdown: VerdictBreakdownBlock;
  page_pairs: PagePairsBlock;
  /** schema_version >= 2. Optional so an old (v1) package still renders. */
  case_pipeline?: CasePipelineBlock;
  /** schema_version >= 2. Optional so an old (v1) package still renders. */
  ontology_usage?: OntologyUsageBlock;
  errors?: string[];
}

/** Response of GET /api2/project-overview. */
export interface ProjectOverviewResponse {
  status: 'ok' | 'partial' | 'error';
  project: string | null;
  project_id: number | null;
  report_found: boolean;
  report_path: string | null;
  overview: ProjectOverview | null;
  generated_at: string;
  errors: string[];
}

/**
 * Fetch the packaged project overview. Pass either the numeric project id
 * (the platform's selected project) or the harness project slug.
 */
export async function getProjectOverview(params: {
  projectId?: string | number | null;
  project?: string | null;
}): Promise<ProjectOverviewResponse> {
  const query: Record<string, string> = {};
  if (params.projectId !== undefined && params.projectId !== null && `${params.projectId}` !== '') {
    query.project_id = `${params.projectId}`;
  }
  if (params.project) {
    query.project = params.project;
  }
  const res = await mcpAxios.get<ProjectOverviewResponse>('/api2/project-overview', {
    params: query,
  });
  return res.data;
}
