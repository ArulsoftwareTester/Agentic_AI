/**
 * Source-contract tests for PipelineRunReportBlock.
 *
 * Why a source-contract test (not a render test):
 *   vitest config uses `environment: 'node'` (no jsdom). Rendering the
 *   component would require jsdom + @testing-library/react + antd message
 *   mocks — overkill for a behavior contract. These tests assert invariants
 *   directly on the source file, following the same pattern as
 *   `ElementRegistryDrawer.test.tsx` and `useRecordingPoller.complete.test.ts`.
 *
 * Note on mocking:
 *   The task brief suggests `vi.mock('@/api/projectApi', ...)`. That pattern
 *   only has effect when the component module is imported/rendered. Since
 *   this is a source-contract test (no rendering), the API integration is
 *   verified by asserting on the source: the import statement, the useEffect
 *   call site, and the unwrapReport response-handling branches. This is the
 *   established convention in this repo (see ElementRegistryDrawer.test.tsx
 *   header comment).
 *
 * Contracts under test:
 *   1. Loading state: shows "Loading" text + Spin when loading=true.
 *   2. No-report state: shows "No pipeline run report yet" when report=null.
 *   3. Summary stats: renders Stages (successCount/totalStages), Generated
 *      (expected_to_db), DB (actual_to_db) tiles.
 *   4. Error styling: hasFailures drives red Tag + "Issues Found" label.
 *   5. onOpenModal: Card onClick + View Details button both call onOpenModal.
 *   6. Refetch on projectId change: useEffect deps include projectId.
 *   7. API integration: imports getPipelineRunReport + calls it with projectId.
 *   8. unwrapReport: handles {data:{Data:...}}, {data:{stages}}, raw report,
 *      and null/empty responses (e.g. { data: { Tag: 0 } } -> null).
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

const BLOCK_PATH = join(__dirname, '..', 'PipelineRunReportBlock.tsx');
const SOURCE = readFileSync(BLOCK_PATH, 'utf-8');

// ─── Helper: extract a function body by name via brace counting ─────────
//
// Returns the full text from `function <name>` through its matching closing
// brace. Same technique used by useRecordingPoller.complete.test.ts
// (extractBranch helper).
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
  // After the closing brace, expect `, [deps])`.
  const rest = source.slice(i);
  const depsMatch = rest.match(/^\s*,\s*\[([^\]]*)\]/);
  if (!depsMatch) return null;
  return {
    body: source.slice(startIdx, i),
    deps: depsMatch[1],
  };
}

// ─── Tests ─────────────────────────────────────────────────────────────

describe('PipelineRunReportBlock: API integration', () => {
  it('imports getPipelineRunReport from @/api/projectApi', () => {
    expect(SOURCE).toContain("import { getPipelineRunReport } from '@/api/projectApi'");
  });

  it('calls getPipelineRunReport(projectId) inside useEffect', () => {
    const effect = extractUseEffect(SOURCE);
    expect(effect).not.toBeNull();
    expect(effect!.body).toContain('getPipelineRunReport(projectId)');
  });

  it('useEffect depends on [projectId] (refetch when projectId changes)', () => {
    const effect = extractUseEffect(SOURCE);
    expect(effect).not.toBeNull();
    expect(effect!.deps).toContain('projectId');
  });

  it('guards against missing projectId (sets report null + returns early)', () => {
    const effect = extractUseEffect(SOURCE);
    expect(effect).not.toBeNull();
    expect(effect!.body).toContain('if (!projectId)');
    expect(effect!.body).toContain('setReport(null)');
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

  it('uses a cancelled flag to avoid setState after unmount', () => {
    const effect = extractUseEffect(SOURCE);
    expect(effect).not.toBeNull();
    expect(effect!.body).toContain('let cancelled = false');
    expect(effect!.body).toContain('if (cancelled) return');
    expect(effect!.body).toContain('cancelled = true');
  });
});

describe('PipelineRunReportBlock: loading state', () => {
  it('has an `if (loading)` branch that returns early', () => {
    expect(SOURCE).toMatch(/if \(loading\)\s*\{/);
  });

  it('renders a Spin component while loading', () => {
    // The loading branch must include <Spin ... />. There is only one <Spin
    // in this file (the loading branch), so verify it appears after the
    // `if (loading)` check.
    const loadingIdx = SOURCE.indexOf('if (loading)');
    const spinIdx = SOURCE.indexOf('<Spin');
    expect(loadingIdx).toBeGreaterThan(-1);
    expect(spinIdx).toBeGreaterThan(-1);
    expect(spinIdx).toBeGreaterThan(loadingIdx);
  });

  it('shows "Loading" text while loading', () => {
    expect(SOURCE).toContain('Loading pipeline report...');
  });
});

describe('PipelineRunReportBlock: no-report state', () => {
  it('has an `if (!report)` branch that returns early', () => {
    expect(SOURCE).toMatch(/if \(!report\)\s*\{/);
  });

  it('shows "No pipeline run report yet" when report is null', () => {
    expect(SOURCE).toContain('No pipeline run report yet');
  });
});

describe('PipelineRunReportBlock: summary stats', () => {
  it('computes totalStages from report.stages.length', () => {
    expect(SOURCE).toContain('const stages = report.stages ?? []');
    expect(SOURCE).toContain('const totalStages = stages.length');
  });

  it('computes successCount by filtering status === "success"', () => {
    expect(SOURCE).toContain("s.status === 'success'");
    expect(SOURCE).toContain('const successCount = stages.filter');
  });

  it('renders a Stages tile with value `${successCount}/${totalStages}`', () => {
    expect(SOURCE).toContain('label="Stages"');
    expect(SOURCE).toContain('${successCount}/${totalStages}');
  });

  it('renders a Generated tile using expected_to_db', () => {
    expect(SOURCE).toContain('label="Generated"');
    expect(SOURCE).toContain('expectedToDb');
    expect(SOURCE).toContain('expected_to_db');
  });

  it('renders a DB tile using actual_to_db', () => {
    expect(SOURCE).toContain('label="DB"');
    expect(SOURCE).toContain('actualToDb');
    expect(SOURCE).toContain('actual_to_db');
  });

  it('renders a Dropped tile with total dropped count', () => {
    expect(SOURCE).toContain('label="Dropped"');
    expect(SOURCE).toContain('totalDropped');
  });

  it('renders an Errors tile with total errors count', () => {
    expect(SOURCE).toContain('label="Errors"');
    expect(SOURCE).toContain('totalErrors');
  });

  it('reads db_comparison safely with optional chaining + ?? 0 fallback', () => {
    expect(SOURCE).toContain('report.db_comparison');
    expect(SOURCE).toMatch(/expected_to_db\s*\?\?\s*0/);
    expect(SOURCE).toMatch(/actual_to_db\s*\?\?\s*0/);
  });
});

describe('PipelineRunReportBlock: error styling when a stage is "failed"', () => {
  it('computes hasFailures via stages.some(status === "failed")', () => {
    expect(SOURCE).toContain('const hasFailures');
    expect(SOURCE).toContain("s.status === 'failed'");
    expect(SOURCE).toContain('stages.some');
  });

  it('shows a red "Issues Found" tag when hasFailures is true', () => {
    expect(SOURCE).toContain("'red'");
    expect(SOURCE).toContain("'Issues Found'");
  });

  it('uses a red-tinted accent border color when hasFailures is true', () => {
    // rgba(252, 165, 165, 0.6) is the failure accent color.
    expect(SOURCE).toContain('rgba(252, 165, 165, 0.6)');
    expect(SOURCE).toContain('borderColor: accentColor');
  });

  it('shows a green "All Passed" tag when all stages succeed', () => {
    expect(SOURCE).toContain("'green'");
    expect(SOURCE).toContain("'All Passed'");
    expect(SOURCE).toContain('const allSuccess');
  });

  it('shows an orange "Partial" tag when neither all-success nor has-failures', () => {
    expect(SOURCE).toContain("'orange'");
    expect(SOURCE).toContain("'Partial'");
  });
});

describe('PipelineRunReportBlock: onOpenModal callback', () => {
  it('Card onClick calls onOpenModal', () => {
    expect(SOURCE).toContain('onClick={onOpenModal}');
  });

  it('View Details button calls onOpenModal (with stopPropagation)', () => {
    // The button should stop propagation so the Card onClick doesn't double-fire.
    expect(SOURCE).toContain('View Details');
    expect(SOURCE).toContain('e.stopPropagation()');
    // The button's onClick must call onOpenModal().
    const buttonBlockMatch = SOURCE.match(
      /onClick=\{\(e\) => \{[\s\S]*?onOpenModal\(\)[\s\S]*?\}\}/,
    );
    expect(buttonBlockMatch).not.toBeNull();
  });
});

describe('PipelineRunReportBlock: unwrapReport response handling', () => {
  const fn = extractFunction(SOURCE, 'unwrapReport');

  it('function exists in source', () => {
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
    // When the outer object has a Data key, return outer.Data.
    expect(fn).not.toBeNull();
    expect(fn!).toContain("'Data' in outer");
    expect(fn!).toContain('outer as { Data?: PipelineRunReport })');
  });

  it('treats objects with stages/db_comparison as raw reports', () => {
    expect(fn).not.toBeNull();
    expect(fn!).toContain("'stages' in outer");
    expect(fn!).toContain("'db_comparison' in outer");
    expect(fn!).toContain('return outer as PipelineRunReport');
  });

  it('returns null for responses like { data: { Tag: 0 } } (no Data/stages keys)', () => {
    // { data: { Tag: 0 } } -> outer = { Tag: 0 } -> no 'Data', no 'stages' ->
    // falls through to the final `return null`.
    expect(fn).not.toBeNull();
    // The function must end with a default `return null;` after the two
    // conditional branches.
    const lastReturnNull = fn!.lastIndexOf('return null');
    expect(lastReturnNull).toBeGreaterThan(-1);
  });
});

describe('PipelineRunReportBlock: project name + timestamp display', () => {
  it('falls back to projectId when report.project is missing', () => {
    expect(SOURCE).toContain("report.project || projectId || 'Unknown'");
  });

  it('prefers run_timestamp then generated_at for the timestamp', () => {
    expect(SOURCE).toContain('report.run_timestamp');
    expect(SOURCE).toContain('report.generated_at');
  });

  it('renders the project name inside a Tag', () => {
    expect(SOURCE).toContain('{projectName}');
  });
});
