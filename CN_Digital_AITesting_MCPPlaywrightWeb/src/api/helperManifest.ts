import axios from 'axios';

/**
 * Helper Manifest API (P7 + P8 from v6 spec).
 * Served by MCP server on port 8002 at /api2/helper-manifest.
 *
 * P7 (Helper Manifest): all helper functions across project templates.
 * P8 (Test Impact Map): impact map for changes.
 *
 * NOTE: This endpoint does NOT go through the backend's axiosInstance
 * (which uses the backend's auth + Tag validation). The MCP endpoint
 * is read-only and unauthenticated, so we use a plain axios instance
 * pointed at the MCP server.
 */

const MCP_BASE_URL =
  (import.meta.env.VITE_MCP_BASE_URL as string | undefined) || 'http://localhost:8002';

const mcpAxios = axios.create({
  baseURL: MCP_BASE_URL,
  timeout: 30000,
});

/** One helper function entry in the manifest. */
export interface HelperManifestEntry {
  /** Helper function name, e.g., "_click_with_spa_wait" */
  name: string;
  /** Template files where this helper is defined, e.g., ["oneforma._legacy_compat", "flow._actions"] */
  defined_in: string[];
  /** Template files that call this helper, e.g., ["oneforma.form_fill", "flow.page_template"] */
  used_by: string[];
  /** Template files where this helper is duplicated (same code appears in multiple files) */
  duplicated_in: string[];
  /** True if any project has a per-project override of this helper */
  has_override?: boolean;
  /** True if this is a candidate for dead-code removal */
  dead_code?: boolean;
  /** Optional: line of code (best-effort, may be omitted) */
  loc?: number;
  /** Optional: docstring extracted from the helper definition */
  docstring?: string;
  /** Optional: signature extracted from the helper definition */
  signature?: string;
}

/** A duplicate group: same code appearing in multiple files. */
export interface HelperDuplicateGroup {
  /** Stable hash of the duplicated code body */
  hash: string;
  /** Helper function name (if attributable) */
  name?: string;
  /** Files where this duplicate appears */
  files: string[];
  /** Line count of the duplicated body */
  loc?: number;
}

/** A dead-code candidate (defined but never referenced). */
export interface HelperDeadCodeEntry {
  name: string;
  defined_in: string[];
  /** Reason for being flagged as dead (e.g., "no callers found") */
  reason?: string;
}

/** Top-level manifest payload. */
export interface HelperManifest {
  /** ISO timestamp when the manifest was generated (at MCP startup) */
  generated_at?: string;
  /** All helper functions */
  helpers: HelperManifestEntry[];
  /** Duplicate groups (helpers with same code in multiple files) */
  duplicates: HelperDuplicateGroup[];
  /** Dead-code candidates */
  dead_code: HelperDeadCodeEntry[];
}

/** Aggregate stats returned alongside the manifest. */
export interface HelperManifestStats {
  total_helpers: number;
  shared_helpers: number;
  overridden_helpers: number;
  orphan_helpers: number;
  total_templates: number;
  total_duplicates: number;
  total_dead_code: number;
  [k: string]: number;
}

/** Full response from /api2/helper-manifest. */
export interface HelperManifestResponse {
  status: 'ok' | 'success' | 'error';
  generated_at?: string;
  manifest: HelperManifest;
  stats: HelperManifestStats;
  /** Optional impact map (P8): project -> files affected by a change */
  impact_map?: Record<string, string[]>;
}

/** Fetch the full helper manifest (P7 + P8 merged) from MCP. */
export async function getHelperManifest(): Promise<HelperManifestResponse> {
  const res = await mcpAxios.get<HelperManifestResponse>('/api2/helper-manifest');
  return res.data;
}

/**
 * Re-scan all project templates on MCP and return the fresh manifest.
 * Use this after editing templates so the manifest reflects the new state
 * without restarting MCP. Backed by POST /api2/helper-manifest/refresh.
 */
export async function refreshHelperManifest(): Promise<HelperManifestResponse> {
  const res = await mcpAxios.post<HelperManifestResponse>('/api2/helper-manifest/refresh');
  return res.data;
}
