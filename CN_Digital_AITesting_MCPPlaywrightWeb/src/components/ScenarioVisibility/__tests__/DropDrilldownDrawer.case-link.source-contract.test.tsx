/**
 * Source-contract tests for the drawer→modal case-link chain.
 *
 * Why a source-contract test (not a render test):
 *   vitest config uses `environment: 'node'` (no jsdom). Rendering the drawer
 *   would require jsdom + @testing-library/react + antd mocks — overkill for
 *   a behavior contract. These tests assert invariants directly on the source
 *   files, following the established repo convention (see
 *   PipelineRunReportBlock.test.tsx and ElementRegistryDrawer.test.tsx header
 *   comments). The lib-layer behavior itself (which ids are synthetic) is
 *   covered behaviorally in lib.dropId.test.ts.
 *
 * Contracts under test (fix from verification round, spec tasks.md 7.5):
 *   1. DropDrilldownDrawer accepts an optional onOpenCase prop.
 *   2. Real case ids render as a link Button whose onClick calls onOpenCase(c);
 *      synthetic ids (journey_skip "flow …" / fault_skip "page …") stay plain
 *      text — guarded by `onOpenCase && !isSyntheticDropId(c)`.
 *   3. The drawer imports isSyntheticDropId from './lib'.
 *   4. Banner data reads (pipeline_run_report.json / case_semantic_audit.json)
 *      pass `{ full: true }` — both files exceed the MCP endpoint's 50KB
 *      default truncation, which previously rendered the banner as "—".
 *   5. index.tsx wires onOpenCase from the drawer to the JourneyDetailModal
 *      (setJourneyCase + setJourneyOpen, modal gets caseName/open).
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

const DIR = join(__dirname, '..');
const DRAWER = readFileSync(join(DIR, 'DropDrilldownDrawer.tsx'), 'utf-8');
const INDEX = readFileSync(join(DIR, 'index.tsx'), 'utf-8');
const LIB = readFileSync(join(DIR, 'lib.ts'), 'utf-8');

/**
 * Extract a self-closing JSX element's full text (<Name … />). Both wired
 * components in index.tsx are self-closing multi-line elements, and their
 * props contain no nested '/>' sequences, so first-'./>' matching is exact.
 */
function extractSelfClosingJsx(source: string, tagName: string): string {
  const startIdx = source.indexOf(`<${tagName}`);
  if (startIdx === -1) return '';
  const endIdx = source.indexOf('/>', startIdx);
  return endIdx === -1 ? '' : source.slice(startIdx, endIdx + 2);
}

describe('DropDrilldownDrawer — onOpenCase prop contract', () => {
  it('accepts an optional onOpenCase: (caseName: string) => void prop', () => {
    expect(DRAWER).toContain('onOpenCase?: (caseName: string) => void');
    expect(DRAWER).toMatch(/\{ open, onClose, project, scenarioId, stageName, onOpenCase \}/);
  });

  it('imports isSyntheticDropId from ./lib', () => {
    expect(DRAWER).toMatch(/import\s*\{[^}]*isSyntheticDropId[^}]*\}\s*from\s*'\.\/lib'/);
    expect(LIB).toContain('export const isSyntheticDropId');
  });

  it('renders real case ids as a link Button calling onOpenCase(c)', () => {
    expect(DRAWER).toContain('onOpenCase && !isSyntheticDropId(c)');
    expect(DRAWER).toContain("type=\"link\"");
    expect(DRAWER).toContain('onClick={() => onOpenCase(c)}');
  });

  it('synthetic ids fall back to the plain-text div branch', () => {
    // The ternary's else branch keeps the original non-clickable div.
    expect(DRAWER).toContain(
      '<div key={c} style={{ fontSize: 12, padding: \'1px 0\', color: \'#333\' }}>',
    );
  });

  it('isSyntheticDropId only treats "flow "/"page "-prefixed ids as synthetic', () => {
    expect(LIB).toContain(
      'export const isSyntheticDropId = (id: string): boolean => /^(flow|page) /.test(id);',
    );
  });
});

describe('DropDrilldownDrawer — full-payload artifact reads (banner fix)', () => {
  // Split the drawer source into per-call chunks (one chunk per
  // useHarnessArtifact<...>(…) invocation) so assertions cannot leak from one
  // call's options into the next call's window.
  const calls = DRAWER.split(/useHarnessArtifact</)
    .slice(1)
    .map((chunk) => chunk.slice(0, chunk.indexOf(');')));
  const callFor = (artifact: string) =>
    calls.find((c) => c.includes(`'${artifact}'`)) ?? '';

  it('every useHarnessArtifact call references exactly one known artifact', () => {
    expect(calls).toHaveLength(7);
    expect(callFor('pipeline_run_report.json')).not.toBe('');
  });

  it('reads pipeline_run_report.json and case_semantic_audit.json with { full: true }', () => {
    for (const artifact of ['pipeline_run_report.json', 'case_semantic_audit.json']) {
      expect(callFor(artifact), artifact).toContain('{ full: true }');
    }
  });

  it('still reads the small artifacts without full (default 50KB is sufficient)', () => {
    for (const artifact of [
      'stage_funnel.json',
      'supervision_report.json',
      'rejected_cases.json',
      'journey_skip_records.json',
      'fault_skip_records.json',
    ]) {
      expect(callFor(artifact), artifact).not.toContain('{ full: true }');
    }
  });
});

describe('index.tsx — drawer → JourneyDetailModal wiring', () => {
  const drawerJsx = extractSelfClosingJsx(INDEX, 'DropDrilldownDrawer');
  const modalJsx = extractSelfClosingJsx(INDEX, 'JourneyDetailModal');

  it('passes onOpenCase to DropDrilldownDrawer', () => {
    expect(drawerJsx).toContain('onOpenCase={(caseName) => {');
    expect(drawerJsx).toContain('setJourneyCase(caseName);');
    expect(drawerJsx).toContain('setJourneyOpen(true);');
  });

  it('JourneyDetailModal is mounted with caseName={journeyCase} and open={journeyOpen}', () => {
    expect(modalJsx).toContain('caseName={journeyCase}');
    expect(modalJsx).toContain('open={journeyOpen}');
    expect(modalJsx).toContain('onClose={() => setJourneyOpen(false)}');
  });

  it('closing the drawer only resets drilldown — modal state untouched', () => {
    // The drawer's own onClose must reset drilldown ONLY; setJourneyOpen
    // legitimately appears in onOpenCase (opening the modal is the feature).
    const onCloseProp = drawerJsx.match(/onClose=\{\(\) => \w+\([^)]*\)\}/)?.[0] ?? '';
    expect(onCloseProp).toBe('onClose={() => setDrilldown(null)}');
  });
});
