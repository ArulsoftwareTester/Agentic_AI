/**
 * Ontology Health — session-snapshot evidence constants.
 *
 * Evidence in the Ontology Health tab comes in two classes (spec:
 * reflect-ontology-ai-first-dimensions):
 *  1. Registry statistics (entry counts, element_type distribution, constraint fill
 *     rates, drift counts) are ALWAYS computed at runtime from the same data source
 *     as the Elements tab. They must never be hardcoded here.
 *  2. Session-snapshot evidence (failure classification, C1/C2 baseline, frozen-token
 *     escapes, identity degradation examples) is frozen as constants with an explicit
 *     as-of stamp, so each report iteration is distinguishable by its stamp.
 *
 * This file holds ONLY class 2. Numbers were extracted on 2026-09-19 from
 * CN_Digital_AITesting_MCPPlaywrightCMP/notes/dealforce/harness/ (project dealforce).
 */

/** Failure-classification snapshot for one execution batch window. */
export interface FailureClassificationSnapshot {
  /** Total classified failures in the batch window. */
  total: number;
  /** Class D — frozen-token ({timestamp}) defects; fixed + canary PASS after P-Fix-FrozenTimestampVerify. */
  dFrozenTimestamp: number;
  /** Class B — button found but DISABLED, preconditions unmet ('Save Task' 11 + 'Create Deal & Proceed to Scoring' 4). */
  bDisabledPrecondition: number;
  /** Class C — supervision gate same-source false rejections (empty root_cause; e.g. 'Quote Win/Loss Analyzer' absent from registry judged as contradiction). */
  cGateFalseReject: number;
  /** Class A — stale-label drift failures; all 12 drift sites healed via live census probe. */
  aStaleLabelHealed: number;
  /** Batch window the snapshot was taken from. */
  asOf: string;
}

/** One hallucinated (page, label) pair referenced by generated cases but absent from the registry. */
export interface HallucinatedLabel {
  /** Case page name under the current (page, label) identity key. */
  page: string;
  /** Element label referenced by the step. */
  label: string;
  /** Step target type from the case intent hint (text / form_field / search_input / table_column / tab ...). */
  targetType: string;
  /** Number of steps referencing this pair. */
  count: number;
}

/** C1/C2 baseline computed from generated_cases_v2.json x element_registry.json. */
export interface C1C2Baseline {
  /** C1 label registry hit rate (%): registry hits / steps carrying a target label, strict (menu/nav included). */
  c1LabelHitRate: number;
  /** C2 hallucinated element rate (%): misses / steps carrying a target label, strict. */
  c2HallucinationRate: number;
  /** Total steps across all generated cases analyzed. */
  stepsAnalyzed: number;
  /** Steps carrying an intent_hint.target.label — denominator of the strict rates (steps without a target label excluded). */
  stepsWithTargetLabel: number;
  /** C1 variant excluding menu/nav target types (menus resolve via nav inventory, outside the element registry). */
  c1LabelHitRateExcludingMenuNav: number;
  /** C2 variant excluding menu/nav target types. */
  c2HallucinationRateExcludingMenuNav: number;
  /** Top hallucinated (page, label) pairs capped at 20 entries, excluding menu/nav targets (121 of 144 element misses covered). */
  hallucinatedLabels: HallucinatedLabel[];
  /** Explicit matching rule used to compute the rates. */
  methodology: string;
  /** Computation date stamp. */
  asOf: string;
}

/** One identity-degradation example under the (page, label) literal identity key. */
export interface IdentityDegradationExample {
  /** The registry label a step should have referenced. */
  correct: string;
  /** The literal-similar label the (page, label) fallback can misresolve to. */
  drifted: string;
  /** Why this pair degrades element identity. */
  note: string;
}

/**
 * Failure classification snapshot, batch 9/17–9/18.
 * Corroboration: _p19_failpool_case_ids.json (built 2026-09-18) records
 * "failure_classification_report.json (batch 9/17-9/18, 99 failures)" as the source
 * of the 77-case rerun pool. C = 22 re-verified directly in the current
 * failure_classification_report.json (22 x button_not_found, gate rejections /
 * labels absent from registry). A = 12 re-verified via 12 label_drift_history
 * entries in element_registry.json (all healed 2026-09-18T22:09:31).
 * D/B breakdown is the recorded session snapshot; the report file has since been
 * partially regenerated and retains only the C section.
 */
export const FAILURE_CLASSIFICATION_SNAPSHOT: FailureClassificationSnapshot = {
  total: 99,
  dFrozenTimestamp: 9,
  bDisabledPrecondition: 15,
  cGateFalseReject: 22,
  aStaleLabelHealed: 12,
  asOf: 'batch 9/17–9/18',
};

/**
 * C1/C2 baseline computed 2026-09-19 from generated_cases_v2.json (217 cases,
 * 1363 steps) x element_registry.json (120 entries, 12 pages).
 *
 * Matching rule: each step's intent_hint.target.label is matched — after strip and
 * case-insensitive (casefold) normalization, the match the runtime uses today —
 * against the registry identity key (case.page_name, label). 1194 of 1363 steps
 * carry a target label and form the denominator; 169 steps without a target label
 * are excluded. The strict rates include 215 menu/nav steps whose targets resolve
 * outside the element registry; the excluding-menu variant (979 steps, 835 hits)
 * isolates element-resolution quality.
 */
