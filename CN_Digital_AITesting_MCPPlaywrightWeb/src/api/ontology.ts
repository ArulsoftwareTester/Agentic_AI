import axiosInstance from './axiosInstance';

/**
 * Ontology API service — Phase P1-E (harness-semantic-layer-solidification spec).
 *
 * Backend endpoints (OntologyController.cs):
 *   GET  /api/ontology/infer?project={name}    — return inferred ontology JSON
 *   POST /api/ontology/save                    — persist ontology YAML
 *   GET  /api/ontology/load?project={name}     — load stored ontology
 *   POST /api/ontology/upload                  — multipart file upload
 *
 * The ontology layer is the "L-1 business context" that the funnel distills
 * (entity_hierarchy / entities / test_data_naming / core_flows).
 */

// ─── Ontology type definitions (mirror the Python Pydantic schema) ────────

export interface EntityDefinition {
  name: string;
  parent?: string;
  id_field?: string;
  label_field?: string;
  /** Entity→page references (B1). ``page_name`` is the join key against the
   *  write-permission matrix ``pages`` list (permission-matrix P0). */
  pages?: EntityPageRef[];
}

/** One entity→page reference (mirrors Python EntityPage). */
export interface EntityPageRef {
  page_name?: string;
  /** True = entity-only no-route page — skipped by permission badge matching. */
  phantom?: boolean;
}

export interface PageDependency {
  page: string;
  depends_on?: string[];
}

export interface EntityHierarchy {
  page_dependencies?: PageDependency[];
  entities?: EntityDefinition[];
}

export interface TestDataNaming {
  prefix: string;
  unique_strategy: 'timestamp' | 'random' | 'sequential';
  format: string;
  preview?: string;
}

export interface CoreFlow {
  name: string;
  pages: string[];
  priority: 'P1' | 'P2' | 'P3' | 'P4' | 'P5';
  /** Business entity acted on (populated by analyze_and_generate). */
  entity?: string;
  /** Action verb (create/edit/delete/search/filter/export/navigate). */
  action?: string;
  /** UI selector hint (button label text). */
  ui_selector?: string;
}

export interface CrossObjectFlow {
  id: string;
  parent_entity: string;
  child_entity: string;
  relationship_type?: string;
  detection_source?: string | string[];
  detection_detail?: string;
  parent_page?: string;
  child_page?: string;
}

export interface Ontology {
  project?: string;
  source?: string;
  industry?: string;
  entity_hierarchy?: EntityHierarchy;
  test_data_naming?: TestDataNaming;
  core_flows?: CoreFlow[];
  triples?: Triple[];
  cross_object_flows?: CrossObjectFlow[];
  warnings?: string[];
  /** Pointer to the project's write-permission matrix file (persisted in YAML;
   *  save path must keep this reference untouched). */
  write_permissions_ref?: string;
  /** COMPUTED inline section (inlined by the Python ontology loader for
   *  display only). NEVER persisted — the save path strips it before POST. */
  write_permissions?: WritePermissions;
}

// ─── Write-permission matrix section (permission-matrix Phase P0) ──────────
// Mirrors build_write_permissions_section() in
// scripts/semantic_harness/_05_ontology/ontology_manager.py.

/** Probe states for a page capability cell (five-state machine). */
export type PermissionState =
  | 'probed_readonly_403'
  | 'probed_write_noop'
  | 'probed_writable'
  | 'unknown'
  | 'drift_suspected';

/** Flow-level write verdict (display only — never a gate/generation input). */
export type FlowVerdictType = 'denied_403' | 'noop' | 'unknown' | 'allowed' | 'n/a';

/** Probe evidence for a non-unknown capability cell. */
export interface PermissionEvidence {
  artifact?: string;
  timestamp?: string;
  notes?: string;
}

/** One matrix page row: page × state × evidence. */
export interface WritePermissionPage {
  page: string;
  state: PermissionState | string;
  evidence?: PermissionEvidence | null;
}

/** Derived write verdict for one core flow (one entry per core_flow). */
export interface FlowVerdict {
  flow: string;
  entity?: string;
  action?: string;
  page?: string;
  capability?: string;
  verdict: FlowVerdictType | string;
  notes?: string;
}

