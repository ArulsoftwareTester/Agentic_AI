/**
 * Ontology Health — runtime registry statistics.
 *
 * Evidence class 1 of the Health tab (spec:
 * reflect-ontology-ai-first-dimensions): registry statistics (entry counts,
 * element_type distribution, constraint fill rates, drift counts, provenance
 * share) are ALWAYS computed at runtime from the same data source as the
 * Elements tab (element_registry.json via readHarnessArtifact, DB-first +
 * local fallback). They must never be hardcoded — when P0-1 lands and
 * preconditions start filling, every number here updates automatically
 * (spec scenario "evidence data does not drift").
 *
 * Session-snapshot evidence (failure classes, C1/C2 baseline, frozen-token
 * escapes, identity-degradation examples) lives in ./evidenceSnapshot.ts.
 */

/** Subset of the on-disk 27-field element_registry.json entry the Health tab uses. */
export interface HealthRegistryEntry {
  element_id?: string;
  page?: string;
  element_type?: string;
  label?: string;
  /** Spec baseline: present in schema but 0/120 filled (P0-1 target ≥80%). */
  preconditions?: unknown;
  validators?: Array<Record<string, unknown>>;
  label_drift_history?: Array<Record<string, unknown>>;
  /** Auto-discovery provenance candidates (first populated field wins). */
  dom_source?: unknown;
  source?: unknown;
  source_file?: unknown;
  [key: string]: unknown;
}

/** One per-page entry of census_reliability_report.json pages{} (same shape ElementsTab uses). */
export interface CensusPageInfo {
  probed?: number;
  visible?: number;
  visible_ratio?: number;
  unreliable?: boolean;
  guarded?: boolean;
}

/** A named count with its share of the total (percent 0–100). */
export interface ShareItem {
  key: string;
  count: number;
  sharePct: number;
}

/** Provenance share for the "auto-discovered element share" metric. */
export interface AutoDiscoveryShare {
  /** Which registry field supplied the provenance values (dom_source | source | source_file). */
  fieldUsed: string;
  distribution: ShareItem[];
}

export interface RegistryRuntimeStats {
  totalEntries: number;
  pageCount: number;
  typeDistribution: ShareItem[];
  /** Entries with a non-empty preconditions value (spec baseline 0/120). */
  preconditionsFilled: number;
  /** Entries carrying ≥1 validator (spec baseline 10/120). */
  validatorsEntries: number;
  /** Total validator rules across entries. */
  validatorRules: number;
  /** Validator rules whose rule === 'required'. */
  validatorRulesRequired: number;
  /** Total label_drift_history events (spec baseline 12). */
  driftEvents: number;
  /** Entries carrying ≥1 drift event. */
  driftEntries: number;
  /** Duplicate element_id values (spec baseline: 0). */
  duplicateElementIds: number;
  /** Provenance share; null when the registry carries no populated provenance field. */
  autoDiscovery: AutoDiscoveryShare | null;
}

export interface CensusSummary {
  pagesProbed: number;
  avgVisiblePct: number;
  unreliablePages: number;
}

const isFilled = (v: unknown): boolean => {
  if (v == null) return false;
  if (Array.isArray(v)) return v.length > 0;
  if (typeof v === 'string') return v.trim().length > 0;
  if (typeof v === 'object') return Object.keys(v as object).length > 0;
  return Boolean(v);
};

const toShares = (counts: Map<string, number>): ShareItem[] => {
  const total = [...counts.values()].reduce((a, b) => a + b, 0);
  return [...counts.entries()]
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([key, count]) => ({ key, count, sharePct: total > 0 ? (count / total) * 100 : 0 }));
};

export const computeRegistryStats = (entries: HealthRegistryEntry[]): RegistryRuntimeStats => {
  const pages = new Set<string>();
  const types = new Map<string, number>();
  const idCounts = new Map<string, number>();
  const autoCounts = new Map<string, number>();
  const AUTO_FIELDS = ['dom_source', 'source', 'source_file'] as const;
  let autoField = '';
  let preconditionsFilled = 0;
  let validatorsEntries = 0;
  let validatorRules = 0;
  let validatorRulesRequired = 0;
  let driftEvents = 0;
  let driftEntries = 0;

  for (const e of entries) {
    if (e.page) pages.add(e.page);
    const t = (e.element_type || 'other').trim() || 'other';
    types.set(t, (types.get(t) || 0) + 1);
    if (isFilled(e.preconditions)) preconditionsFilled += 1;
    const validators = Array.isArray(e.validators) ? e.validators : [];
    if (validators.length > 0) {
      validatorsEntries += 1;
      validatorRules += validators.length;
      validatorRulesRequired += validators.filter(
        (v) => String(v?.rule || '').toLowerCase() === 'required',
      ).length;
    }
    const drifts = Array.isArray(e.label_drift_history) ? e.label_drift_history : [];
    if (drifts.length > 0) {
      driftEntries += 1;
      driftEvents += drifts.length;
    }
    const id = String(e.element_id || '');
    if (id) idCounts.set(id, (idCounts.get(id) || 0) + 1);
    for (const field of AUTO_FIELDS) {
      const v = e[field];
      if (typeof v === 'string' && v.trim()) {
        if (!autoField) autoField = field;
        autoCounts.set(v.trim(), (autoCounts.get(v.trim()) || 0) + 1);
        break;
      }
    }
  }

  const duplicateElementIds = [...idCounts.values()].reduce((a, n) => a + (n > 1 ? n - 1 : 0), 0);

  return {
    totalEntries: entries.length,
    pageCount: pages.size,
    typeDistribution: toShares(types),
    preconditionsFilled,
    validatorsEntries,
    validatorRules,
    validatorRulesRequired,
    driftEvents,
    driftEntries,
    duplicateElementIds,
    autoDiscovery: autoField && autoCounts.size > 0 ? { fieldUsed: autoField, distribution: toShares(autoCounts) } : null,
  };
};

export const computeCensusSummary = (
  pages: Record<string, CensusPageInfo> | null,
): CensusSummary | null => {
  if (!pages) return null;
  const infos = Object.values(pages);
  if (infos.length === 0) return null;
  const ratios = infos
    .map((p) => (typeof p.visible_ratio === 'number' ? p.visible_ratio : null))
    .filter((r): r is number => r != null);
  const avg = ratios.length > 0 ? (ratios.reduce((a, b) => a + b, 0) / ratios.length) * 100 : 0;
  return {
    pagesProbed: infos.length,
    avgVisiblePct: Math.round(avg),
    unreliablePages: infos.filter((p) => p.unreliable).length,
  };
};