export const C1C2_BASELINE: C1C2Baseline = {
  c1LabelHitRate: 69.93,
  c2HallucinationRate: 30.07,
  stepsAnalyzed: 1363,
  stepsWithTargetLabel: 1194,
  c1LabelHitRateExcludingMenuNav: 85.29,
  c2HallucinationRateExcludingMenuNav: 14.71,
  hallucinatedLabels: [
    { page: 'ReferencePage', label: 'AutoTest-{timestamp}', targetType: 'text', count: 35 },
    { page: 'RfpAnalyzerPage', label: 'RFP Analyzer & Workflow Generator', targetType: 'text', count: 10 },
    { page: 'QuoteAnalyzerView', label: 'Quote Win/Loss Analyzer', targetType: 'text', count: 10 },
    { page: 'ReferencePage', label: 'Account', targetType: 'form_field', count: 8 },
    { page: 'NewDealPage', label: 'Source', targetType: 'form_field', count: 7 },
    { page: 'TaskBoardPage', label: 'Search tasks or assignees…', targetType: 'search_input', count: 6 },
    { page: 'PipelinePage', label: 'AutoTest-{timestamp}', targetType: 'text', count: 5 },
    { page: 'HistoricalPage', label: 'Search', targetType: 'text', count: 4 },
    { page: 'ExecSummaryView', label: 'Summary', targetType: 'text', count: 3 },
    { page: 'ExecSummaryView', label: 'Deal List', targetType: 'text', count: 3 },
    { page: 'RolesView', label: 'Object', targetType: 'table_column', count: 3 },
    { page: 'RolesView', label: 'Action (functional)', targetType: 'table_column', count: 3 },
    { page: 'RolesView', label: 'Condition', targetType: 'table_column', count: 3 },
    { page: 'PipelinePage', label: 'Number of resources', targetType: 'input', count: 2 },
    { page: 'HistoricalPage', label: 'AutoTest-{timestamp}', targetType: 'text', count: 2 },
    { page: 'PipelineDashboardPage', label: 'Go back', targetType: 'text', count: 2 },
    { page: 'WinLossView', label: 'Learning Pattern', targetType: 'text', count: 2 },
    { page: 'GovernancePage', label: 'Go back', targetType: 'text', count: 2 },
    { page: 'ExecSummaryView', label: 'Search', targetType: 'text', count: 2 },
    { page: 'ExecSummaryView', label: 'Summary', targetType: 'tab', count: 2 },
  ],
  methodology:
    'intent_hint.target.label per step, matched case-insensitively (strip + casefold) against registry identity key (case.page_name, label); denominator = steps with a target label (1194/1363); strict rates include 215 menu/nav steps, variant excludes them (979 steps, 835 hits).',
  asOf: '2026-09-19',
};

/**
 * Frozen-token ({timestamp}) defects that escaped generation into the executed
 * batch — snapshot baseline of 9, captured before P-Fix-FrozenTimestampVerify.
 * Target is 0 after the fix; the next full rerun validates the escape count.
 */
export const FROZEN_TIMESTAMP_ESCAPES = 9;

/**
 * Identity-degradation instances proving that (page, label) literal similarity is
 * not a rigid class boundary — the machine judges by surface form. All labels and
 * element ids below verified against element_registry.json on 2026-09-19.
 */
export const IDENTITY_DEGRADATION_EXAMPLES: IdentityDegradationExample[] = [
  {
    correct: 'Save Task',
    drifted: 'Save',
    note:
      "Literal-prefix similarity across pages: 'Save Task' is TaskBoardPage button be8b8ac18ad2 while 'Save' is DictionaryPage button 42740ed8f6f4; the (page, label) fallback misresolves one for the other — direct evidence for backlog P0-2 (element_id as primary key).",
  },
  {
    correct: 'Add Option',
    drifted: 'Add',
    note:
      "Literal-prefix similarity across pages: 'Add Option' is DictionaryPage button 7e392bf879aa while 'Add' is TeamsView button 11c29f2ca520; surface-form matching cannot separate them without the page scoping that (page, label) only partially provides.",
  },
  {
    correct: 'Search RFP name…',
    drifted: 'Search RFP Name, ppportunity Name or deal ID…',
    note:
      'Live typo "ppportunity" healed into the registry as-is from the live census probe (entry ad78545d062a, RfpAnalyzerPage search_input, drift recorded 2026-09-18T22:09:31) — the heal mechanism baked a spelling drift into the ontology, so identity drift and label drift must be decoupled (P0-2: label demoted to display attribute). Auto-healing within the baseline is the intended policy (initial discovery is never perfect — live evidence wins); this entry marks its boundary: the heal copies the live label verbatim, typos included.',
  },
];

/**
 * Bottom-line batch verdict (evidence class 2 — frozen session snapshot):
 * the "UI Drift Recovery" batch reran the hardest 83 cases (51 previously
 * failed + 32 never run) against the live app. Failure attribution counts each
 * failed case once by its dominant root cause (generation design vs element
 * resolution vs verify expectations vs unclassified).
 */
export const BOTTOM_LINE = {
  asOf: '2026-09-19',
  batchId: 'b5a1efdf',
  suiteName: 'UI Drift Recovery',
  totalCases: 212,
  passedCases: 152,
  passRate: 71.7,
  freshPool: 83,
  freshPassed: 23,
  freshFailed: 60,
  attrGeneration: 26,
  attrElement: 23,
  attrVerify: 7,
  attrUnclassified: 4,
} as const;