/** One write step inside a cross-object flow. */
export interface CrossFlowStep {
  page: string;
  action?: string;
  capability?: string;
  verdict: FlowVerdictType | string;
  notes?: string;
}

/** Derived write verdicts for one cross-object flow (aggregate = most severe). */
export interface CrossFlowVerdict {
  flow: string;
  steps: CrossFlowStep[];
  aggregate: FlowVerdictType | string;
}

/** One v2 cell: a role's write capability on a page (role × page matrix). */
export interface RoleCapabilityCell {
  role: string;
  page: string;
  capability: PermissionState | string;
  pending_confirmation?: boolean;
  evidence?: PermissionEvidence | null;
}

/** A write action still awaiting role forensics (wall-only gate branch). */
export interface NeedsRoleEvidenceEntry {
  page: string;
  action?: string;
  reason: string;
  first_seen?: string;
  last_seen?: string;
}

/** The full inline write_permissions payload section. */
export interface WritePermissions {
  version?: string;
  generated_at?: string;
  accounts?: Record<string, unknown>;
  pages?: WritePermissionPage[];
  flow_verdicts?: FlowVerdict[];
  cross_flow_verdicts?: CrossFlowVerdict[];
  /** v2 sections (role-aware-case-execution-matrix-v2 §6) — absent in v1 seeds. */
  role_capabilities?: RoleCapabilityCell[];
  needs_role_evidence?: NeedsRoleEvidenceEntry[];
}

export interface OntologySaveRequest {
  project: string;
  ontology: Ontology;
}

export interface OntologyUploadResult {
  documentsDir: string;
  fileCount: number;
  savedFiles: string[];
}

// ─── Triple type (mirrors Python Triple + RelationType) ───────────────────

export type RelationType =
  | 'has_parent'
  | 'depends_on'
  | 'navigates_to'
  | 'owns'
  | 'belongs_to'
  | 'contains'
  | 'references'
  | 'has_many';

export interface Triple {
  subject: string;
  predicate: RelationType | string;
  object: string;
  attributes?: Record<string, unknown>;
}

// ─── API functions ─────────────────────────────────────────────────────────

/**
 * GET /api/ontology/infer?project={name}
 * Returns inferred ontology JSON. Backend calls Python ontology_inference.py;
 * falls back to degraded inferred ontology when Python module not available.
 */
export const inferOntology = async (project: string) => {
  const { data } = await axiosInstance.get('api/ontology/infer', {
    params: { project },
  });
  return data;
};

/**
 * POST /api/ontology/save
 * Validate + persist ontology YAML to config/scan_profiles/{project}.ontology.yaml.
 *
 * Permission-matrix P0: the inline ``write_permissions`` section is a COMPUTED
 * payload segment (inlined by the Python loader for display only). C# SaveAsync
 * persists the posted JSON as-is, so strip the section here — otherwise the
 * whole matrix (pages/evidence/verdicts) would get baked into the ontology
 * YAML. The ``write_permissions_ref`` pointer is kept untouched.
 */
export const saveOntology = async (project: string, ontology: Ontology) => {
  const persistable: Ontology = { ...ontology };
  delete persistable.write_permissions;
  const { data } = await axiosInstance.post('api/ontology/save', {
    project,
    ontology: persistable,
  } as OntologySaveRequest);
  return data;
};

/**
 * GET /api/ontology/load?project={name}
 * Load stored ontology. Returns null when not yet configured (Tag=0).
 */
export const loadOntology = async (project: string) => {
  const { data } = await axiosInstance.get('api/ontology/load', {
    params: { project },
    // 404-style responses (Tag=0) should NOT trigger the global error notification
    // — they are an expected state ("ontology not yet configured").
    silent: true,
  } as any);
  return data;
};

/**
 * POST /api/ontology/upload?project={name}
 * Upload PRD/spec/API docs to improve inference accuracy.
 * Returns documents_dir path for subsequent infer call.
 */
