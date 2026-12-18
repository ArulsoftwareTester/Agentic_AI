import axiosInstance from './axiosInstance';

/**
 * CQ Inventory API — spec §15.3 + §15.4 (Task 33).
 *
 * Backend endpoint (CqInventoryController.cs):
 *   GET /api/cq/inventory?projectId={id}
 *     Reads notes/{project}/harness/cq_inventory.json +
 *                notes/{project}/harness/cq_coverage_report.json +
 *                notes/{project}/harness/cq_rejected.json (optional)
 *     and returns a merged { summary, suites, cqs, rejected } payload.
 *
 * The CQ (Competency Question) layer is the L-2 business coverage map: each
 * CQ is a single business question ("Can I create a TestCase?") that must be
 * backed by at least one test case. The coverage report flags CQs with zero
 * matching cases so the user can see where the case library has gaps.
 */

// ─── CQ type definitions (mirror the C# DTOs in CqInventoryController.cs) ─

export interface CqSummary {
  total_cqs: number;
  covered_cqs: number;
  zero_coverage: number;
  coverage_rate: number;
  total_suites?: number;
  suites_with_cases?: number;
  suites_zero_coverage?: number;
  total_cases?: number;
}

export interface CqDetail {
  cq_id: string;
  domain_id?: string;
  domain_name?: string;
  question: string;
  scenario?: string;
  page?: string;
  covered: boolean;
  suite_name?: string;
  matched_case_names?: string[];
  matched_case_indices?: string[];
  related_case_ids?: string[];
}

export interface CqZeroCoverage {
  cq_id: string;
  question: string;
}

export interface CqSuite {
  suite_name: string;
  domain_id?: string;
  domain_name?: string;
  total_cqs: number;
  covered_cqs: number;
  zero_coverage_cqs?: CqZeroCoverage[];
  case_count: number;
  has_cases: boolean;
  cq_details?: CqDetail[];
}

export interface CqCoverageReport {
  project?: string;
  generated_at?: string;
  summary?: CqSummary;
  suites?: CqSuite[];
}

/** Raw inventory entry from cq_inventory.json (pre-merge shape). */
export interface CqInventoryEntry {
  cq_id: string;
  domain_id?: string;
  domain_name?: string;
  question: string;
  scenario?: string;
  page?: string;
  related_case_ids?: string[];
}

/** Rejected CQ entry from cq_rejected.json (shape is best-effort). */
export interface CqRejectedEntry {
  cq_id?: string;
  question?: string;
  reason?: string;
  rule?: string;
  [key: string]: unknown;
}

export interface CqInventoryPayload {
  project?: string;
  summary?: CqSummary;
  cqs?: CqDetail[];
  coverage?: CqCoverageReport;
  inventory?: CqInventoryEntry[] | unknown[];
  rejected?: CqRejectedEntry[] | unknown[];
}

// ─── API functions ─────────────────────────────────────────────────────────

/**
 * GET /api/cq/inventory?projectId={id}
 * Returns the merged CQ inventory + coverage + rejected payload.
 * projectId can be a numeric DB id OR a pre-normalized project slug
 * (e.g. "testing_coworker") — the backend resolves both.
 *
 * Tag=0 is an expected state ("CQ inventory not yet generated") — suppress
 * the global error toast so the page can render an empty state instead.
 */
export const getCqInventory = async (projectId: string): Promise<CqInventoryPayload | null> => {
  const { data } = await axiosInstance.get('api/cq/inventory', {
    params: { projectId },
    silent: true,
  } as any);
  if (data?.Tag === 1 && data?.Data) {
    return data.Data as CqInventoryPayload;
  }
  return null;
};
