/**
 * Source-contract tests for TestCaseHarnessBar.tsx (Task 6 SubTask 6.2 + 6.3).
 *
 * Why a source-contract test (not a render test):
 *   - vitest config uses `environment: 'node'` (no jsdom). Rendering the
 *     component would require jsdom + @testing-library/react + antd mocks +
 *     axios mocks + react-router mocks — overkill for verifying that the
 *     5 case-level harness controls are wired to the right APIs.
 *   - This test asserts the invariants directly on the source file, following
 *     the same convention as handleStart.logging.source-contract.test.tsx
 *     and useRecordingPoller.complete.test.ts.
 *
 * Contracts under test (Spec: restore-llm-fallback-with-throttling-and-
 * incremental-harness, Task 6 SubTask 6.2 + 6.3):
 *
 *  1. The bar exposes exactly 5 user-facing controls:
 *     - "Allow LLM Fallback" checkbox   → updateLlmEligible API
 *     - "Edit IntentHint" button        → opens modal with view + edit modes
 *     - "Re-harness This Case" button   → runCase API (default stages)
 *     - "Diagnostic Report" button      → conditional on hasFailedStep;
 *                                          opens modal with WhatFailed /
 *                                          WhyItFailed / QuickFix / Timeline
 *     - "Last harnessed: ..." timestamp → formatLastHarnessed helper
 *
 *  2. The "Edit IntentHint" modal has both a read-only Table view and a
 *     JSON-editor TextArea. The save button is labeled "Save & Re-standardize"
 *     and calls updateIntentHints followed by runCase({ stages: 'standardize' }).
 *
 *  3. The "Diagnostic Report" button is conditionally rendered — it appears
 *     ONLY when hasFailedStep is true. This prevents users from clicking
 *     "Diagnostic Report" on a passing case (which would show empty data).
 *
 *  4. The IntentHint table has 6 columns: Step, Action, Target Type, Label,
 *     LLM Fallback, Source. These map 1:1 to the IntentHintEntry schema
 *     (StepNo, Action, Target.type, Target.label, LlmFallbackEligible,
 *     Source) defined in harnessService.ts. Top-level fields use PascalCase
 *     to match C# DefaultContractResolver + MCP PascalCase JSON keys;
 *     Target sub-fields stay snake_case (MCP Python dict convention).
 *
 *  5. All API imports come from harnessService (single source of truth) and
 *     getAiSuggestion from projectApi (existing endpoint reuse — avoids
 *     duplicating the diagnostic endpoint).
 *
 *  6. The "Edit Steps" action is intentionally NOT a separate button here —
 *     the existing StepEditor pane already provides step editing. The bar's
 *     header comment must document this decision so future devs don't add a
 *     redundant button.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

const COMPONENT_PATH = join(__dirname, '..', 'TestCaseHarnessBar.tsx');
const SOURCE = readFileSync(COMPONENT_PATH, 'utf-8');

describe('TestCaseHarnessBar source contract', () => {
  it('component file exists and is non-empty', () => {
    expect(SOURCE.length).toBeGreaterThan(1000);
  });

  // ─── Contract 1: 5 user-facing controls ───────────────────────────────
  describe('control surface (5 controls)', () => {
    it('renders "Allow LLM Fallback" checkbox wired to updateLlmEligible', () => {
      expect(SOURCE).toContain('Allow LLM Fallback');
      // The checkbox onChange must call handleLlmEligibleChange which calls
      // updateLlmEligible(caseId, checked).
      expect(SOURCE).toMatch(/handleLlmEligibleChange/);
      expect(SOURCE).toMatch(/updateLlmEligible\(caseId,\s*checked\)/);
    });

    it('renders "Edit IntentHint" button that opens the intent modal', () => {
      expect(SOURCE).toContain('Edit IntentHint');
      expect(SOURCE).toMatch(/handleOpenIntentModal/);
      expect(SOURCE).toMatch(/setIntentModalOpen\(true\)/);
    });

    it('renders "Re-harness This Case" button wired to runCase API', () => {
      expect(SOURCE).toContain('Re-harness This Case');
      expect(SOURCE).toMatch(/handleReHarnessCase/);
      // runCase must be called with caseId (default stages — no stages arg
      // means backend uses the default case-level chain). P2 made this a
      // ternary: the false branch ({ caseId }) is the unchanged default.
      expect(SOURCE).toMatch(/:\s*\{\s*caseId\s*\},?/);
      expect(SOURCE).toMatch(/getHarnessJobStatus/);
      expect(SOURCE).toMatch(/watchHarnessJob/);
    });

    it('P2: re-harness dropdown offers a "+Precheck" option with precheck stage token', () => {
      // Dropdown.Button keeps the main click = default chain; the menu adds
      // "Re-harness + Precheck" (stages='standardize,resolver,precheck' →
      // --include-precheck; verdicts written back to DB per P0-3).
      expect(SOURCE).toMatch(/<Dropdown\.Button/);
      expect(SOURCE).toContain("'Re-harness + Precheck'");
      expect(SOURCE).toContain("'standardize,resolver,precheck'");
      // Neither option may regenerate cases.
      expect(SOURCE).not.toContain('--include-case-generator');
    });

    it('renders "Diagnostic Report" button conditionally on hasFailedStep', () => {
      expect(SOURCE).toContain('Diagnostic Report');
      // The button must be wrapped in a `{hasFailedStep && (...)}` block so
      // it never appears for passing cases.
      expect(SOURCE).toMatch(/\{hasFailedStep\s*&&\s*\(/);
    });

    it('displays "Last harnessed: ..." timestamp via formatLastHarnessed', () => {
      // formatLastHarnessed is imported from harnessService.
      expect(SOURCE).toMatch(/formatLastHarnessed\(obtainedAt\)/);
      expect(SOURCE).toMatch(/import\s*\{[\s\S]*?formatLastHarnessed[\s\S]*?\}\s*from\s*'@\/api\/harnessService'/);
    });
  });

  // ─── Contract 2: IntentHint modal has view + edit modes ───────────────
  describe('IntentHint modal (view + edit modes)', () => {
    it('has both "view" and "edit" modes driven by intentModalMode state', () => {
      expect(SOURCE).toMatch(/intentModalMode,\s*setIntentModalMode/);
      expect(SOURCE).toMatch(/useState<('view'\s*\|\s*'edit')>\('view'\)/);
    });

    it('renders a Table in view mode with IntentHint columns', () => {
      expect(SOURCE).toMatch(/<Table/);
      // 6 columns: Step, Action, Target Type, Label, LLM Fallback, Source.
      expect(SOURCE).toContain("'Step'");
      expect(SOURCE).toContain("'Action'");
      expect(SOURCE).toContain("'Target Type'");
      expect(SOURCE).toContain("'Label'");
      expect(SOURCE).toContain("'LLM Fallback'");
      expect(SOURCE).toContain("'Source'");
    });

    it('renders a TextArea in edit mode for raw JSON editing', () => {
      expect(SOURCE).toMatch(/<TextArea/);
      expect(SOURCE).toMatch(/intentJsonDraft/);
    });

    it('"Save & Re-standardize" button calls updateIntentHints then runCase', () => {
      // The save button must call handleSaveIntentHints, which calls
      // updateIntentHints(caseId, {...}) and then runCase({ caseId, stages: 'standardize' }).
      expect(SOURCE).toContain('Save & Re-standardize');
      expect(SOURCE).toMatch(/handleSaveIntentHints/);
      expect(SOURCE).toMatch(/updateIntentHints\(caseId,\s*\{/);
      expect(SOURCE).toMatch(/runCase\(\{\s*caseId,\s*stages:\s*'standardize'\s*\}\)/);
    });

    it('validates JSON before sending (rejects non-array / unparseable)', () => {
      // handleSaveIntentHints must JSON.parse + check Array.isArray.
      expect(SOURCE).toMatch(/JSON\.parse\(intentJsonDraft\)/);
      expect(SOURCE).toMatch(/Array\.isArray\(parsed\)/);
      expect(SOURCE).toMatch(/IntentHint JSON must be an array/);
    });
  });

  // ─── Contract 3: Diagnostic Report is conditional ─────────────────────
  describe('Diagnostic Report conditional rendering', () => {
    it('fetches diagnostic data via getAiSuggestion from projectApi', () => {
      // Reuses the existing endpoint — not duplicated in harnessService.
      expect(SOURCE).toMatch(/import\s*\{[\s\S]*?getAiSuggestion[\s\S]*?\}\s*from\s*'@\/api\/projectApi'/);
      expect(SOURCE).toMatch(/getAiSuggestion\(caseId/);
    });

    it('diagnostic modal shows WhatFailed / WhyItFailed / QuickFix / Timeline', () => {
      expect(SOURCE).toContain('What failed:');
      expect(SOURCE).toContain('Why it failed:');
      expect(SOURCE).toContain('Quick fix:');
      expect(SOURCE).toContain('Timeline (first 10):');
    });

    it('"Rerun this case" button only renders when onRerunCase prop is supplied', () => {
      // The button is hidden when the parent doesn't supply a rerun callback
      // (case-detail page doesn't, TestSuite page does).
      expect(SOURCE).toMatch(/\.\.\.\(onRerunCase\s*\?/);
    });
  });

  // ─── Contract 4: IntentHint table columns map to IntentHintEntry ──────
  describe('IntentHint table column → IntentHintEntry mapping', () => {
    it('Step column reads StepNo', () => {
      expect(SOURCE).toMatch(/dataIndex:\s*'StepNo'/);
    });

    it('Action column reads Action', () => {
      expect(SOURCE).toMatch(/dataIndex:\s*'Action'/);
    });

    it('Target Type column uses extractTargetType helper', () => {
      expect(SOURCE).toMatch(/extractTargetType\(row\.Target\)/);
    });

    it('Label column uses extractLabel helper', () => {
      expect(SOURCE).toMatch(/extractLabel\(row\.Target\)/);
    });

    it('LLM Fallback column reads LlmFallbackEligible', () => {
      expect(SOURCE).toMatch(/row\.LlmFallbackEligible/);
    });

    it('Source column reads Source', () => {
      expect(SOURCE).toMatch(/row\.Source/);
    });
  });

  // ─── Contract 5: API imports come from harnessService ─────────────────
  describe('API import surface (single source of truth)', () => {
    it('imports getIntentHints / updateIntentHints / updateLlmEligible / runCase from harnessService', () => {
      const importBlock = SOURCE.match(
        /import\s*\{([^}]+)\}\s*from\s*'@\/api\/harnessService'/,
      );
      expect(importBlock).not.toBeNull();
      const imports = importBlock![1];
      expect(imports).toContain('getIntentHints');
      expect(imports).toContain('updateIntentHints');
      expect(imports).toContain('updateLlmEligible');
      expect(imports).toContain('runCase');
      expect(imports).toContain('getHarnessJobStatus');
      expect(imports).toContain('formatLastHarnessed');
      expect(imports).toContain('formatIntentHintsJson');
      expect(imports).toContain('IntentHintEntry');
      expect(imports).toContain('DiagnosticReport');
    });
  });

  // ─── Contract 6: "Edit Steps" decision is documented ──────────────────
  describe('Edit Steps decision documentation', () => {
    it('header comment explains why Edit Steps is NOT a separate button', () => {
      // The comment must mention the existing StepEditor pane to prevent a
      // future dev from adding a redundant "Edit Steps" button.
      expect(SOURCE).toMatch(/Edit Steps/);
      expect(SOURCE).toMatch(/StepEditor/);
      expect(SOURCE).toMatch(/existing StepEditor/);
    });
  });

  // ─── Contract 7: props interface shape ────────────────────────────────
  describe('TestCaseHarnessBarProps interface', () => {
    it('accepts caseId, suiteId, projectId, hasFailedStep, onHarnessTriggered, onRerunCase', () => {
      expect(SOURCE).toMatch(/caseId:\s*string\s*\|\s*number\s*\|\s*undefined\s*\|\s*null/);
      expect(SOURCE).toMatch(/suiteId\?:/);
      expect(SOURCE).toMatch(/projectId\?:/);
      expect(SOURCE).toMatch(/hasFailedStep:\s*boolean/);
      expect(SOURCE).toMatch(/onHarnessTriggered\?:/);
      expect(SOURCE).toMatch(/onRerunCase\?:/);
    });
  });

  // ─── Contract 8: LlmFallbackEligible checkbox uses Checkbox from antd ─
  describe('Allow LLM Fallback checkbox', () => {
    it('uses antd Checkbox (not a custom switch) for accessibility', () => {
      expect(SOURCE).toMatch(/<Checkbox/);
      expect(SOURCE).toMatch(/checked=\{llmEligible\}/);
      // llmEligibleSaving flag disables the checkbox during the API call.
      expect(SOURCE).toMatch(/llmEligibleSaving/);
    });
  });
});
