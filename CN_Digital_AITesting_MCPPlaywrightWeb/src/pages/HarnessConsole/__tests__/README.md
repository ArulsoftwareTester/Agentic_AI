# HarnessConsole `__tests__`

Source-contract tests for the `HarnessConsole` page. These tests verify code
contracts (log shape, abort branches, type definitions) by reading the source
file directly — no component rendering, no jsdom, no antd / axios / router mocks.

## Why source-contract tests (not render tests)

The vitest config uses `environment: 'node'` (no jsdom). Rendering the
component would require:

- `jsdom` for DOM APIs
- `@testing-library/react` for component mounting
- `antd` message / Modal mocks (antd v5 + React 19 has internal state that
  interferes with shallow render)
- `axios` mock for `getPipelineList` / `getPipelineRunReport`
- `react-router-dom` mock for `useSearchParams`

That's overkill for verifying **log shape** and **control-flow contracts**.
Source-contract testing follows the convention established by:

- `src/pages/Home/__tests__/PipelineRunReportBlock.test.tsx`
- `src/pages/SiteDetail/commponents/testCasePage/__tests__/useRecordingPoller.complete.test.ts`

## Test files

### `handleStart.logging.source-contract.test.tsx`

**Purpose**: Verify the enhanced `handleStart` logging added in the
"test start harness pipeline button click" task. When a user clicks the
"Start Harness Pipeline" button, the console output must be structured for
fast root-cause diagnosis.

**Background — antd Button guard**

The original motivation for this test was to verify runtime behavior by
clicking the button in a real browser. That approach **does not work** because
antd Button wraps the user-supplied `onClick` in a guard:

```js
(e) => {
  if (innerLoading || mergedDisabled) {
    e.preventDefault();
    return;  // ← guard returns early, handleStart never runs
  }
  // ... call props.onClick(e)
}
```

`mergedDisabled` is a React-state closure — toggling the DOM `disabled`
attribute does not affect it. So clicking a disabled button via
`dispatchEvent` or `props.onClick(mockEvent)` does **not** invoke `handleStart`.
Source-contract testing bypasses this entirely by inspecting the source.

**Contracts covered** (20 tests, 7 groups):

| # | Contract | What it asserts |
|---|---|---|
| 1 | `handleStart` exists | `extractArrowFunction` finds the function |
| 2 | Entry log payload | Logs `mode`, `allInputsProvided`, `allChecksPass`, `healthChecksCount`, `healthChecksPassCount`, `healthChecksFailCount` |
| 3 | `mode=null` abort branch | Warns with the abort reason |
| 4 | `allInputsProvided=false` abort branch | Warns + logs `requiredFields` + `userInputs` for correlation |
| 5 | `allChecksPass=false` abort branch (enhanced) | Logs `failedItems` array + `failedByCategory` (4-category aggregation) + `maskedUserInputs` (password replaced with `'***'`) + wraps all 3 in a structured payload object |
| 6 | Success branch | Logs `"all preconditions PASS — firing"` + `safeLogParams` (password masked) |
| 7 | `HealthCheckItem` type contract | Interface has 5 fields (`label` / `pass` / `howToFix?` / `category` / `source`) + `category` is a 4-value union |
| 8 | Log prefix consistency | All `console.log` / `console.warn` calls inside `handleStart` use the `[HarnessConsole]` prefix |

**Diagnostic value of the enhanced `allChecksPass=false` log**

When the user clicks Start Harness but health checks fail, the console
outputs a structured object with 3 fields:

```js
{
  failedItems: [
    { label: 'Source code path provided', pass: false, howToFix: '...', category: 'input', source: 'input' },
    // ...
  ],
  failedByCategory: { input: 2, env_var: 0, service: 0, tool: 0 },
  userInputs: {
    project_name: 'testing_coworker',
    source_code_path: '',          // ← empty, matches the failedItem above
    app_url: '',
    login_username: 'admin@example.com',
    login_password: '***',         // ← masked, never logged in plaintext
    db_library_project_id: '',
  },
}
```

