/**
 * Behavioral tests for the drawer→modal case-link chain (lib layer).
 *
 * Spec: visualize-complex-scenario-process ADD 3 — "从矩阵行和钻取抽屉均可打开
 * 弹窗". The DropDrilldownDrawer renders a dropped case id as a clickable link
 * (opening JourneyDetailModal) only when `isSyntheticDropId(id)` is false.
 *
 * The critical invariant is CROSS-FUNCTION: `collectDrops` synthesises display
 * ids for journey_skip / fault_skip records with "flow " / "page " prefixes,
 * and `isSyntheticDropId` must flag exactly those (and nothing else). If
 * either side changes its format without the other, real case names would
 * either become unclickable or synthetic ids would open a modal that can
 * never resolve — these tests catch both drift directions.
 *
 * lib.ts is pure (no React / antd), so it is imported and tested directly
 * (same style as verdictDisplay.test.ts).
 */
import { describe, it, expect } from 'vitest';
import { collectDrops, groupDrops, isSyntheticDropId } from '../lib';
import type {
  FaultSkipRecord,
  JourneySkipRecord,
  StageFunnel,
  SupervisionReport,
} from '../types';

describe('isSyntheticDropId', () => {
  it('flags journey_skip display ids ("flow A → B (SID)")', () => {
    expect(isSyntheticDropId('flow DealView → RfpAnalyzerPage (P70)')).toBe(true);
    expect(isSyntheticDropId('flow DealView → CreateDealInput (P70)')).toBe(true);
  });

  it('flags unattributed journey_skip display ids', () => {
    expect(isSyntheticDropId('flow (unattributed) (P70)')).toBe(true);
  });

  it('flags fault_skip display ids ("page X (SID)")', () => {
    expect(isSyntheticDropId('page DictionaryPage (P59)')).toBe(true);
    expect(isSyntheticDropId('page (unattributed) (P59)')).toBe(true);
  });

  it('does NOT flag real case names', () => {
    // Real case_name values from generated_cases_v2_resolved.json / funnel drops.
    expect(isSyntheticDropId('🗂️ Deals - Full-Lifecycle Journey (P70)')).toBe(false);
    expect(isSyntheticDropId('New Deal - Form Submit + Verify (P10) - RFP Deadline')).toBe(false);
    expect(isSyntheticDropId('⚙️Configuration - Delete Entity (P3) - Delete #4')).toBe(false);
  });

  it('does NOT flag ids that merely CONTAIN the words flow/page', () => {
    expect(isSyntheticDropId('Deals flow overview (P1)')).toBe(false);
    expect(isSyntheticDropId('Settings page submit (P2)')).toBe(false);
  });

  it('handles empty and whitespace-only strings', () => {
    expect(isSyntheticDropId('')).toBe(false);
    expect(isSyntheticDropId('flow ')).toBe(true); // prefix present → synthetic
    expect(isSyntheticDropId('page')).toBe(false); // no trailing space → not the prefix
  });
});

// ─── Cross-contract: collectDrops output ⊆ / ⊄ isSyntheticDropId ────────────

const funnel: StageFunnel = {
  stages: [
    {
      name: 'dry_run_engine',
      dropped: [
        {
          case_id: '🗂️ Deals - Full-Lifecycle Journey (P70)',
          reason: 'dry_run_failed: Rejected by case_quality_gate: has_verify_step',
        },
      ],
    },
  ],
};

const supervision: SupervisionReport = {
  checks: [
    {
      check_name: 'core_steps_complete',
      passed: false,
      severity: 'reject',
      failed_cases: ['New Deal - Form Submit + Verify (P10) - RFP Deadline'],
    },
  ],
};

const journeySkips: JourneySkipRecord[] = [
  { scenario_id: 'P70', parent_page: 'DealView', child_page: 'RfpAnalyzerPage', reason: 'unresolvable_flow_pages' },
  { scenario_id: 'P70', reason: 'unresolvable_flow_pages' }, // unattributed variant
];

const faultSkips: FaultSkipRecord[] = [
  { scenario_id: 'P59', page: 'DictionaryPage', reason: 'wall_only_no_privileged_role' },
  { scenario_id: 'P59', reason: 'skipped' }, // unattributed variant
];

describe('collectDrops ↔ isSyntheticDropId prefix contract', () => {
  it('every journey_skip / fault_skip entry is flagged synthetic (never opens the modal)', () => {
    const entries = collectDrops(null, null, null, null, journeySkips, faultSkips);
    expect(entries).toHaveLength(4);
    for (const e of entries) {
      expect(isSyntheticDropId(e.caseId)).toBe(true);
    }
  });

  it('journey_skip / fault_skip caseIds follow the exact "flow "/"page " display format', () => {
    const entries = collectDrops(null, null, null, null, journeySkips, faultSkips);
    expect(entries.map((e) => e.caseId)).toEqual([
      'flow DealView → RfpAnalyzerPage (P70)',
      'flow (unattributed) (P70)',
      'page DictionaryPage (P59)',
      'page (unattributed) (P59)',
    ]);
  });

  it('NO stage_funnel / supervision entry is flagged synthetic (always linkable)', () => {
    const entries = collectDrops(funnel, supervision, null, null, null, null);
    expect(entries.length).toBeGreaterThanOrEqual(2);
    for (const e of entries) {
      expect(isSyntheticDropId(e.caseId)).toBe(false);
    }
  });

  it('grouping keeps synthetic and real ids in separate reason buckets', () => {
    const all = collectDrops(funnel, supervision, null, null, journeySkips, faultSkips);
    const groups = groupDrops(all);
    const journeyGroup = groups.find((g) => g.groupKey === 'journey_skip:unresolvable_flow_pages');
    const funnelGroup = groups.find((g) => g.groupKey.startsWith('dry_run_failed'));
    expect(journeyGroup).toBeDefined();
    expect(journeyGroup!.caseIds.every((c) => isSyntheticDropId(c))).toBe(true);
    expect(funnelGroup).toBeDefined();
    expect(funnelGroup!.caseIds.every((c) => !isSyntheticDropId(c))).toBe(true);
  });
});
