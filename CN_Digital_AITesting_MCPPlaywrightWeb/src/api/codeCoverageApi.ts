import axios from 'axios';

/**
 * Code Coverage API (Code Coverage Spec Phase P2/P3,
 * openspec/MCPPlaywright-CodeCoverage-Spec.md).
 * Served by MCP server on port 8002 at /api2/code-coverage.
 *
 * Loads the packaged notes/{project}/harness/code_coverage.json produced
 * by scripts/semantic_harness/_95_project_overview/packager.py (Phase P1).
 * Read-only and unauthenticated (same pattern as /api2/project-overview),
 * so we reuse a plain axios instance pointed at the MCP server — NOT the
 * backend's auth-aware axiosInstance.
 *
 * report_found=false means the package was never generated: the UI must
 * show the empty state and never fabricate content.
 */

const MCP_BASE_URL =
  (import.meta.env.VITE_MCP_BASE_URL as string | undefined) || 'http://localhost:8002';

const mcpAxios = axios.create({
  baseURL: MCP_BASE_URL,
  timeout: 30000,
});

/** Coverage ratio for one layer (page / element / js). */
export interface CoverageRatioSummary {
  covered?: number;
  total?: number;
  hit?: number;
  ratio: number | null;
}

/** Diagnostic counters explaining HOW steps matched registered elements. */
export interface ElementMatchingBlock {
  matched_by_type_and_label?: number;
  matched_by_label_only?: number;
  unmatched: number;
  unmatched_ratio: number | null;
  unmatched_ratio_warn_threshold?: number;
  non_registry_targets?: number;
  no_label_targets?: number;
  unmapped_cases?: number;
}

/** One per-page coverage row (heatmap line). */
export interface CoveragePageRow {
  page: string;
  case_count: number;
  cases: string[];
  element_total: number;
  /** Null when excluded from measurement: guarded pages (RBAC) and pages
   *  with 0 registered elements both report null here. */
  element_hit: number | null;
  element_ratio: number | null;
  unhit_elements: string[];
  unreliable: boolean;
  /** True when the census marked the page access-guarded (RBAC): its
   *  registered elements cannot render for the test account, so the page
   *  is excluded from coverage denominators and element_hit is null. */
  guarded: boolean;
  js_executed_ratio: number | null;
}

/** Gap block: pages/elements no case ever touched + suggested actions. */
export interface CodeCoverageUncovered {
  pages: string[];
  elements_top: string[];
  suggested_actions: string[];
}

/** One trend history point (coverage_history.json, capped at 20). */
export interface CoverageTrendPoint {
  date: string;
  generated_at?: string;
  page_ratio: number | null;
  element_ratio: number | null;
}

/** One drill-down row: a case the policy heal turned into a role_wall
 *  negative. kind reconciles 1:1 with the aggregates — rewritten + neutral
 *  == stale_cases, stamped == element_level_stamped. */
export interface HealedCaseDetail {
  name: string;
  scenario_id: string;
  page: string;
  kind: 'rewritten' | 'neutral' | 'stamped';
}

/**
 * Policy-heal snapshot (ontology-consumption spec wrapup): write-success
 * cases on matrix-readonly pages that were healed into role_wall negatives.
 * Diffed from the newest generated_cases_v2.backup-*.json baseline —
 * found=false for projects without a heal event (section not rendered).
 */
export interface PolicyHealBlock {
  found: boolean;
  note?: string;
  baseline_source?: string;
  matrix_upgrade_date?: string | null;
  restricted_pages?: string[];
  stale_cases?: number;
  stale_by_scenario?: Record<string, number>;
  /** Heal-stamped cases not present in the baseline (R0-regenerated
   *  element-level probes). wall_total_after - wall_total_before
   *  == stale_cases + element_level_stamped. */
  element_level_stamped?: number;
  steps_rewritten?: number;
  steps_kept_neutral?: number;
  /** Per-case drill-down detail powering the click-to-filter table. */
  healed_cases?: HealedCaseDetail[];
  residual_positive_after_heal?: number;
  wall_total_before?: number;
  wall_total_after?: number;
  wall_by_page_after?: Record<string, number>;
}

/** Per-script JS coverage stats (CDP precise coverage, union across runs). */
export interface JsScriptCoverage {
  url: string;
  executed_bytes: number;
  total_bytes: number;
  ratio: number | null;
}

/** JS layer of the coverage summary (spec Phase P4). */
export interface JsCoverageSummary {
  found: boolean;
  executed_ratio: number | null;
  note?: string;
  script_count?: number;
  runs?: number;
  scripts?: JsScriptCoverage[];
  /** page_name → executed-bytes ratio (lower bound, shared SPA bundle). */
  js_by_page?: Record<string, number>;
  /** URL view ids seen in runs but not mapped to any page. */
  views_unmapped?: string[];
}

/** Full packaged code coverage report (code_coverage.json). */
export interface CodeCoverageReport {
  schema_version: number;
  spec: string;
  found: boolean;
  project?: string;
  generated_at: string;
  sources: { path: string; found: boolean }[];
  summary: {
    page_coverage: CoverageRatioSummary;
    element_coverage: CoverageRatioSummary;
    js_coverage: JsCoverageSummary;
  };
  element_matching?: ElementMatchingBlock;
  policy_heal?: PolicyHealBlock;
  pages: CoveragePageRow[];
  uncovered: CodeCoverageUncovered;
  trend: CoverageTrendPoint[];
  errors?: string[];
}

/** Response of GET /api2/code-coverage. */
export interface CodeCoverageResponse {
  status: 'ok' | 'partial' | 'error';
  project: string | null;
  project_id: number | null;
  report_found: boolean;
  report_path: string | null;
  coverage: CodeCoverageReport | null;
  generated_at: string;
  errors: string[];
}

/**
 * Fetch the packaged code coverage report. Pass either the numeric project
 * id (the platform's selected project) or the harness project slug.
 */
export async function getCodeCoverage(params: {
  projectId?: string | number | null;
  project?: string | null;
}): Promise<CodeCoverageResponse> {
  const query: Record<string, string> = {};
  if (params.projectId !== undefined && params.projectId !== null && `${params.projectId}` !== '') {
    query.project_id = `${params.projectId}`;
  }
  if (params.project) {
    query.project = params.project;
  }
  const res = await mcpAxios.get<CodeCoverageResponse>('/api2/code-coverage', {
    params: query,
  });
  return res.data;
}