export const uploadOntologyDocuments = async (
  project: string,
  files: File[],
): Promise<OntologyUploadResult> => {
  const formData = new FormData();
  files.forEach((file) => formData.append('files', file));
  const { data } = await axiosInstance.post(`api/ontology/upload`, formData, {
    params: { project },
    headers: { 'Content-Type': 'multipart/form-data' },
    // Skip the standard Tag=1 validation — the response is the upload result object.
    skipTagValidation: true,
  } as any);
  return data;
};

/**
 * GET /api/ontology/triples?project={name}
 * Returns the unified triple list (subject-predicate-object) derived from the ontology.
 * Merges explicit triples + page_dependencies (DEPENDS_ON) + entity.parent (HAS_PARENT).
 * Used by the OntologyBrowser Graph + Triples tabs.
 */
export const getOntologyTriples = async (project: string): Promise<Triple[]> => {
  const { data } = await axiosInstance.get('api/ontology/triples', {
    params: { project },
    // Tag=0 is an expected state ("ontology not configured") — suppress global error toast.
    silent: true,
  } as any);
  // Backend returns { Tag, Data, Message }. Data is the triples array.
  if (data?.Tag === 1 && Array.isArray(data.Data)) {
    return data.Data as Triple[];
  }
  return [];
};

/**
 * GET /api/ontology/raw-yaml?project={name}
 * Returns the raw YAML file content for the project's ontology.
 * Used by the OntologyBrowser YAML viewer tab.
 */
export const getOntologyRawYaml = async (project: string): Promise<string> => {
  const { data } = await axiosInstance.get('api/ontology/raw-yaml', {
    params: { project },
    silent: true,
  } as any);
  if (data?.Tag === 1 && typeof data.Data === 'string') {
    return data.Data;
  }
  return '';
};

// ─── Test-Data Import + Delta Case Generation (spec §6-7) ────────────────

/**
 * A discovered foreign-key relationship between two Excel sheets.
 * E.g., { pk_entity: "Project", pk_column: "Id", fk_entity: "Suite", fk_column: "ProjectId" }
 */
export interface DiscoveredRelationship {
  pk_entity: string;
  pk_column: string;
  fk_entity: string;
  fk_column: string;
  confidence: number;
  verified: boolean;
}

/**
 * Result of analyze-test-data: relationships found + data instance counts.
 */
export interface AnalyzeTestDataResult {
  relationships: DiscoveredRelationship[];
  dataInstances: Record<string, number>;
  entityHierarchy: { parent: string; child: string }[];
}

/**
 * Result of generate-cases-from-data: case counts + summary.
 */
export interface GenerateCasesResult {
  newCases: number;
  preservedCases: number;
  discoveredRelationships: DiscoveredRelationship[];
  scenarios: string[];
}

/**
 * POST /api/ontology/analyze-test-data
 * Run relationship_miner on uploaded Excel/Word files to discover FK
 * relationships + data instances. Does NOT generate cases yet — preview only.
 */
export const analyzeTestData = async (
  project: string,
  filePaths: string[],
): Promise<AnalyzeTestDataResult> => {
  const { data } = await axiosInstance.post(
    'api/ontology/analyze-test-data',
    { project, filePaths },
  );
  return data?.Data ?? data;
};

/**
 * Case-generation scope (spec: generation-profile-ui-selection).
 *   debug    — simple single-page cases only (new-project debugging phase).
 *   standard — rule-based full coverage (no LLM augmentation).
 *   full     — everything incl. LLM augmentation (default).
 */
export type GenerationProfile = 'debug' | 'standard' | 'full';

/**
 * POST /api/ontology/generate-cases-from-data
 * Run relationship_miner + merge_into_ontology + case_importer (delta or full).
 * Returns counts of new/preserved cases + generated scenarios.
 */
export const generateCasesFromData = async (
  project: string,
  filePaths: string[],
  forceFullRegen = false,
  generationProfile: GenerationProfile = 'full',
): Promise<GenerateCasesResult> => {
  const { data } = await axiosInstance.post(
    'api/ontology/generate-cases-from-data',
    { project, filePaths, forceFullRegen, generationProfile },
  );
  return data?.Data ?? data;
};
