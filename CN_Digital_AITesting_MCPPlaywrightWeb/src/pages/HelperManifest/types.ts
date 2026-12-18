// HelperManifest page — TypeScript types
// P9 (v6 Spec): Helper Manifest Visualization Page
// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P9 (L558-674)

// API response shape from /api2/helper-manifest (port 8002)
export interface HelperManifestResponse {
  status: 'ok' | 'partial';
  manifest: HelperManifestData;
  impact_map: TestImpactMapData;
  stats: HelperManifestStats;
  generated_at: string;
  errors: string[];
}

// P7 helper_manifest.json structure
export interface HelperManifestData {
  generated_at?: string;
  template_hash?: string;
  helpers: HelperEntry[];
  duplicates?: DuplicateEntry[];
  dead_code?: DeadCodeEntry[];
  undefined_references?: unknown[];
  _metadata?: Record<string, unknown>;
}

// Single helper entry in the manifest
export interface HelperEntry {
  name: string;
  defined_in: string[]; // template_key strings, e.g. "oneforma.form"
  used_by: string[]; // template_key strings
  duplicated_in?: string[];
  dead_code?: boolean;
  has_override?: boolean;
  // Optional: code snippet (if manifest includes it; otherwise loaded lazily)
  code?: string;
}

export interface DuplicateEntry {
  name: string;
  defined_in: string[];
  reason?: string;
}

export interface DeadCodeEntry {
  name: string;
  defined_in: string;
  reason?: string;
}

// P8 test_impact_map.json structure
export interface TestImpactMapData {
  generated_at?: string;
  template_hash?: string;
  helpers: Record<string, string[]>; // helper_name → [case_ids]
  templates: Record<string, string[]>; // template_key → [case_ids]
  four_tuples: Record<string, string[]>; // "project|context|action|target_type" → [case_ids]
  _metadata?: {
    warning?: string;
    data_source_status?: string;
    helper_count?: number;
    template_count?: number;
    four_tuple_count?: number;
    capability_learned_count?: number;
    [k: string]: unknown;
  };
}

// Aggregate stats computed by backend (avoids frontend iteration)
export interface HelperManifestStats {
  total_helpers: number;
  shared_helpers: number;
  overridden_helpers: number;
  orphan_helpers: number;
  total_templates: number;
  total_duplicates: number;
  total_dead_code: number;
}

// Filter tab keys
export type FilterTab = 'all' | 'shared' | 'overridden' | 'orphan';

// Derived display info for a helper
export interface HelperDisplayInfo {
  helper: HelperEntry;
  isShared: boolean;
  isOverridden: boolean;
  isOrphan: boolean;
  relatedCases: string[]; // merged from impact_map.helpers[name]
  relatedCaseCount: number;
  projectsUsedIn: string[]; // derived from used_by template_keys
}

// UI status for the page
export type LoadStatus = 'idle' | 'loading' | 'success' | 'error';
