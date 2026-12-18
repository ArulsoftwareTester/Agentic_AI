/**
 * Source-contract tests for the Batch Stage Operations card added to
 * HarnessConsole.tsx in Task 6 SubTask 6.4.
 *
 * Why a source-contract test (not a render test):
 *   - vitest config uses `environment: 'node'` (no jsdom). Rendering the
 *     full HarnessConsole would require jsdom + @testing-library/react +
 *     antd mocks + axios mocks + react-router mocks — overkill for verifying
 *     that the 4 batch stage buttons are wired to the right harness APIs.
 *   - This test asserts the invariants directly on the source file, following
 *     the same convention as handleStart.logging.source-contract.test.tsx.
 *
 * Contracts under test (Spec: restore-llm-fallback-with-throttling-and-
 * incremental-harness, Task 6 SubTask 6.4):
 *
 *  1. The page imports runStage / reProbe / getHarnessJobStatus from
 *     '@/api/harnessService' — single source of truth for harness APIs.
 *
 *  2. The 4 batch stage buttons render with the exact labels:
 *       - "Batch Re-standardize"   → runStage({ projectId, stage: 'standardize' })
 *       - "Batch Re-resolve"       → runStage({ projectId, stage: 'resolver' })
 *       - "Re-probe Source"        → reProbe({ projectId })
 *       - "Batch Dry-run Validate" → runStage({ projectId, stage: 'quality_gate' })
 *
 *  3. All 4 buttons are disabled when a batch job is currently running
 *     (batchJobStatus?.Status === 'running') to prevent overlapping runs.
 *
 *  4. Each button has a Tooltip explaining when to use it (so users don't
 *     need to read the docs to pick the right stage).
 *
 *  5. The card shows the current batch job status as a Tag in the `extra`
 *     slot (processing Tag when running, success/error Tag when terminal).
 *
 *  6. The progress bar appears only when a batch job is running. It uses
 *     the existing `harnessPulse` CSS animation (already defined globally
 *     for the Choose Mode arrow).
 *
 *  7. The batch handlers all resolve the project ID via resolveBatchProjectId
 *     which looks up projectList by userInputs.project_name — ensuring the
 *     correct DB project ID is sent (not the project name).
 *
 *  8. Polling uses a 2-second interval (setInterval(poll, 2000)) — parity
 *     with TestSuite.tsx's startHarnessJob. The poll timer is cleared on
 *     terminal status (success / failed / cancelled) AND on component unmount.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

const COMPONENT_PATH = join(__dirname, '..', 'HarnessConsole.tsx');
const SOURCE = readFileSync(COMPONENT_PATH, 'utf-8');

describe('HarnessConsole Batch Stage Operations (Task 6 SubTask 6.4) source contract', () => {
  it('component file exists and contains the batch ops card', () => {
    expect(SOURCE.length).toBeGreaterThan(1000);
    expect(SOURCE).toContain('Batch Stage Operations');
  });

  // ─── Contract 1: harnessService imports ───────────────────────────────
  describe('API imports (single source of truth)', () => {
    it('imports runStage / reProbe / getHarnessJobStatus from harnessService', () => {
      // Match the import block. The aliases (harnessRunStage / harnessReProbe)
      // avoid colliding with existing names in the file.
      const importBlock = SOURCE.match(
        /import\s*\{([^}]+)\}\s*from\s*'@\/api\/harnessService'/,
      );
      expect(importBlock).not.toBeNull();
      const imports = importBlock![1];
      expect(imports).toContain('runStage as harnessRunStage');
      expect(imports).toContain('reProbe as harnessReProbe');
      expect(imports).toContain('getHarnessJobStatus');
      expect(imports).toContain('HarnessJobStatus');
    });
  });

  // ─── Contract 2: 4 buttons with exact labels + correct API calls ──────
  describe('4 batch stage buttons', () => {
    it('"Batch Re-standardize" calls runStage with stage=standardize', () => {
      expect(SOURCE).toContain('Batch Re-standardize');
      expect(SOURCE).toMatch(/handleBatchReStandardize/);
      expect(SOURCE).toMatch(
        /harnessRunStage\(\{\s*projectId,\s*stage:\s*'standardize'\s*\}\)/,
      );
    });

    it('"Batch Re-resolve" calls runStage with stage=resolver', () => {
      expect(SOURCE).toContain('Batch Re-resolve');
      expect(SOURCE).toMatch(/handleBatchReResolve/);
      expect(SOURCE).toMatch(
        /harnessRunStage\(\{\s*projectId,\s*stage:\s*'resolver'\s*\}\)/,
      );
    });

    it('"Re-probe Source" calls reProbe with projectId', () => {
      expect(SOURCE).toContain('Re-probe Source');
      expect(SOURCE).toMatch(/handleBatchReProbeSource/);
      expect(SOURCE).toMatch(/harnessReProbe\(\{\s*projectId\s*\}\)/);
    });

    it('"Batch Dry-run Validate" calls runStage with stage=quality_gate', () => {
      expect(SOURCE).toContain('Batch Dry-run Validate');
      expect(SOURCE).toMatch(/handleBatchDryRun/);
      expect(SOURCE).toMatch(
        /harnessRunStage\(\{\s*projectId,\s*stage:\s*'quality_gate'\s*\}\)/,
      );
    });
  });

  // ─── Contract 3: disabled while a batch job is running ────────────────
  describe('disable-while-running guard', () => {
    it('all 4 buttons check batchJobStatus.Status === "running"', () => {
      // The disabled prop pattern is repeated on each button.
      const disabledMatches = SOURCE.match(
        /disabled=\{!!batchJobStatus\s*&&\s*batchJobStatus\.Status\s*===\s*'running'\}/g,
      );
      expect(disabledMatches).not.toBeNull();
      expect(disabledMatches!.length).toBeGreaterThanOrEqual(4);
    });
  });

  // ─── Contract 4: each button has a Tooltip ────────────────────────────
  describe('button tooltips (when-to-use guidance)', () => {
    it('Batch Re-standardize tooltip mentions IntentHints', () => {
      // The tooltip should explain that this regenerates IntentHints.
      const tooltipBlock = SOURCE.match(
        /<Tooltip title="Regenerate IntentHints[^"]*">[\s\S]*?Batch Re-standardize/,
      );
      expect(tooltipBlock).not.toBeNull();
    });

    it('Batch Re-resolve tooltip mentions menu_path / url', () => {
      const tooltipBlock = SOURCE.match(
        /<Tooltip title="Re-resolve menu_path\s*\/\s*url[^"]*">[\s\S]*?Batch Re-resolve/,
      );
      expect(tooltipBlock).not.toBeNull();
    });

    it('Re-probe Source tooltip mentions source_probe', () => {
      const tooltipBlock = SOURCE.match(
        /<Tooltip title="Re-probe project source code[^"]*">[\s\S]*?Re-probe Source/,
      );
      expect(tooltipBlock).not.toBeNull();
    });

    it('Batch Dry-run Validate tooltip mentions quality_gate', () => {
      const tooltipBlock = SOURCE.match(
        /<Tooltip title="Dry-run validate generated scripts[^"]*">[\s\S]*?Batch Dry-run Validate/,
      );
      expect(tooltipBlock).not.toBeNull();
    });
  });

  // ─── Contract 5: status Tag in card extra slot ────────────────────────
  describe('card extra status Tag', () => {
    it('renders processing Tag when batchJobStatus.Status === "running"', () => {
      expect(SOURCE).toMatch(/batchJobStatus\?\.Status\s*===\s*'running'/);
      expect(SOURCE).toMatch(/<Tag color="processing" icon=\{<LoadingOutlined\s*\/>\}>/);
    });

    it('renders success/error Tag when terminal', () => {
      expect(SOURCE).toMatch(
        /batchJobStatus\.Status\s*===\s*'success'\s*\?\s*'success'\s*:\s*'error'/,
      );
    });
  });

  // ─── Contract 6: progress bar uses harnessPulse animation ─────────────
  describe('progress bar', () => {
    it('appears only when batchJobStatus.Status === "running"', () => {
      // The progress bar block is wrapped in
      // `{batchJobStatus?.Status === 'running' && (...)}`.
      expect(SOURCE).toMatch(
        /\{batchJobStatus\?\.Status\s*===\s*'running'\s*&&\s*\(/,
      );
    });

    it('uses the harnessPulse CSS animation (existing global keyframe)', () => {
      expect(SOURCE).toMatch(/animation:\s*'harnessPulse 1\.5s infinite'/);
    });
  });

  // ─── Contract 7: resolveBatchProjectId lookup ─────────────────────────
  describe('project ID resolution', () => {
    it('resolveBatchProjectId looks up projectList by userInputs.project_name', () => {
      expect(SOURCE).toMatch(/const resolveBatchProjectId/);
      expect(SOURCE).toMatch(
        /projectList\.find\(\(p\)\s*=>\s*p\.name\s*===\s*name\)/,
      );
    });

    it('returns empty string when project_name is empty', () => {
      // The handler must early-return with an error message when projectId
      // is empty — guards against sending an undefined projectId to the API.
      expect(SOURCE).toMatch(
        /if\s*\(!projectId\)\s*\{[\s\S]*?Please select a project first/,
      );
    });
  });

  // ─── Contract 8: polling interval + cleanup ───────────────────────────
  describe('polling lifecycle', () => {
    it('uses a 2-second poll interval (parity with TestSuite.tsx)', () => {
      expect(SOURCE).toMatch(/setInterval\(poll,\s*2000\)/);
    });

    it('clears the poll timer on terminal status', () => {
      // stopBatchPoll is called inside the poll when Status is success,
      // failed, or cancelled.
      const stopCalls = SOURCE.match(/stopBatchPoll\(\)/g);
      expect(stopCalls).not.toBeNull();
      // At least 2 calls: success branch + failed/cancelled branch.
      expect(stopCalls!.length).toBeGreaterThanOrEqual(2);
    });

    it('clears the poll timer on component unmount', () => {
      // useEffect with a cleanup return that clears the timer.
      expect(SOURCE).toMatch(
        /useEffect\(\(\)\s*=>\s*\{[\s\S]*?return\s*\(\)\s*=>\s*\{[\s\S]*?clearInterval\(batchPollTimer\)/,
      );
    });

    it('getHarnessJobStatus is called inside the poll function', () => {
      expect(SOURCE).toMatch(/getHarnessJobStatus\(result\.jobId\)/);
    });
  });

  // ─── Contract 9: state shape ──────────────────────────────────────────
  describe('batch state shape', () => {
    it('declares batchJobStatus / batchJobLabel / batchPollTimer / batchLoading state', () => {
      expect(SOURCE).toMatch(/const\s*\[batchJobStatus,\s*setBatchJobStatus\]/);
      expect(SOURCE).toMatch(/const\s*\[batchJobLabel,\s*setBatchJobLabel\]/);
      expect(SOURCE).toMatch(/const\s*\[batchPollTimer,\s*setBatchPollTimer\]/);
      expect(SOURCE).toMatch(/const\s*\[batchLoading,\s*setBatchLoading\]/);
    });

    it('batchLoading is a string union of the 4 button keys', () => {
      // The type annotation must be a union of the 4 button keys + ''.
      expect(SOURCE).toMatch(
        /useState<string>\(''\)\s*;\s*\/\/\s*''\s*\|\s*'standardize'\s*\|\s*'resolver'\s*\|\s*'quality_gate'\s*\|\s*'reprobe'/,
      );
    });
  });
});
