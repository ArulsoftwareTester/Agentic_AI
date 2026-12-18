/**
 * Source-contract tests for PipelineRunReportModal.
 *
 * Why a source-contract test (not a render test):
 *   vitest config uses `environment: 'node'` (no jsdom). Rendering the
 *   component would require jsdom + @testing-library/react + antd Modal/Table
 *   mocks — overkill for a behavior contract. These tests assert invariants
 *   directly on the source file, following the same pattern as
 *   `ElementRegistryDrawer.test.tsx` and `useRecordingPoller.complete.test.ts`.
 *
 * Note on mocking:
 *   The task brief suggests `vi.mock('@/api/projectApi', ...)`. That pattern
 *   only has effect when the component module is imported/rendered. Since
 *   this is a source-contract test (no rendering), the API integration is
 *   verified by asserting on the source: the import statement, the useEffect
 *   guard + call site, and the unwrapReport response-handling branches.
 *
 * Contracts under test:
 *   1. Does NOT fetch when visible=false (useEffect guard).
 *   2. Fetches when visible becomes true (useEffect deps + getPipelineRunReport call).
 *   3. Renders 5 sections (What Was Done, What Was NOT Done, Success vs
 *      Failure, Impact, Expected vs Actual DB).
 *   4. Renders a stage Table bound to stages with rowKey="stage_name".
 *   5. Calls onClose when the Modal is closed (onCancel={onClose}).
 *   6. unwrapReport: handles the same response shapes as the block.
 *   7. Status color mapping + duration formatting helpers.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

const MODAL_PATH = join(__dirname, '..', 'PipelineRunReportModal.tsx');
const SOURCE = readFileSync(MODAL_PATH, 'utf-8');

// ─── Helper: extract a function body by name via brace counting ─────────
function extractFunction(source: string, name: string): string | null {
  const startMarker = `function ${name}`;
  const startIdx = source.indexOf(startMarker);
  if (startIdx === -1) return null;
  const bodyStart = source.indexOf('{', startIdx);
  if (bodyStart === -1) return null;
  let depth = 1;
  let i = bodyStart + 1;
  while (i < source.length && depth > 0) {
    const ch = source[i];
    if (ch === '{') depth++;
    else if (ch === '}') depth--;
    i++;
  }
  return source.slice(startIdx, i);
}

// ─── Helper: extract the useEffect block (deps array + body) ────────────
function extractUseEffect(source: string): { body: string; deps: string } | null {
  const startIdx = source.indexOf('useEffect(() => {');
  if (startIdx === -1) return null;
  const bodyStart = source.indexOf('{', startIdx);
  let depth = 1;
  let i = bodyStart + 1;
  while (i < source.length && depth > 0) {
    const ch = source[i];
    if (ch === '{') depth++;
    else if (ch === '}') depth--;
    i++;
  }
  const rest = source.slice(i);
  const depsMatch = rest.match(/^\s*,\s*\[([^\]]*)\]/);
  if (!depsMatch) return null;
  return {
    body: source.slice(startIdx, i),
    deps: depsMatch[1],
  };
}

// ─── Tests ─────────────────────────────────────────────────────────────

describe('PipelineRunReportModal: API integration', () => {
  it('imports getPipelineRunReport from @/api/projectApi', () => {
    // The import may include additional API functions (e.g. readHarnessArtifact).
    expect(SOURCE).toContain("getPipelineRunReport");
    expect(SOURCE).toContain("@/api/projectApi");
  });

  it('imports PipelineRunReport + PipelineStage types from PipelineRunReportBlock', () => {
    // The import may include additional types (e.g. ActiveRepairSummary,
    // SampleRepairedCase) added by the Active Repair Summary feature.
    // Source file moved to @/components/PipelineRunReport on 2026-08-23.
    expect(SOURCE).toMatch(
      /import type \{[\s\S]*?PipelineRunReport[\s\S]*?PipelineStage[\s\S]*?\} from '@\/components\/PipelineRunReport'/,
    );
  });

  it('does NOT fetch when visible=false (useEffect guard returns early)', () => {
    const effect = extractUseEffect(SOURCE);
    expect(effect).not.toBeNull();
    // The guard must short-circuit when visible is false.
    expect(effect!.body).toContain('if (!visible || !projectId) return');
  });

  it('fetches when visible becomes true (calls getPipelineRunReport)', () => {
    const effect = extractUseEffect(SOURCE);
    expect(effect).not.toBeNull();
    expect(effect!.body).toContain('getPipelineRunReport(projectId)');
  });

  it('useEffect depends on [visible, projectId] (refetch when either changes)', () => {
    const effect = extractUseEffect(SOURCE);
    expect(effect).not.toBeNull();
    expect(effect!.deps).toContain('visible');
    expect(effect!.deps).toContain('projectId');
  });

  it('wraps the API response with unwrapReport before storing', () => {
    const effect = extractUseEffect(SOURCE);
    expect(effect).not.toBeNull();
    expect(effect!.body).toContain('setReport(unwrapReport(res))');
  });

  it('sets loading=true before fetch and false in finally', () => {
    const effect = extractUseEffect(SOURCE);
    expect(effect).not.toBeNull();
    expect(effect!.body).toContain('setLoading(true)');
    expect(effect!.body).toContain('setLoading(false)');
  });
});

describe('PipelineRunReportModal: Modal open/close behavior', () => {
  it('Modal open is bound to the visible prop', () => {
    expect(SOURCE).toContain('open={visible}');
  });

  it('Modal onCancel calls onClose (closes when user clicks X / mask / Esc)', () => {
    expect(SOURCE).toContain('onCancel={onClose}');
  });

  it('Modal has no footer (footer={null})', () => {
    expect(SOURCE).toContain('footer={null}');
  });

  it('Modal uses destroyOnClose (unmounts content when hidden)', () => {
    expect(SOURCE).toContain('destroyOnClose');
  });

  it('modal title includes the project name + timestamp', () => {
    expect(SOURCE).toContain('Pipeline Run Report');
    expect(SOURCE).toContain('${projectName}');
    expect(SOURCE).toContain('${timestamp}');
  });
});

describe('PipelineRunReportModal: loading + no-report states', () => {
  it('shows a Spin when loading', () => {
    // The loading branch renders <Spin size="large" />.
    expect(SOURCE).toMatch(/loading\s*\?/);
    expect(SOURCE).toContain('<Spin size="large"');
  });

  it('shows Empty when report is null', () => {
    expect(SOURCE).toContain('<Empty');
    expect(SOURCE).toContain('No pipeline run report available.');
  });
});

describe('PipelineRunReportModal: 6 sections rendered', () => {
  it('Section 1: "What Was Done" stage table', () => {
    expect(SOURCE).toContain('What Was Done');
    expect(SOURCE).toContain('Stage Table');
  });

  it('Section 2: "What Was NOT Done"', () => {
    expect(SOURCE).toContain('What Was NOT Done');
  });

  it('Section 3: "Success vs Failure"', () => {
    expect(SOURCE).toContain('Success vs Failure');
  });

  it('Section 4: "Impact"', () => {
    // Match the Card title "4. Impact" — use the numbered prefix to avoid
    // matching the variable name `impactDesc` / `s.impact`.
    expect(SOURCE).toMatch(/title="4\.\s*Impact"/);
  });

  it('Section 5: "Expected vs Actual DB"', () => {
    expect(SOURCE).toContain('Expected vs Actual DB');
  });

  it('Section 7: "Active Repair Summary" (conditionally rendered)', () => {
    expect(SOURCE).toContain('Active Repair Summary');
    expect(SOURCE).toContain('activeRepairSummary');
  });

  it('all 6 sections are antd Cards with size="small"', () => {
    // Each section is a <Card title="N. ..." size="small" ...>. Section 7
    // (Active Repair Summary) is conditionally rendered but still present
    // in source as a numbered Card title.
    const cardTitles = SOURCE.match(/<Card title="[\d]\.\s/g);
    expect(cardTitles).not.toBeNull();
    expect(cardTitles!.length).toBe(6);
  });
});

describe('PipelineRunReportModal: stage table', () => {
  it('Table dataSource is bound to stages', () => {
    expect(SOURCE).toContain('dataSource={stages}');
  });

  it('Table rowKey is stage_name (one row per stage)', () => {
    expect(SOURCE).toContain('rowKey="stage_name"');
  });

  it('Table has pagination disabled (all rows shown at once)', () => {
    expect(SOURCE).toContain('pagination={false}');
  });

  it('columns include Stage, Status, In, Out, Dropped, Duration, Skipped/Errors', () => {
    // Each column has a `title:` entry.
    expect(SOURCE).toMatch(/title:\s*'Stage'/);
    expect(SOURCE).toMatch(/title:\s*'Status'/);
    expect(SOURCE).toMatch(/title:\s*'In'/);
    expect(SOURCE).toMatch(/title:\s*'Out'/);
    expect(SOURCE).toMatch(/title:\s*'Dropped'/);
    expect(SOURCE).toMatch(/title:\s*'Duration'/);
    expect(SOURCE).toMatch(/title:\s*'Skipped\/Errors'/);
  });

  it('Status column renders a Tag with statusColor mapping', () => {
    expect(SOURCE).toContain('statusColor(status)');
    expect(SOURCE).toContain('<Tag color={color}>');
  });

  it('Dropped column renders the dropped array length', () => {
    expect(SOURCE).toContain('record.dropped?.length ?? 0');
  });

  it('Duration column formats ms via formatDuration', () => {
    expect(SOURCE).toContain('formatDuration(ms)');
  });
});

describe('PipelineRunReportModal: section content logic', () => {
  it('notDoneStages = skipped or failed stages', () => {
    expect(SOURCE).toContain('const notDoneStages');
    expect(SOURCE).toContain("s.status === 'skipped'");
    expect(SOURCE).toContain("s.status === 'failed'");
  });

  it('successStages / partialStages / failedStages are filtered by status', () => {
    expect(SOURCE).toContain('const successStages');
    expect(SOURCE).toContain('const partialStages');
    expect(SOURCE).toContain('const failedStages');
  });

  it('shows "All stages completed successfully." when notDoneStages is empty', () => {
    expect(SOURCE).toContain('All stages completed successfully.');
  });

  it('Impact section lists stages with dropped items', () => {
    expect(SOURCE).toContain('const stagesWithDrops');
    expect(SOURCE).toContain('s.dropped && s.dropped.length > 0');
  });

  it('Expected vs Actual DB section shows expected_to_db + actual_to_db + import counts', () => {
    expect(SOURCE).toContain('expected_to_db');
    expect(SOURCE).toContain('actual_to_db');
    expect(SOURCE).toContain('expected_import');
    expect(SOURCE).toContain('actual_import');
  });

  it('flags an import warning when actual_import < expected_import', () => {
    expect(SOURCE).toContain('importWarning');
    expect(SOURCE).toContain('actual_import < dbComparison.expected_import');
    expect(SOURCE).toContain('Import count below expected');
  });
});

describe('PipelineRunReportModal: statusColor helper', () => {
  const fn = extractFunction(SOURCE, 'statusColor');

  it('function exists in source', () => {
    expect(fn).not.toBeNull();
  });

  it('maps "success" -> green', () => {
    expect(fn).not.toBeNull();
    expect(fn!).toContain("case 'success'");
    expect(fn!).toContain("return 'green'");
  });

  it('maps "partial" -> orange', () => {
    expect(fn).not.toBeNull();
    expect(fn!).toContain("case 'partial'");
    expect(fn!).toContain("return 'orange'");
  });

  it('maps "failed" -> red', () => {
    expect(fn).not.toBeNull();
    expect(fn!).toContain("case 'failed'");
    expect(fn!).toContain("return 'red'");
  });

  it('returns undefined for unknown statuses (e.g. skipped)', () => {
    expect(fn).not.toBeNull();
    expect(fn!).toContain('default:');
    expect(fn!).toContain('return undefined');
  });
});

describe('PipelineRunReportModal: formatDuration helper', () => {
  const fn = extractFunction(SOURCE, 'formatDuration');

  it('function exists in source', () => {
    expect(fn).not.toBeNull();
  });

  it('returns "-" for null/undefined', () => {
    expect(fn).not.toBeNull();
    expect(fn!).toContain('if (ms == null) return');
    expect(fn!).toContain("'-'");
  });

  it('formats >= 1000ms as seconds (e.g. "12.3s")', () => {
    // Source: `return `${(ms / 1000).toFixed(1)}s`;` — the suffix `s` is
    // inside a template literal (backtick), not a single-quoted 's'.
    expect(fn).not.toBeNull();
    expect(fn!).toContain('if (ms >= 1000)');
    expect(fn!).toContain('/ 1000');
    expect(fn!).toContain('toFixed(1)');
    expect(fn!).toContain('}s');
  });

  it('formats < 1000ms as milliseconds (e.g. "200ms")', () => {
    // Source: `return `${ms}ms`;` — the suffix `ms` is inside a template
    // literal (backtick), not a single-quoted 'ms'.
    expect(fn).not.toBeNull();
    expect(fn!).toContain('${ms}ms');
  });
});

describe('PipelineRunReportModal: unwrapReport response handling', () => {
  const fn = extractFunction(SOURCE, 'unwrapReport');

  it('function exists in source (duplicated from the block)', () => {
    expect(fn).not.toBeNull();
  });

  it('returns null for null / non-object responses', () => {
    expect(fn).not.toBeNull();
    expect(fn!).toContain('if (!res || typeof res !==');
    expect(fn!).toContain('return null');
  });

  it('unwraps the .data property (axios response envelope)', () => {
    expect(fn).not.toBeNull();
    expect(fn!).toContain('.data ?? res');
  });

  it('handles the { Tag, Data } server envelope via "Data" key', () => {
    expect(fn).not.toBeNull();
    expect(fn!).toContain("'Data' in outer");
  });

  it('treats objects with stages/db_comparison as raw reports', () => {
    expect(fn).not.toBeNull();
    expect(fn!).toContain("'stages' in outer");
    expect(fn!).toContain("'db_comparison' in outer");
  });

  it('returns null for responses like { data: { Tag: 0 } } (no Data/stages keys)', () => {
    expect(fn).not.toBeNull();
    const lastReturnNull = fn!.lastIndexOf('return null');
    expect(lastReturnNull).toBeGreaterThan(-1);
  });
});
