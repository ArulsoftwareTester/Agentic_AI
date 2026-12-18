/**
 * Source-contract tests for RunResultsPanel.tsx precheck flag rows.
 *
 * Why a source-contract test (not a render test):
 *   - vitest config uses `environment: 'node'` (no jsdom). Rendering
 *     RunResultsPanel would require antd + axios + react-router mocks —
 *     overkill for verifying that the advisory precheck flag + repair-queue
 *     evidence rows are wired to the right data contract.
 *   - This test asserts the invariants directly on the source file, following
 *     the same convention as TestCaseHarnessBar.source-contract.test.ts.
 *
 * Contracts under test (spec: repair-cases-only-pipeline-drop-gates,
 * subtask 5.3 — repair-queue HUMAN consumer):
 *
 *  1. The precheck flag block renders read-only rows inside the existing
 *     verification-results card (RunResultsPanel) — no new page/route, no
 *     action buttons, no state mutation.
 *
 *  2. Data contract matches the backend detail JSON (GetTestcase →
 *     TestCaseModel): PrecheckResult / PrecheckFailedStep /
 *     PrecheckFailedReason / PrecheckRepairEntries (PascalCase C# props).
 *
 *  3. Repair entries mirror the Python repair_queue.json artifact verbatim
 *     (snake_case): stage / root_cause / evidence / suggested_fix / fixable /
 *     last_verified, with static evidence {file, lines, excerpt} and probe
 *     evidence {probe, target, expected, actual, timestamp}.
 *
 *  4. Rendering is defensive and conditional: nothing shows for clean /
 *     not_run cases; entry fields may be absent (legacy rows).
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

const COMPONENT_PATH = join(__dirname, '..', 'RunResultsPanel.tsx');
const SOURCE = readFileSync(COMPONENT_PATH, 'utf-8');

describe('RunResultsPanel precheck flag rows source contract', () => {
  it('component file exists and is non-empty', () => {
    expect(SOURCE.length).toBeGreaterThan(1000);
  });

  it('renders the read-only precheck flag block inside the panel', () => {
    expect(SOURCE).toContain('PrecheckFlagRows');
    expect(SOURCE).toContain('Precheck Result');
    // Mounted inside the existing panel's render tree (not a separate page).
    expect(SOURCE).toMatch(/return \(\s*<>[\s\S]*?<PrecheckFlagRows detail=\{detail\} \/>/);
  });

  it('binds the backend detail JSON contract (PascalCase C# props)', () => {
    expect(SOURCE).toContain('detail?.PrecheckResult');
    expect(SOURCE).toContain('detail?.PrecheckFailedStep');
    expect(SOURCE).toContain('detail?.PrecheckFailedReason');
    expect(SOURCE).toContain('detail?.PrecheckRepairEntries');
  });

  it('renders repair-queue entry fields with artifact snake_case keys', () => {
    expect(SOURCE).toContain('entry.stage');
    expect(SOURCE).toContain('entry.root_cause');
    expect(SOURCE).toContain('entry.suggested_fix');
    expect(SOURCE).toContain('entry.fixable');
    expect(SOURCE).toContain('entry.last_verified');
    // Static evidence: {type: "static", file, lines, excerpt}.
    expect(SOURCE).toContain("ev?.type === 'static'");
    expect(SOURCE).toContain('formatStaticLocation');
    expect(SOURCE).toContain('ev.excerpt');
    // Probe evidence: {type: "probe", probe, target, expected, actual, timestamp}.
    expect(SOURCE).toContain("ev?.type === 'probe'");
    expect(SOURCE).toContain('ev.expected');
    expect(SOURCE).toContain('ev.actual');
    expect(SOURCE).toContain('ev.timestamp');
  });

  it('is conditional and defensive — nothing renders for clean cases', () => {
    // Show gate: only failed verdict OR present entries produce rows.
    expect(SOURCE).toMatch(/verdict !== 'failed' && entries\.length === 0\) return null/);
    // Entries must be an Array before use (legacy/absent-safe).
    expect(SOURCE).toMatch(/Array\.isArray\(detail\?\.PrecheckRepairEntries\)/);
    // fixable labels are the two spec values only.
    expect(SOURCE).toMatch(/entry\.fixable === 'cases_only'/);
    expect(SOURCE).toMatch(/'source-driven'/);
  });

  it('is read-only — no action handlers or inputs in the precheck block', () => {
    // The PrecheckFlagRows component must not contain any interactive
    // element or handler (read-only display contract). The slice covers
    // only the flag block, not the rest of the panel below it.
    const start = SOURCE.indexOf('const PrecheckFlagRows');
    const end = SOURCE.indexOf('interface WriteBackStatus');
    const block = SOURCE.slice(start, end > start ? end : undefined);
    expect(block).not.toMatch(/onClick|onChange|Button|Input|Checkbox|Switch|Modal/);
  });
});
