/**
 * Source-contract tests for the enhanced handleStart logging added in
 * the "test start harness pipeline button click" task.
 *
 * Why a source-contract test (not a render test):
 *   - vitest config uses `environment: 'node'` (no jsdom). Rendering the
 *     component would require jsdom + @testing-library/react + antd message
 *     mocks + axios mocks + react-router mocks — overkill for verifying
 *     console.log/warn shape.
 *   - This test asserts the invariants directly on the source file, following
 *     the same convention as PipelineRunReportBlock.test.tsx and
 *     useRecordingPoller.complete.test.ts.
 *
 * Note on antd Button guard:
 *   In a real browser, antd Button wraps the user-supplied onClick in a guard
 *   that early-returns when `mergedDisabled` is true. This means clicking a
 *   disabled Start Harness button via the DOM (e.g. dispatchEvent) does NOT
 *   invoke handleStart — the guard intercepts. Source-contract testing avoids
 *   this entirely by inspecting the source code itself.
 *
 * Contracts under test (added in this task):
 *   1. handleStart logs a structured object at entry with mode/inputs/checks
 *      summary so users can trace the click in DevTools.
 *   2. The `allChecksPass=false` branch logs an enhanced object with 3 fields:
 *        - failedItems: array of HealthCheckItem objects (with label/howToFix/
 *          category/source) — NOT just a flat array dump.
 *        - failedByCategory: aggregated counts per category (input/env_var/
 *          service/tool) for at-a-glance diagnosis.
 *        - userInputs: masked snapshot of the form state, with login_password
 *          replaced by '***' to prevent plaintext password leaking to the
 *          browser console.
 *   3. The `allInputsProvided=false` branch logs userInputs (for parity with
 *      the allChecksPass=false branch) so the user can correlate missing
 *      inputs to failed health checks.
 *   4. The success branch logs "all preconditions PASS — firing" + a
 *      dispatch log with safeLogParams (password still masked).
 *
 * Trade-offs:
 *   - Source-contract tests are brittle: if the log shape changes, the test
 *     breaks. That's intentional — log structure is a user-facing contract
 *     for diagnostics.
 *   - We cannot verify the *runtime* values of failedItems (e.g. that
 *     empty inputs produce 4 failed input items). That requires a render
 *     test with jsdom — out of scope for this task.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

const COMPONENT_PATH = join(__dirname, '..', 'HarnessConsole.tsx');
const SOURCE = readFileSync(COMPONENT_PATH, 'utf-8');

// ─── Helper: extract a function body by name via brace counting ─────────
// Returns the full text from `const <name> = ` or `function <name>` through
// its matching closing brace. Same technique as PipelineRunReportBlock.test.
function extractArrowFunction(source: string, name: string): string | null {
  const startMarker = `const ${name} =`;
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

describe('handleStart logging contract', () => {
  const handleStartBlock = extractArrowFunction(SOURCE, 'handleStart');

  it('handleStart function exists in source', () => {
    expect(handleStartBlock).not.toBeNull();
  });

  // ─── Contract 1: Entry log with structured summary ──────────────────
  describe('entry log (button clicked)', () => {
    it('logs "[HarnessConsole] handleStart: button clicked" at entry', () => {
      expect(handleStartBlock).toContain(
        "'[HarnessConsole] handleStart: button clicked'",
      );
    });

    it('includes mode in the entry log payload', () => {
      // The entry log should reference `mode` so the user knows which mode
      // was active when the button was clicked.
      expect(handleStartBlock).toMatch(/mode,?\s*\n/);
    });

    it('includes allInputsProvided in the entry log payload', () => {
      expect(handleStartBlock).toContain('allInputsProvided');
    });

    it('includes allChecksPass in the entry log payload', () => {
      expect(handleStartBlock).toContain('allChecksPass');
    });

    it('includes healthChecksCount, passCount, and failCount', () => {
      // Source uses full names: healthChecksPassCount / healthChecksFailCount
      // (not the short passCount / failCount). The entry log payload should
      // include all 3 counts so the user can see at a glance how many checks
      // are passing vs failing without expanding the failedItems array.
      expect(handleStartBlock).toContain('healthChecksCount');
      expect(handleStartBlock).toContain('healthChecksPassCount');
      expect(handleStartBlock).toContain('healthChecksFailCount');
    });
  });

  // ─── Contract 2: aborted — mode is null ─────────────────────────────
  it('warns when mode is null', () => {
    expect(handleStartBlock).toContain(
      "'[HarnessConsole] handleStart: aborted — mode is null'",
    );
  });

  // ─── Contract 3: aborted — allInputsProvided=false ──────────────────
  describe('aborted — allInputsProvided=false branch', () => {
    it('warns with the abort reason', () => {
      expect(handleStartBlock).toContain(
        "'[HarnessConsole] handleStart: aborted — allInputsProvided=false'",
      );
    });

    it('logs requiredFields so the user knows what inputs are expected', () => {
      // The allInputsProvided=false branch must log requiredFields + userInputs
      // so the user can see which fields are missing without guessing.
      const branchStart = handleStartBlock!.indexOf(
        'allInputsProvided=false',
      );
      const branchEnd = handleStartBlock!.indexOf(
        'allChecksPass',
        branchStart,
      );
      const branch = handleStartBlock!.slice(branchStart, branchEnd);
      expect(branch).toContain('requiredFields');
      expect(branch).toContain('userInputs');
    });
  });

  // ─── Contract 4: aborted — allChecksPass=false (ENHANCED) ───────────
  // The enhanced branch spans from `if (!allChecksPass)` through the
  // `return;` statement. We assert on the full handleStartBlock (not a
  // sub-slice) because the regexes below are specific enough.
  describe('aborted — allChecksPass=false branch (enhanced logging)', () => {
    it('warns with the abort reason', () => {
      expect(handleStartBlock).toContain(
        "'[HarnessConsole] handleStart: aborted — allChecksPass=false'",
      );
    });

    it('logs failedItems as an array of HealthCheckItem objects', () => {
      // failedItems = healthChecks.filter((c) => !c.pass)
      expect(handleStartBlock).toMatch(
        /failedItems\s*=\s*healthChecks\.filter\(\(c\)\s*=>\s*!c\.pass\)/,
      );
      // The warn call must include failedItems in the payload object
      expect(handleStartBlock).toMatch(/failedItems,?\s*\n/);
    });

    it('logs failedByCategory with all 4 category counts', () => {
      // Aggregate by category: input / env_var / service / tool
      expect(handleStartBlock).toContain('failedByCategory');
      expect(handleStartBlock).toMatch(
        /input:\s*failedItems\.filter\(\(i\)\s*=>\s*i\.category\s*===\s*'input'\)\.length/,
      );
      expect(handleStartBlock).toMatch(
        /env_var:\s*failedItems\.filter\(\(i\)\s*=>\s*i\.category\s*===\s*'env_var'\)\.length/,
      );
      expect(handleStartBlock).toMatch(
        /service:\s*failedItems\.filter\(\(i\)\s*=>\s*i\.category\s*===\s*'service'\)\.length/,
      );
      expect(handleStartBlock).toMatch(
        /tool:\s*failedItems\.filter\(\(i\)\s*=>\s*i\.category\s*===\s*'tool'\)\.length/,
      );
    });

    it('logs a masked userInputs snapshot', () => {
      // The userInputs snapshot must be masked: { ...userInputs, login_password: '***' }
      // Use \* to match literal asterisks (3 of them).
      expect(handleStartBlock).toMatch(
        /maskedUserInputs\s*=\s*\{\s*\.\.\.userInputs,\s*login_password:\s*'\*{3}'\s*\}/,
      );
      expect(handleStartBlock).toContain('userInputs: maskedUserInputs');
    });

    it('does NOT log the raw password (must be replaced with ***)', () => {
      // The masked snapshot must replace login_password with '***'.
      // Confirm the raw `userInputs` object is NOT logged directly in this
      // branch — only the masked version.
      // We check the allChecksPass=false warn call does NOT have a bare
      // userInputs arg (it should always be wrapped in maskedUserInputs).
      const rawLogPattern =
        /console\.warn\(\s*'[^']*allChecksPass=false',\s*userInputs\s*[,)]/;
      expect(rawLogPattern.test(handleStartBlock!)).toBe(false);
    });

    it('failedItems array is wrapped in a structured payload object (not passed as a bare arg)', () => {
      // The warn call should pass a single payload object that contains
      // failedItems, failedByCategory, and userInputs — NOT pass failedItems
      // as a bare second argument.
      //
      // Good: console.warn('msg', { failedItems, failedByCategory, userInputs })
      // Bad:  console.warn('msg', failedItems)
      //
      // Use [\s\S] to match across newlines in the message string.
      const warnCallMatch = handleStartBlock!.match(
        /console\.warn\(\s*'[\s\S]*?allChecksPass=false',\s*(\{)/,
      );
      expect(warnCallMatch).not.toBeNull();
      expect(warnCallMatch![1]).toBe('{');
    });
  });

  // ─── Contract 5: success branch logs firing + dispatch ─────────────
  describe('success branch (all preconditions pass)', () => {
    it('logs "all preconditions PASS — firing"', () => {
      expect(handleStartBlock).toContain(
        "'[HarnessConsole] handleStart: all preconditions PASS — firing'",
      );
    });

    it('logs dispatch with safeLogParams (password masked)', () => {
      // safeLogParams = { ...harnessParams, login_password: '***' }
      // Use \*{3} to match literal '***' (3 asterisks).
      expect(handleStartBlock).toMatch(
        /safeLogParams\s*=\s*\{\s*\.\.\.harnessParams,\s*login_password:\s*'\*{3}'\s*\}/,
      );
      expect(handleStartBlock).toContain(
        "'[HarnessConsole] handleStart: dispatching with params'",
      );
      expect(handleStartBlock).toContain('safeLogParams');
    });
  });

  // ─── Contract 6: HealthCheckItem fields are present in the type def ─
  describe('HealthCheckItem type contract (drives failedItems shape)', () => {
    it('HealthCheckItem interface has the expected 5 fields', () => {
      // These fields are what each failedItem object will contain at runtime.
      // Verifying them here ensures the developer reading the test knows the
      // exact shape of failedItems without running the code.
      expect(SOURCE).toMatch(/interface HealthCheckItem\s*\{[^}]*label:/s);
      expect(SOURCE).toMatch(/interface HealthCheckItem\s*\{[^}]*pass:/s);
      expect(SOURCE).toMatch(/interface HealthCheckItem\s*\{[^}]*howToFix\?:/s);
      expect(SOURCE).toMatch(/interface HealthCheckItem\s*\{[^}]*category:/s);
      expect(SOURCE).toMatch(/interface HealthCheckItem\s*\{[^}]*source:/s);
    });

    it('category field is a union of input/env_var/service/tool', () => {
      // This is what failedByCategory uses to aggregate counts.
      expect(SOURCE).toMatch(
        /category:\s*'env_var'\s*\|\s*'service'\s*\|\s*'input'\s*\|\s*'tool'/,
      );
    });
  });

  // ─── Contract 7: all log lines share the [HarnessConsole] prefix ────
  it('all handleStart log lines use the [HarnessConsole] prefix', () => {
    // Find all console.log/console.warn calls inside handleStart and verify
    // the first argument is a string starting with '[HarnessConsole]'.
    const logMatches = handleStartBlock!.matchAll(
      /console\.(log|warn)\(\s*'(\[[^']+)'/g,
    );
    const logs = Array.from(logMatches);
    expect(logs.length).toBeGreaterThanOrEqual(4); // entry + 3 abort branches + success
    for (const m of logs) {
      const prefix = m[2];
      expect(prefix.startsWith('[HarnessConsole]')).toBe(true);
    }
  });
});