This lets the developer diagnose issues without expanding nested objects:

- `failedByCategory` shows at a glance which category is blocking Start
  (input / env_var / service / tool)
- `userInputs` shows the exact form state so the developer can see **which**
  input is missing or partially filled
- `login_password` is always `'***'` — plaintext passwords never leak to the
  browser console

## How to run

```bash
# Run only this test file (fast — ~320ms)
cd d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb
npx vitest run src/pages/HarnessConsole/__tests__/handleStart.logging.source-contract.test.tsx --reporter=verbose

# Run all HarnessConsole tests
npx vitest run src/pages/HarnessConsole/__tests__/

# Run in watch mode (auto-rerun on source change)
npx vitest src/pages/HarnessConsole/__tests__/handleStart.logging.source-contract.test.tsx
```

**Expected output**:

```
 Test Files  1 passed (1)
      Tests  20 passed (20)
   Duration  320ms
```

## How to interpret failures

A failing test means someone modified `handleStart` in
`HarnessConsole.tsx` and broke a logging contract. Each test failure message
shows the expected pattern (regex or substring) and the received source slice.

### Common failure scenarios

| Failure | Likely cause | Fix |
|---|---|---|
| `expected '...' to contain 'healthChecksPassCount'` | Someone renamed `healthChecksPassCount` to `passCount` (or removed it from the entry log) | Update either the source to restore the full name, or the test to match the new name (if the rename is intentional) |
| `expected '...' to match /failedByCategory/` | Someone removed the `failedByCategory` aggregation from the `allChecksPass=false` branch | Restore the aggregation — it's a user-facing diagnostic contract |
| `expected '...' to match /maskedUserInputs = { ...userInputs, login_password: '\*{3}' }/` | Someone changed `'***'` to a different mask, or removed the mask entirely (security regression) | Restore `'***'` masking — plaintext passwords must never reach the console |
| `expected null not to be null` (structured payload check) | Someone passed `failedItems` as a bare 2nd arg to `console.warn` instead of wrapping it in `{ failedItems, failedByCategory, userInputs }` | Restore the wrapper object so all 3 fields appear as a single structured payload |
| `expected '...' to match /input:\s*failedItems\.filter/` | Someone removed a category from `failedByCategory` (e.g., dropped `tool:`) | Restore the missing category — all 4 (input/env_var/service/tool) must be present |

### When updating the source intentionally

If you intentionally change the log shape (e.g., adding a new field to
`failedByCategory`):

1. Update the source in `HarnessConsole.tsx`
2. Update the corresponding regex / `toContain` in
   `handleStart.logging.source-contract.test.tsx`
3. Re-run the test to confirm it passes
4. Document the change in the test file's header comment (so future readers
   understand why the regex looks the way it does)

## Adding new source-contract tests

To add a test for a new contract (e.g., a new `handleRecheckHealth` function),
follow this template:

```ts
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

const COMPONENT_PATH = join(__dirname, '..', 'YourComponent.tsx');
const SOURCE = readFileSync(COMPONENT_PATH, 'utf-8');

// Helper: extract a function body by name via brace counting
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

describe('your contract name', () => {
  const fnBlock = extractArrowFunction(SOURCE, 'yourFunctionName');

  it('yourFunctionName exists in source', () => {
    expect(fnBlock).not.toBeNull();
  });

  it('asserts your contract', () => {
    expect(fnBlock).toContain('expected substring or pattern');
  });
});
```

## Related files

- [HarnessConsole.tsx](../HarnessConsole.tsx) — component under test
- [PipelineRunReportBlock.tsx](../../Home/PipelineRunReportBlock.tsx) — `PipelineStage` type definition
- [PipelineRunReportBlock.test.tsx](../../Home/__tests__/PipelineRunReportBlock.test.tsx) — precedent for source-contract testing pattern
- [useRecordingPoller.complete.test.ts](../../SiteDetail/commponents/testCasePage/__tests__/useRecordingPoller.complete.test.ts) — precedent for hook source-contract testing
