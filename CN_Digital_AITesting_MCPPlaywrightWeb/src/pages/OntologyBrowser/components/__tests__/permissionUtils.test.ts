/**
 * Unit tests for the OntologyBrowser permission display helpers
 * (permission-matrix Phase P0 — PermissionBadge / PermissionHealthCard data
 * layer). Pure-function tests per repo convention (vitest environment: node).
 */
import { describe, expect, it } from 'vitest';
import {
  buildPermissionCqs,
  computePermissionHealth,
  matchCasesByPage,
  matchEntityPageStates,
  matchFlowVerdict,
  type LinkedCase,
} from '../permissionUtils';
import type { WritePermissions } from '@/api/ontology';

const WP: WritePermissions = {
  version: 'p0-seed',
  generated_at: '2026-09-08T10:00:00Z',
  accounts: { tester: { role: 'read_only' } },
  pages: [
    {
      page: 'DictionaryPage',
      state: 'probed_readonly_403',
      evidence: { artifact: 'probes/dictionary_403.json', timestamp: '2026-09-05T08:00:00Z' },
    },
    {
      page: 'ReferencePage',
      state: 'probed_write_noop',
      evidence: { artifact: 'probes/reflib_noop.json', timestamp: '2026-09-08T09:30:00Z' },
    },
    { page: 'DashboardPage', state: 'unknown', evidence: null },
  ],
  flow_verdicts: [
    {
      flow: 'Create Reference',
      entity: 'Reference',
      action: 'create',
      page: 'ReferencePage',
      capability: 'probed_write_noop',
      verdict: 'noop',
    },
    {
      flow: 'Browse Dictionary',
      entity: 'Dictionary',
      action: '',
      page: 'DictionaryPage',
      capability: 'probed_readonly_403',
      verdict: 'n/a',
    },
  ],
  cross_flow_verdicts: [],
};

describe('computePermissionHealth', () => {
  it('tallies the four states + picks the max evidence timestamp as last probe', () => {
    const health = computePermissionHealth(WP);
    expect(health.counts).toEqual({
      readonly403: 1,
      writeNoop: 1,
      writable: 0,
      unknown: 1,
      driftSuspected: 0,
      total: 3,
    });
    expect(health.lastProbeAt).toBe('2026-09-08T09:30:00Z');
    expect(health.version).toBe('p0-seed');
  });

  it('returns zeroed counts (not a crash) for a missing matrix', () => {
    const health = computePermissionHealth(null);
    expect(health.counts.total).toBe(0);
    expect(health.lastProbeAt).toBe('');
  });
});

describe('matchEntityPageStates', () => {
  it('matches entity page refs case-insensitively and falls back to unknown', () => {
    const states = matchEntityPageStates(
      [{ page_name: 'dictionarypage' }, { page_name: 'GhostPage' }],
      WP.pages,
    );
    expect(states).toHaveLength(2);
    expect(states[0]).toMatchObject({ state: 'probed_readonly_403', pageName: 'dictionarypage' });
    expect(states[1]).toMatchObject({ state: 'unknown' });
  });

  it('yields a single unknown entry for entities without page refs / phantom only', () => {
    expect(matchEntityPageStates(undefined, WP.pages)).toEqual([{ pageName: '', state: 'unknown' }]);
    expect(matchEntityPageStates([{ page_name: 'X', phantom: true }], WP.pages)).toEqual([
      { pageName: '', state: 'unknown' },
    ]);
  });
});

describe('matchFlowVerdict + buildPermissionCqs', () => {
  it('matches flows by name (case-insensitive) with an entity+action fallback', () => {
    expect(matchFlowVerdict(WP, { name: 'create reference' })?.verdict).toBe('noop');
    expect(
      matchFlowVerdict(WP, { name: 'Renamed Flow', entity: 'Reference', action: 'create' })?.verdict,
    ).toBe('noop');
    expect(matchFlowVerdict(WP, { name: 'Missing' })).toBeUndefined();
  });

  it('derives perm-cq-{n} questions, skips n/a verdicts and dedupes pages', () => {
    const cqs = buildPermissionCqs(WP);
    // flow-derived: "Create Reference" (noop); n/a flow skipped.
    // page-derived: DictionaryPage (403, no flow coverage) added with generic write action.
    expect(cqs.map((c) => c.cq_id)).toEqual(['perm-cq-1', 'perm-cq-2']);
    expect(cqs[0]).toMatchObject({
      domain: 'permission',
      page: 'ReferencePage',
      action: 'create',
      verdict: 'noop',
    });
    expect(cqs[0].question).toBe('Can the test account create a Reference on ReferencePage?');
    expect(cqs[1]).toMatchObject({ page: 'DictionaryPage', verdict: 'denied_403' });
  });

  it('links cases by page/module bidirectional substring', () => {
    const cases: LinkedCase[] = [
      { id: '1', name: 'Create dictionary entry', module: 'Dictionary' },
      { id: '2', name: 'RefLib smoke', module: 'referencepage' },
      { id: '3', name: 'Unrelated', module: 'BillingPage' },
    ];
    const linked = matchCasesByPage(cases, ['DictionaryPage', 'GhostPage']);
    expect(linked.map((c) => c.id)).toEqual(['1']);
  });
});
