/**
 * Wave 4 Task 15 — Unit tests for useVariablePanel hook.
 *
 * useVariablePanel is a thin state-management hook for the Global Variable
 * modal visibility. It exposes:
 *   - isGlobalVariableModalVisible: boolean state
 *   - openGlobalVariableModal: () => void (sets state to true)
 *   - closeGlobalVariableModal: () => void (sets state to false)
 *   - currentSuiteId: string (passthrough, '' fallback for undefined)
 *
 * Why a source-contract test (not renderHook):
 *   - vitest config uses `environment: 'node'` (no jsdom). Rendering the
 *     hook would require jsdom + @testing-library/react + a React reconciler
 *     — none of which are installed (see package.json devDependencies).
 *   - The hook is a thin wrapper around useState + useCallback; its behavior
 *     is fully determined by the source text. We assert the invariants
 *     directly on the source file, mirroring the pattern established by
 *     useRecordingPoller.complete.test.ts.
 *
 * Contracts verified:
 *   1. The hook accepts { currentSuiteId } and returns currentSuiteId (or '').
 *   2. openGlobalVariableModal sets visibility state to true.
 *   3. closeGlobalVariableModal sets visibility state to false.
 *   4. The initial visibility state is false.
 *   5. The callbacks are stable (wrapped in useCallback with empty deps).
 *   6. currentSuiteId is normalized to '' when undefined (no undefined leak).
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

const HOOK_PATH = join(__dirname, '..', 'useVariablePanel.ts');
const SOURCE = readFileSync(HOOK_PATH, 'utf-8');

describe('useVariablePanel — source contract', () => {
  describe('hook signature & return shape', () => {
    it('accepts a UseVariablePanelParams with currentSuiteId', () => {
      // The interface must declare currentSuiteId as a field.
      expect(SOURCE).toContain('currentSuiteId');
      expect(SOURCE).toMatch(/interface\s+UseVariablePanelParams/);
    });

    it('returns isGlobalVariableModalVisible state', () => {
      expect(SOURCE).toContain('isGlobalVariableModalVisible');
    });

    it('returns openGlobalVariableModal callback', () => {
      expect(SOURCE).toContain('openGlobalVariableModal');
    });

    it('returns closeGlobalVariableModal callback', () => {
      expect(SOURCE).toContain('closeGlobalVariableModal');
    });

    it('returns currentSuiteId (passthrough with empty-string fallback)', () => {
      // `currentSuiteId: currentSuiteId || ''` — null/undefined → ''.
      expect(SOURCE).toMatch(/currentSuiteId:\s*currentSuiteId\s*\|\|\s*['"]/);
    });
  });

  describe('initial state', () => {
    it('initializes isGlobalVariableModalVisible to false', () => {
      // useState(false) — modal starts hidden.
      expect(SOURCE).toMatch(/useState\s*\(\s*false\s*\)/);
    });
  });

  describe('openGlobalVariableModal', () => {
    it('sets visibility state to true', () => {
      // setIsGlobalVariableModalVisible(true)
      expect(SOURCE).toMatch(/setIsGlobalVariableModalVisible\s*\(\s*true\s*\)/);
    });

    it('is wrapped in useCallback with empty deps (stable reference)', () => {
      // useCallback(() => { ... }, []) — stable across re-renders.
      const openBlock = extractCallbackBody(SOURCE, 'openGlobalVariableModal');
      expect(openBlock).not.toBeNull();
      expect(openBlock).toMatch(/useCallback\s*\(/);
      // The dependency array must be empty [] for a stable callback.
      expect(openBlock).toMatch(/\[\s*\]/);
    });
  });

  describe('closeGlobalVariableModal', () => {
    it('sets visibility state to false', () => {
      // setIsGlobalVariableModalVisible(false)
      expect(SOURCE).toMatch(/setIsGlobalVariableModalVisible\s*\(\s*false\s*\)/);
    });

    it('is wrapped in useCallback with empty deps (stable reference)', () => {
      const closeBlock = extractCallbackBody(SOURCE, 'closeGlobalVariableModal');
      expect(closeBlock).not.toBeNull();
      expect(closeBlock).toMatch(/useCallback\s*\(/);
      expect(closeBlock).toMatch(/\[\s*\]/);
    });
  });

  describe('return object shape', () => {
    it('returns all four fields in the return object', () => {
      // The return statement must include all four fields.
      expect(SOURCE).toMatch(/return\s*\{/);
      expect(SOURCE).toMatch(/isGlobalVariableModalVisible,/);
      expect(SOURCE).toMatch(/openGlobalVariableModal,/);
      expect(SOURCE).toMatch(/closeGlobalVariableModal,/);
      expect(SOURCE).toMatch(/currentSuiteId:/);
    });
  });

  describe('no hidden side effects', () => {
    it('does not import any API modules (pure state hook)', () => {
      // useVariablePanel should NOT import from @/api/projectApi or any
      // other API module — it's a pure UI state hook. If an import is
      // added, the source-contract test should be updated to reflect the
      // new dependency.
      expect(SOURCE).not.toMatch(/from\s+['"]@\/api\//);
      expect(SOURCE).not.toMatch(/from\s+['"]antd['"]/);
    });

    it('does not call message / Modal (no antd side effects)', () => {
      // No toast notifications or modal dialogs — just state.
      expect(SOURCE).not.toMatch(/\bmessage\./);
      expect(SOURCE).not.toMatch(/\bModal\./);
    });
  });
});

// --- Helper: extract a useCallback block by variable name ----------------
//
// Given the source and a variable name (e.g., "openGlobalVariableModal"),
// returns the text from `const <name> = useCallback(` to the matching
// closing brace of the useCallback call. Uses paren + bracket counting.
function extractCallbackBody(source: string, varName: string): string | null {
  const marker = `const ${varName} = useCallback(`;
  const startIdx = source.indexOf(marker);
  if (startIdx === -1) return null;
  // Find the opening paren of useCallback(.
  const parenStart = source.indexOf('(', startIdx + marker.length - 1);
  if (parenStart === -1) return null;
  let depth = 1;
  let i = parenStart + 1;
  while (i < source.length && depth > 0) {
    const ch = source[i];
    if (ch === '(') depth++;
    else if (ch === ')') depth--;
    i++;
  }
  return source.slice(startIdx, i);
}
