/**
 * Pure helpers for the OntologyBrowser write-permission display layer
 * (permission-matrix Phase P0). Display ONLY — never a gate/generation input.
 *
 * Field names mirror build_write_permissions_section() in
 * scripts/semantic_harness/_05_ontology/ontology_manager.py:
 *   write_permissions.pages[i]            → { page, state, evidence }
 *   write_permissions.flow_verdicts[i]    → { flow, entity, action, page,
 *                                             capability, verdict, notes }
 *   write_permissions.cross_flow_verdicts[i] → { flow, steps[], aggregate }
 */
import type {
  EntityPageRef,
  FlowVerdict,
  CrossFlowVerdict,
  PermissionEvidence,
  WritePermissionPage,
  WritePermissions,
} from '@/api/ontology';

// ─── Name normalization (case-insensitive page matching) ──────────────────

export const normalizePageName = (value?: string | null): string =>
  String(value ?? '').trim().toLowerCase();

// ─── Badge metadata (Fluent-consistent tag colors + labels) ───────────────

export const PAGE_STATE_META: Record<string, { color: string; icon: string; label: string }> = {
  probed_readonly_403: { color: 'red', icon: '🔒', label: '403 Read-only' },
  probed_write_noop: { color: 'orange', icon: '⚠️', label: 'Write-noop' },
  probed_writable: { color: 'green', icon: '✅', label: 'Writable' },
  drift_suspected: { color: 'gold', icon: '⚡', label: 'Drift Suspected' },
  unknown: { color: 'default', icon: '❓', label: 'Unknown' },
};

export const VERDICT_META: Record<string, { color: string; icon: string; label: string }> = {
  denied_403: { color: 'red', icon: '🔒', label: 'Will 403' },
  noop: { color: 'orange', icon: '⚠️', label: 'Silent no-op' },
  unknown: { color: 'default', icon: '❓', label: 'Pending probe' },
  allowed: { color: 'green', icon: '✅', label: 'Allowed' },
  'n/a': { color: 'default', icon: '—', label: 'n/a' },
};

// ─── Entity → matrix page matching ────────────────────────────────────────

export interface EntityPageState {
  pageName: string;
  state: string;
  evidence?: PermissionEvidence | null;
}

/**
 * Resolve each entity page reference against the matrix ``pages`` list.
 * Matching uses the entity's OWN page_name (case-insensitive exact); unmatched
 * pages resolve to ``unknown`` per spec (no heuristic guessing on the FE side —
 * the exact/+Page/+View fuzzy rules live in the backend _match_matrix_cell).
 * Phantom pages (no route) are skipped; an entity without page refs yields a
 * single ``unknown`` entry.
 */
export function matchEntityPageStates(
  entityPages: EntityPageRef[] | undefined,
  matrixPages: WritePermissionPage[] | undefined,
): EntityPageState[] {
  const refs = (entityPages || []).filter(
    (p) => !p.phantom && normalizePageName(p.page_name),
  );
  if (refs.length === 0) {
    return [{ pageName: '', state: 'unknown' }];
  }
  return refs.map((ref) => {
    const key = normalizePageName(ref.page_name);
    const hit = (matrixPages || []).find((mp) => normalizePageName(mp.page) === key);
    return {
      pageName: ref.page_name || '',
      state: hit?.state || 'unknown',
      evidence: hit?.evidence,
    };
  });
}

// ─── Flow verdict matching ────────────────────────────────────────────────

/**
 * Match a core flow against ``flow_verdicts``: by flow name first (the
 * backend emits one entry per core_flow keyed by name), then by
 * entity+action as a fallback for renamed flows.
 */
export function matchFlowVerdict(
  wp: WritePermissions | null | undefined,
  flow: { name?: string; entity?: string; action?: string },
): FlowVerdict | undefined {
  const verdicts = wp?.flow_verdicts || [];
  const nameKey = normalizePageName(flow.name);
  if (nameKey) {
    const byName = verdicts.find((v) => normalizePageName(v.flow) === nameKey);
    if (byName) return byName;
  }
  const entityKey = normalizePageName(flow.entity);
  const actionKey = normalizePageName(flow.action);
  if (entityKey || actionKey) {
    return verdicts.find(
      (v) =>
        (!entityKey || normalizePageName(v.entity) === entityKey) &&
        (!actionKey || normalizePageName(v.action) === actionKey),
    );
  }
  return undefined;
}

/** Match a cross-object flow by its id. */
export function matchCrossFlowVerdict(
  wp: WritePermissions | null | undefined,
  flowId?: string,
): CrossFlowVerdict | undefined {
  const list = wp?.cross_flow_verdicts || [];
  const key = normalizePageName(flowId);
  if (!key) return undefined;
  return list.find((c) => normalizePageName(c.flow) === key);
}

/** Find a matrix page row by page name (case-insensitive exact). */
export function findMatrixPage(
  wp: WritePermissions | null | undefined,
  pageName?: string,
): WritePermissionPage | undefined {
  const pages = wp?.pages || [];
  const key = normalizePageName(pageName);
  if (!key) return undefined;
  return pages.find((p) => normalizePageName(p.page) === key);
}

// ─── Overview health stats ────────────────────────────────────────────────

export interface PermissionHealth {
  version: string;
  generatedAt: string;
  /** Max evidence timestamp across pages (ISO strings sort lexicographically). */
  lastProbeAt: string;
  counts: {
    readonly403: number;
    writeNoop: number;
    writable: number;
    unknown: number;
    driftSuspected: number;
    total: number;
  };
}

