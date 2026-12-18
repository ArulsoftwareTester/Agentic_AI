import axiosInstance from './axiosInstance';

/**
 * Element DNA (Dynamic Natural Anchor) Registry API
 *
 * DNA stores static, human-maintained localization strategy chains for controls
 * whose text changes dynamically (e.g. a project switcher whose trigger label
 * mirrors the current selection). The YAML catalog is read-only from the UI's
 * perspective — edits happen in the YAML files on disk and are picked up via the
 * reload endpoint.
 *
 * Backend: ElementDnaRegistryController ([Route("api/elementdna")])
 *   GET  /api/elementdna/list?project=testing_coworker
 *        — list DNA elements from the project YAML (falls back to "global")
 *   GET  /api/elementdna/get?id=project_selector&project=testing_coworker
 *        — single DNA element by id (case-insensitive)
 *   POST /api/elementdna/reload
 *        — clear in-memory cache (next access re-reads from disk)
 *
 * Response format mirrors the rest of the API: Tag=1 success, Tag=0 failure,
 * Message holds the human-readable reason. The list endpoint also returns
 * Total (element count) and Description (project/version/last_updated metadata).
 */

// ---- TypeScript interfaces for the DNA YAML schema ----
// The backend deserializes the YAML into Dictionary<string, object> and returns
// it verbatim, so every nested shape is modeled as an optional + index
// signature to stay resilient to schema additions without a brittle 1:1 model.

export interface DnaDomSignature {
  trigger_pattern?: string;
  dynamic_text?: boolean;
  stable_attributes?: string[];
  [key: string]: any;
}

export interface DnaLocalizationStrategy {
  id: string;
  strategy_ref: string;
  params?: Record<string, any>;
  [key: string]: any;
}

export interface DnaParamSchemaField {
  type?: string;
  required?: boolean;
  description?: string;
  [key: string]: any;
}

export interface DnaMaintenance {
  source_files?: string[];
  last_verified?: string;
  auto_update_pending?: boolean;
  [key: string]: any;
}

export interface DnaElement {
  id: string;
  description?: string;
  component_type?: string;
  confidence?: number;
  needs_human_review?: boolean;
  dom_signature?: DnaDomSignature;
  localization_strategies?: DnaLocalizationStrategy[];
  params_schema?: Record<string, DnaParamSchemaField>;
  fallback_ead_alias?: string;
  maintenance?: DnaMaintenance;
  [key: string]: any;
}

// ---- API functions ----

/**
 * GET /api/elementdna/list?project=testing_coworker
 * Returns the elements array from the project DNA YAML (falls back to "global"
 * when project is omitted). Response body: { Tag, Total, Data: DnaElement[], Description }.
 */
export const getElementDnaList = (project: string) => {
  return axiosInstance.get('/api/elementdna/list', { params: { project } });
};

/**
 * GET /api/elementdna/get?id=project_selector&project=testing_coworker
 * Returns a single DNA element by id (case-insensitive match on the "id" field).
 * Response body: { Tag, Data: DnaElement, Description }.
 */
export const getElementDna = (id: string, project: string) => {
  return axiosInstance.get('/api/elementdna/get', { params: { id, project } });
};

/**
 * POST /api/elementdna/reload
 * Clears the in-memory cache so the next list/get call re-reads the YAML from
 * disk. Use after a human edits the YAML file to pick up changes without
 * restarting the backend. Response body: { Tag, Message }.
 */
export const reloadElementDna = () => {
  return axiosInstance.post('/api/elementdna/reload');
};