export function computePermissionHealth(
  wp: WritePermissions | null | undefined,
): PermissionHealth {
  const counts = {
    readonly403: 0,
    writeNoop: 0,
    writable: 0,
    unknown: 0,
    driftSuspected: 0,
    total: 0,
  };
  let lastProbeAt = '';
  for (const p of wp?.pages || []) {
    counts.total += 1;
    switch (p.state) {
      case 'probed_readonly_403':
        counts.readonly403 += 1;
        break;
      case 'probed_write_noop':
        counts.writeNoop += 1;
        break;
      case 'probed_writable':
        counts.writable += 1;
        break;
      case 'drift_suspected':
        counts.driftSuspected += 1;
        break;
      default:
        counts.unknown += 1;
    }
    const ts = String(p.evidence?.timestamp || '').trim();
    if (ts > lastProbeAt) lastProbeAt = ts;
  }
  return {
    version: String(wp?.version || ''),
    generatedAt: String(wp?.generated_at || ''),
    lastProbeAt,
    counts,
  };
}

// ─── CQ-style permission questions (perm-cq-{n}, domain="permission") ─────

const ACTION_LABELS: Record<string, string> = {
  create: 'create',
  edit: 'edit',
  update: 'update',
  delete: 'delete',
  submit: 'submit',
  import: 'import',
  export: 'export',
  add: 'add',
  remove: 'remove',
  write: 'write data',
};

const VERDICT_ANSWER: Record<string, string> = {
  allowed: 'Yes — probed writable.',
  denied_403: 'No — 403 read-only, writes are rejected.',
  noop: 'Silent failure — write succeeds but nothing changes (probe-verified no-op).',
  unknown: 'Not probed yet — Phase P1 pending.',
};

const STATE_TO_VERDICT: Record<string, string> = {
  probed_readonly_403: 'denied_403',
  probed_write_noop: 'noop',
  probed_writable: 'allowed',
  unknown: 'unknown',
  drift_suspected: 'unknown',
};

export interface PermissionCq {
  cq_id: string;
  domain: 'permission';
  question: string;
  /** English question template (legacy key name kept for compatibility). */
  question_zh: string;
  answer: string;
  page: string;
  entity: string;
  action: string;
  verdict: string;
  evidence?: PermissionEvidence | null;
}

/** Derive a page-level question from one (page, action, entity) tuple. */
function buildCq(page: string, action: string, entity: string, verdict: string, evidence?: PermissionEvidence | null): Omit<PermissionCq, 'cq_id' | 'domain'> {
  const entityLabel = entity || page.replace(/(page|view)$/i, '') || page;
  const actionLabel = ACTION_LABELS[action] || action;
  return {
    question: `Can the test account ${action} a ${entityLabel} on ${page}?`,
    question_zh: `Can the test account ${actionLabel} ${entityLabel} on ${page}?`,
    answer: VERDICT_ANSWER[verdict] || VERDICT_ANSWER.unknown,
    page,
    entity: entityLabel,
    action,
    verdict,
    evidence,
  };
}

/**
 * Derive CQ-style permission questions: one per (page, action) write surface.
 * Seeded from flow_verdicts (drop verdict "n/a" — no write action derivable),
 * then evidence-backed non-writable pages without flow coverage get a generic
 * "write data" question so every probe-blocked page stays visible.
 */
export function buildPermissionCqs(wp: WritePermissions | null | undefined): PermissionCq[] {
  const seen = new Set<string>();
  const rows: Omit<PermissionCq, 'cq_id' | 'domain'>[] = [];

  for (const fv of wp?.flow_verdicts || []) {
    const action = String(fv.action || '').trim().toLowerCase();
    const page = String(fv.page || '').trim();
    if (!action || !page || fv.verdict === 'n/a') continue;
    const key = `${normalizePageName(page)}|${action}`;
    if (seen.has(key)) continue;
    seen.add(key);
    const matrixPage = findMatrixPage(wp, page);
    rows.push(buildCq(page, action, String(fv.entity || ''), String(fv.verdict), matrixPage?.evidence));
  }

  // Pages already covered by a flow-derived question don't need a generic one.
  const coveredPages = new Set([...seen].map((k) => k.split('|')[0]));
  for (const p of wp?.pages || []) {
    const state = String(p.state || '');
    if (state === 'probed_writable' || state === 'unknown') continue;
    if (coveredPages.has(normalizePageName(p.page))) continue;
    seen.add(`${normalizePageName(p.page)}|write`);
    rows.push(buildCq(p.page, 'write', '', STATE_TO_VERDICT[state] || 'unknown', p.evidence));
  }

  return rows.map((row, i) => ({ ...row, cq_id: `perm-cq-${i + 1}`, domain: 'permission' as const }));
}

// ─── Flow → case linking (client-side, page-based) ────────────────────────

/** Minimal case projection used for page-based linking. */
export interface LinkedCase {
  id: string;
  name: string;
  module: string;
}

/**
 * Match cases to flow pages via the case ``Module`` field (case-insensitive;
 * bidirectional substring so "Dictionary" modules match "DictionaryPage" cells
 * and vice versa).
 */
export function matchCasesByPage(cases: LinkedCase[], pages: (string | undefined)[]): LinkedCase[] {
  const keys = pages.map((p) => normalizePageName(p)).filter(Boolean);
  if (keys.length === 0) return [];
  return cases.filter((c) => {
    const m = normalizePageName(c.module);
    if (!m) return false;
    return keys.some((k) => m === k || m.includes(k) || k.includes(m));
  });
}
