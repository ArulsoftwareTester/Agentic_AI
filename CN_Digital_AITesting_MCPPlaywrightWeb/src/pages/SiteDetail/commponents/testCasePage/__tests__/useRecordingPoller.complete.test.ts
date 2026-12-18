/**
 * B8 fix unit tests: RecordingCompleted does NOT auto-close the panel.
 *
 * Regression evidence (runGuid=5f46bce1, 2026-07-23):
 *   - User clicked "Complete" after recording patch steps.
 *   - useRecordingPoller detected RecordingCompleted status.
 *   - Code called setShowModal(false) immediately → panel disappeared.
 *   - User: "录制完点了complete，录制面板就消失了，要等我关闭了再消失，
 *     不要主动消失"
 *
 * Fix:
 *   - Removed setShowModal(false) from the RecordingCompleted branch.
 *   - Showed a success message instead ("X recorded step(s) inserted.
 *     Close the panel when ready.").
 *   - User manually closes the panel via the dismiss/close button.
 *
 * Why a source-contract test (not a hook render test):
 *   - vitest config uses `environment: 'node'` (no jsdom). Rendering the
 *     hook would require jsdom + @testing-library/react + antd message
 *     mocks — overkill for a behavior contract.
 *   - This test asserts the invariants directly on the source file:
 *       1. RecordingCompleted branch MUST NOT call setShowModal(false).
 *       2. RecordingCompleted branch MUST show a success message.
 *       3. Timeout branch MUST still call setShowModal(false) — only the
 *          Completed branch was changed, not the Timeout branch.
 *       4. User-initiated close actions (handleSkip, handleAbortCase,
 *          handleCancelRecording, handleDismissModal) MUST still be
 *          able to close the modal.
 *
 * Trade-offs:
 *   - Brittle: if the code is refactored (e.g., setShowModal(false)
 *     moves into a helper), the test may pass while the bug regresses.
 *   - However, this is the only way to test this contract without jsdom.
 *   - The contract is documented in the comment above the fix, so
 *     future refactors will see the warning.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';
import {
  RECORDING_STATUS,
  TRIGGER_TYPE,
  RunPhase,
  runPhaseReducer,
  type RunPhaseAction,
} from '../useRecordingPoller';

const HOOK_PATH = join(__dirname, '..', 'useRecordingPoller.ts');
const SOURCE = readFileSync(HOOK_PATH, 'utf-8');

// ─── Helper: extract a branch block from source ─────────────────────────
//
// Given a source string and a start marker (e.g., "} else if (nextStatus === RECORDING_STATUS.RecordingCompleted)"),
// returns the text from the start marker to the matching closing brace.
// Uses brace counting (does NOT parse strings/comments — callers must use
// setShowModal(false); with semicolon to distinguish code from comments).
function extractBranch(source: string, startMarker: string): string | null {
  const startIdx = source.indexOf(startMarker);
  if (startIdx === -1) return null;
  // Find the opening brace of the branch body.
  const condEnd = source.indexOf('{', startIdx);
  if (condEnd === -1) return null;
  let depth = 1;
  let i = condEnd + 1;
  while (i < source.length && depth > 0) {
    const ch = source[i];
    if (ch === '{') depth++;
    else if (ch === '}') depth--;
    i++;
  }
  return source.slice(startIdx, i);
}

// Code-vs-comment discriminator: real setShowModal(false) calls end with
// a semicolon (e.g., `setShowModal(false);`). Comments like "之前自动
// setShowModal(false) 导致面板立即消失" do NOT have a trailing semicolon.
// Using setShowModal(false); avoids false positives from comment text.
const SET_MODAL_FALSE_CODE = 'setShowModal(false);';
const SET_MODAL_TRUE_CODE = 'setShowModal(true);';

// ─── Tests ──────────────────────────────────────────────────────────────

describe('B8: RecordingCompleted does NOT auto-close the panel', () => {
  describe('RECORDING_STATUS / TRIGGER_TYPE enum contract', () => {
    it('RECORDING_STATUS.RecordingCompleted is "RecordingCompleted"', () => {
      expect(RECORDING_STATUS.RecordingCompleted).toBe('RecordingCompleted');
    });

    it('RECORDING_STATUS.Timeout is "Timeout"', () => {
      expect(RECORDING_STATUS.Timeout).toBe('Timeout');
    });

    it('TRIGGER_TYPE has Failure and Pause values', () => {
      expect(TRIGGER_TYPE.Failure).toBe('Failure');
      expect(TRIGGER_TYPE.Pause).toBe('Pause');
    });
  });

  describe('RecordingCompleted branch contract', () => {
    // Use "} else if (" prefix to avoid matching the L238 inline check
    // `if (nextStatus === None || nextStatus === Timeout)`.
    const branch = extractBranch(
      SOURCE,
      '} else if (nextStatus === RECORDING_STATUS.RecordingCompleted)'
    );

    it('branch exists in source', () => {
      expect(branch).not.toBeNull();
    });

    it('does NOT call setShowModal(false); — user must close manually', () => {
      // B8 fix: removed auto-close. If this assertion fails, someone
      // re-added setShowModal(false); to the RecordingCompleted branch.
      // NOTE: we search for `setShowModal(false);` (with semicolon) to
      // distinguish real code from comment text like "之前自动
      // setShowModal(false) 导致面板立即消失" (no semicolon).
      expect(branch).not.toContain(SET_MODAL_FALSE_CODE);
    });

    it('shows a success message with "recorded step(s) inserted"', () => {
      // The fix shows: "${steps.length} recorded step(s) inserted. Close the panel when ready."
      expect(branch).toMatch(/recorded step\(s\) inserted/);
      expect(branch).toMatch(/Close the panel when ready/);
    });

    it('still sets handledRef.current = true (prevents duplicate handling)', () => {
      // This flag prevents the same Recording period from being handled twice.
      expect(branch).toContain('handledRef.current = true');
    });

    it('still removes the recording from the active map', () => {
      // The recording is removed from the multi-concurrent list so other
      // cases can be processed. This is NOT the same as closing the modal.
      expect(branch).toContain('removeActiveRecording');
    });

    it('fetches recorded steps from the backend', () => {
      // The fix preserves the step-fetching loop (max 30s wait).
      expect(branch).toContain('fetchRecordedSteps');
    });

    it('comment documents why auto-close was removed (B8 traceability)', () => {
      // The comment "Do NOT auto-close: user closes the panel manually"
      // must be present so future maintainers see the intent.
      expect(branch).toContain('Do NOT auto-close');
    });
  });

  describe('Timeout branch still auto-closes (only Completed was changed)', () => {
    // Use "} else if (" prefix — `nextStatus === RECORDING_STATUS.Timeout`
    // also appears in the L238 inline `if (None || Timeout)` check, which
    // is a different code path (handledRef reset, not modal close).
    const branch = extractBranch(
      SOURCE,
      '} else if (nextStatus === RECORDING_STATUS.Timeout)'
    );

    it('branch exists in source', () => {
      expect(branch).not.toBeNull();
    });

    it('Timeout branch DOES call setShowModal(false); — timeout is a real close', () => {
      // Only RecordingCompleted was changed. Timeout still closes the panel
      // because a 30min timeout means the case is marked failed (no patch).
      expect(branch).toContain(SET_MODAL_FALSE_CODE);
    });
  });

  describe('User-initiated close actions still work', () => {
    it('handleSkip closes the modal (user dismissed recording)', () => {
      // Skip is a user action — should close the modal.
      // Find the handleSkip function block.
      const skipIdx = SOURCE.indexOf('const handleSkip');
      expect(skipIdx, 'handleSkip not found').toBeGreaterThan(-1);
      const skipBlock = SOURCE.slice(skipIdx, SOURCE.indexOf('}, [', skipIdx) + 1);
      expect(skipBlock).toContain(SET_MODAL_FALSE_CODE);
    });

    it('handleAbortCase closes the modal (user aborted the case)', () => {
      const idx = SOURCE.indexOf('const handleAbortCase');
      expect(idx, 'handleAbortCase not found').toBeGreaterThan(-1);
      const block = SOURCE.slice(idx, SOURCE.indexOf('}, [', idx) + 1);
      expect(block).toContain(SET_MODAL_FALSE_CODE);
    });

    it('handleCancelRecording closes the modal (user cancelled recording)', () => {
      const idx = SOURCE.indexOf('const handleCancelRecording');
      expect(idx, 'handleCancelRecording not found').toBeGreaterThan(-1);
      const block = SOURCE.slice(idx, SOURCE.indexOf('}, [', idx) + 1);
      expect(block).toContain(SET_MODAL_FALSE_CODE);
    });

    it('handleDismissModal closes the modal (user clicked close)', () => {
      const idx = SOURCE.indexOf('const handleDismissModal');
      expect(idx, 'handleDismissModal not found').toBeGreaterThan(-1);
      const block = SOURCE.slice(idx, SOURCE.indexOf('}, [', idx) + 1);
      expect(block).toContain(SET_MODAL_FALSE_CODE);
    });
  });

  describe('RecordingInProgress branch still shows the modal', () => {
    const branch = extractBranch(
      SOURCE,
      '} else if (nextStatus === RECORDING_STATUS.RecordingInProgress)'
    );

    it('branch exists in source', () => {
      expect(branch).not.toBeNull();
    });

    it('RecordingInProgress branch calls setShowModal(true);', () => {
      // While recording is in progress, the modal MUST be visible.
      expect(branch).toContain(SET_MODAL_TRUE_CODE);
    });
  });
});

// ─── Wave 2 Task 6: 60s polling interval ────────────────────────────────
//
// Spec: arch-debt-paydown-from-phase4-audit Wave 2 Task 6
//
// Before: POLL_INTERVAL_MS = 3_000 (3s)
//   - Caused excessive polling traffic and B8 race condition symptoms
//   - Spec §8 mandates 60s polling cycle
//
// After: POLL_INTERVAL_MS = 60_000 (60s)
//
// Why a source-contract test (not a hook render test):
//   - Same rationale as B8 tests above: vitest uses node env (no jsdom),
//     so we assert on the source file directly.
//   - Verifies the constant value AND that setInterval is invoked with it.
describe('Wave 2 Task 6: 60s polling interval', () => {
  it('POLL_INTERVAL_MS constant equals 60_000 (not 3_000)', () => {
    // Extract the constant declaration line.
    const match = SOURCE.match(/const POLL_INTERVAL_MS\s*=\s*(\d+[\d_]*)/);
    expect(match, 'POLL_INTERVAL_MS declaration not found').not.toBeNull();
    const value = Number(match![1].replace(/_/g, ''));
    expect(value).toBe(60_000);
  });

  it('POLL_INTERVAL_MS is NOT 3_000 (regression guard)', () => {
    // Explicit guard: if someone reverts to 3s, this test fails.
    const match = SOURCE.match(/const POLL_INTERVAL_MS\s*=\s*(\d+[\d_]*)/);
    expect(match, 'POLL_INTERVAL_MS declaration not found').not.toBeNull();
    const value = Number(match![1].replace(/_/g, ''));
    expect(value).not.toBe(3_000);
  });

  it('setInterval is called with POLL_INTERVAL_MS', () => {
    // The polling setup must pass POLL_INTERVAL_MS as the setInterval delay.
    // We look for the setInterval call pattern in startPolling.
    // Note: use [\s\S]*? (non-greedy, allows ')') because the callback
    // `() => { void pollOnce(guid); }` contains parentheses — `[^)]*`
    // would stop at the first ')' inside the arrow function.
    expect(SOURCE).toMatch(/setInterval\([\s\S]*?POLL_INTERVAL_MS\s*\)/);
  });

  it('comment documents the 60s spec rationale (was 3s)', () => {
    // The constant comment must mention "60s" + "spec" so future maintainers
    // understand why the value is what it is and don't blindly change it.
    const constIdx = SOURCE.indexOf('const POLL_INTERVAL_MS');
    expect(constIdx).toBeGreaterThan(-1);
    // Look backwards from the declaration for the JSDoc comment.
    const commentBlock = SOURCE.slice(Math.max(0, constIdx - 200), constIdx);
    expect(commentBlock).toMatch(/60s/);
    expect(commentBlock).toMatch(/spec/i);
  });

  it('isFetchingRef guard is simple (no inner 30s setTimeout lock)', () => {
    // Wave 2 Task 6 also requires the inner isFetchingRef 30s lock to be
    // removed (replaced with a simple guard + clear in finally).
    // The current implementation already uses the simple pattern:
    //   if (isFetchingRef.current) return;
    //   isFetchingRef.current = true;
    //   try { ... } finally { isFetchingRef.current = false; }
    //
    // This test guards against re-introducing a setTimeout-based lock.
    const pollOnceIdx = SOURCE.indexOf('const pollOnce');
    expect(pollOnceIdx).toBeGreaterThan(-1);
    const pollOnceBlock = SOURCE.slice(
      pollOnceIdx,
      SOURCE.indexOf('}, [', pollOnceIdx) + 1
    );
    // Guard at the top.
    expect(pollOnceBlock).toContain('if (isFetchingRef.current) return;');
    // Clear in finally.
    expect(pollOnceBlock).toContain('isFetchingRef.current = false;');
    // No setTimeout inside pollOnce (the only setTimeout allowed is the
    // 1500ms retry inside the RecordingCompleted step-fetch loop, which
    // is NOT a lock — it's a polling retry for steps).
    // We check there is no setTimeout(...30_000) or setTimeout(...30000)
    // used as a fetch lock.
    expect(pollOnceBlock).not.toMatch(/setTimeout\([^)]*30[_]?000/);
  });
});

// ─── Wave 4 Task 12: RunPhase state machine ────────────────────────────
//
// Spec: arch-debt-paydown-from-phase4-audit Wave 4 Task 12
//
// These tests verify the pure reducer function (runPhaseReducer) — no hook
// rendering required (vitest uses node env, no jsdom). The reducer is the
// new source of truth for `recordingCompleting`, replacing the scattered
// `recordingCompletingRef.current = ...` mutations.
//
// Test strategy:
//   1. Pure reducer transition tests (the spec's required tests + extra
//      coverage for every action and every clear path).
//   2. Source-contract tests (the hook dispatches the right actions at the
//      right places, and the backward-compat sync effect exists).
describe('Wave 4 Task 12: RunPhase state machine', () => {
  // ─── Pure reducer transition tests ───────────────────────────────────
  describe('runPhaseReducer transitions', () => {
    it('transitions Idle → Launching → Running → Recording → RecordingCompleting → Finished', () => {
      let state: { phase: RunPhase; recordingCompleting: boolean } = {
        phase: RunPhase.Idle,
        recordingCompleting: false,
      };
      state = runPhaseReducer(state, { type: 'LAUNCH' });
      expect(state.phase).toBe(RunPhase.Launching);
      state = runPhaseReducer(state, { type: 'RUN_STARTED' });
      expect(state.phase).toBe(RunPhase.Running);
      state = runPhaseReducer(state, { type: 'RECORDING_DETECTED' });
      expect(state.phase).toBe(RunPhase.Recording);
      state = runPhaseReducer(state, { type: 'RECORDING_COMPLETE_CLICKED' });
      expect(state.phase).toBe(RunPhase.RecordingCompleting);
      expect(state.recordingCompleting).toBe(true);
      state = runPhaseReducer(state, { type: 'CASE_FINISHED' });
      expect(state.phase).toBe(RunPhase.Finished);
      expect(state.recordingCompleting).toBe(false);
    });

    it('preserves recordingCompleting=true during RECORDING_STEPS_INSERTED (B8 fix)', () => {
      let state = { phase: RunPhase.RecordingCompleting, recordingCompleting: true };
      state = runPhaseReducer(state, { type: 'RECORDING_STEPS_INSERTED' });
      expect(state.recordingCompleting).toBe(true); // NOT cleared
      expect(state.phase).toBe(RunPhase.RecordingCompleting);
    });

    it('LAUNCH resets recordingCompleting to false', () => {
      const state = { phase: RunPhase.RecordingCompleting, recordingCompleting: true };
      const next = runPhaseReducer(state, { type: 'LAUNCH' });
      expect(next.phase).toBe(RunPhase.Launching);
      expect(next.recordingCompleting).toBe(false);
    });

    it('RUN_STARTED resets recordingCompleting to false', () => {
      const state = { phase: RunPhase.RecordingCompleting, recordingCompleting: true };
      const next = runPhaseReducer(state, { type: 'RUN_STARTED' });
      expect(next.phase).toBe(RunPhase.Running);
      expect(next.recordingCompleting).toBe(false);
    });

    it('RECORDING_DETECTED preserves recordingCompleting (defensive)', () => {
      // If recording was already completing (rare), detecting a new Recording
      // status should NOT silently clear the guard.
      const state = { phase: RunPhase.RecordingCompleting, recordingCompleting: true };
      const next = runPhaseReducer(state, { type: 'RECORDING_DETECTED' });
      expect(next.phase).toBe(RunPhase.Recording);
      expect(next.recordingCompleting).toBe(true);
    });

    it('RECORDING_COMPLETE_CLICKED sets recordingCompleting to true', () => {
      const state = { phase: RunPhase.Recording, recordingCompleting: false };
      const next = runPhaseReducer(state, { type: 'RECORDING_COMPLETE_CLICKED' });
      expect(next.phase).toBe(RunPhase.RecordingCompleting);
      expect(next.recordingCompleting).toBe(true);
    });

    it('CASE_FINISHED clears recordingCompleting to false', () => {
      const state = { phase: RunPhase.RecordingCompleting, recordingCompleting: true };
      const next = runPhaseReducer(state, { type: 'CASE_FINISHED' });
      expect(next.phase).toBe(RunPhase.Finished);
      expect(next.recordingCompleting).toBe(false);
    });

    it('USER_SWITCHED_VIEW resets to Idle + clears guard (B8 clear path 1)', () => {
      const state = { phase: RunPhase.RecordingCompleting, recordingCompleting: true };
      const next = runPhaseReducer(state, { type: 'USER_SWITCHED_VIEW' });
      expect(next.phase).toBe(RunPhase.Idle);
      expect(next.recordingCompleting).toBe(false);
    });

    it('CASE_CHANGED resets to Idle + clears guard (B8 clear path 2)', () => {
      const state = { phase: RunPhase.RecordingCompleting, recordingCompleting: true };
      const next = runPhaseReducer(state, { type: 'CASE_CHANGED' });
      expect(next.phase).toBe(RunPhase.Idle);
      expect(next.recordingCompleting).toBe(false);
    });

    it('NEW_RUN_STARTED resets to Idle + clears guard (B8 clear path 3)', () => {
      const state = { phase: RunPhase.RecordingCompleting, recordingCompleting: true };
      const next = runPhaseReducer(state, { type: 'NEW_RUN_STARTED' });
      expect(next.phase).toBe(RunPhase.Idle);
      expect(next.recordingCompleting).toBe(false);
    });

    it('unknown action type returns state unchanged (defensive)', () => {
      const state = { phase: RunPhase.Recording, recordingCompleting: true };
      // Cast to any to simulate an unknown action at runtime.
      const next = runPhaseReducer(state, { type: 'UNKNOWN' } as any);
      expect(next).toBe(state); // same reference, no change
    });
  });

  // ─── Enum value contract ────────────────────────────────────────────
  describe('RunPhase enum values', () => {
    it('has all 6 phases with string values matching their names', () => {
      expect(RunPhase.Idle).toBe('Idle');
      expect(RunPhase.Launching).toBe('Launching');
      expect(RunPhase.Running).toBe('Running');
      expect(RunPhase.Recording).toBe('Recording');
      expect(RunPhase.RecordingCompleting).toBe('RecordingCompleting');
      expect(RunPhase.Finished).toBe('Finished');
    });
  });

  // ─── Source-contract: hook dispatches + sync effect ─────────────────
  //
  // These verify the hook wires the reducer correctly (same approach as the
  // B8 tests: assert on source text since vitest uses node env).
  describe('hook integration (source-contract)', () => {
    it('RunPhase enum is exported', () => {
      expect(SOURCE).toMatch(/export\s+enum\s+RunPhase\b/);
    });

    it('runPhaseReducer is exported', () => {
      expect(SOURCE).toMatch(/export\s+function\s+runPhaseReducer\b/);
    });

    it('RunPhaseState and RunPhaseAction types are exported', () => {
      expect(SOURCE).toMatch(/export\s+interface\s+RunPhaseState\b/);
      expect(SOURCE).toMatch(/export\s+type\s+RunPhaseAction\b/);
    });

    it('useReducer is imported from react', () => {
      expect(SOURCE).toMatch(/useReducer/);
    });

    it('useReducer is called with runPhaseReducer', () => {
      expect(SOURCE).toMatch(/useReducer\(\s*runPhaseReducer/);
    });

    it('handleStopRecording dispatches RECORDING_COMPLETE_CLICKED (replaces ref = true)', () => {
      const idx = SOURCE.indexOf('const handleStopRecording');
      expect(idx, 'handleStopRecording not found').toBeGreaterThan(-1);
      const block = SOURCE.slice(idx, SOURCE.indexOf('}, [', idx) + 1);
      expect(block).toContain("dispatchRunPhase({ type: 'RECORDING_COMPLETE_CLICKED' })");
      // The old direct ref write must be gone from this function.
      expect(block).not.toContain('recordingCompletingRef.current = true');
    });

    it('handleStopRecording dispatches CASE_FINISHED on API failure (replaces ref = false)', () => {
      const idx = SOURCE.indexOf('const handleStopRecording');
      const block = SOURCE.slice(idx, SOURCE.indexOf('}, [', idx) + 1);
      // Two failure branches (API returned non-success + catch) both dispatch.
      // Use the dispatch call pattern (not bare CASE_FINISHED) to avoid
      // matching the word in comments.
      const matches = block.match(/dispatchRunPhase\(\{ type: 'CASE_FINISHED' \}\)/g);
      expect(matches, 'expected 2 CASE_FINISHED dispatches in handleStopRecording').not.toBeNull();
      expect(matches!.length).toBe(2);
      expect(block).not.toContain('recordingCompletingRef.current = false');
    });

    it('RecordingCompleted branch dispatches RECORDING_STEPS_INSERTED when steps > 0', () => {
      const branch = extractBranch(
        SOURCE,
        '} else if (nextStatus === RECORDING_STATUS.RecordingCompleted)'
      );
      expect(branch, 'RecordingCompleted branch not found').not.toBeNull();
      expect(branch).toContain("dispatchRunPhase({ type: 'RECORDING_STEPS_INSERTED' })");
    });

    it('RecordingCompleted branch dispatches CASE_FINISHED when no steps captured', () => {
      const branch = extractBranch(
        SOURCE,
        '} else if (nextStatus === RECORDING_STATUS.RecordingCompleted)'
      );
      expect(branch).not.toBeNull();
      // The no-steps path must dispatch CASE_FINISHED, not write the ref.
      expect(branch).toContain("dispatchRunPhase({ type: 'CASE_FINISHED' })");
      expect(branch).not.toContain('recordingCompletingRef.current = false');
    });

    it('Recording branch dispatches RECORDING_DETECTED', () => {
      const branch = extractBranch(
        SOURCE,
        '} else if (nextStatus === RECORDING_STATUS.Recording)'
      );
      // The Recording branch is the first `if` not `else if` — fall back.
      const alt = branch ?? extractBranch(SOURCE, 'if (nextStatus === RECORDING_STATUS.Recording)');
      expect(alt, 'Recording branch not found').not.toBeNull();
      expect(alt).toContain("dispatchRunPhase({ type: 'RECORDING_DETECTED' })");
    });

    it('resetRecordingState dispatches CASE_CHANGED', () => {
      const idx = SOURCE.indexOf('const resetRecordingState');
      expect(idx, 'resetRecordingState not found').toBeGreaterThan(-1);
      const block = SOURCE.slice(idx, SOURCE.indexOf('}, [', idx) + 1);
      expect(block).toContain("dispatchRunPhase({ type: 'CASE_CHANGED' })");
    });

    it('runGuid-change effect dispatches NEW_RUN_STARTED', () => {
      // Find the runGuid-change effect block.
      const effectIdx = SOURCE.indexOf('// runGuid 切换时重置状态');
      expect(effectIdx, 'runGuid-change effect comment not found').toBeGreaterThan(-1);
      const block = SOURCE.slice(effectIdx, SOURCE.indexOf('}, [runGuid]);', effectIdx) + 20);
      expect(block).toContain("dispatchRunPhase({ type: 'NEW_RUN_STARTED' })");
    });

    it('one-way sync effect pushes reducer state to recordingCompletingRef', () => {
      // The sync effect must exist and write recordingCompletingRef.current
      // from runPhaseState.recordingCompleting.
      expect(SOURCE).toMatch(
        /recordingCompletingRef\.current\s*=\s*runPhaseState\.recordingCompleting/
      );
    });

    it('no direct recordingCompletingRef.current = true/false writes remain (except sync effect)', () => {
      // All direct writes should be gone — only the sync effect writes the ref.
      // Count occurrences of `recordingCompletingRef.current =` in the source.
      const writeMatches = SOURCE.match(/recordingCompletingRef\.current\s*=/g);
      expect(writeMatches, 'expected at least the sync effect write').not.toBeNull();
      // Exactly 1 write: the sync effect. No more direct mutations.
      expect(writeMatches!.length).toBe(1);
    });

    it('hook returns phase + recordingCompleting + dispatchRunPhase', () => {
      // The return object must expose the reducer state + dispatch.
      expect(SOURCE).toMatch(/phase:\s*runPhaseState\.phase/);
      expect(SOURCE).toMatch(/recordingCompleting:\s*runPhaseState\.recordingCompleting/);
      expect(SOURCE).toMatch(/dispatchRunPhase,/);
    });
  });

  // ─── B8 semantic preservation ───────────────────────────────────────
  describe('B8 fix semantics preserved', () => {
    it('recordingCompleting stays true from COMPLETE_CLICKED through STEPS_INSERTED', () => {
      // The critical B8 invariant: once the user clicks Complete, the guard
      // stays up so runMonitor won't switch to run view. Only an explicit
      // clear event (view switch / case change / new run / case finished)
      // brings it down.
      let state = { phase: RunPhase.Idle, recordingCompleting: false };
      state = runPhaseReducer(state, { type: 'RECORDING_COMPLETE_CLICKED' });
      expect(state.recordingCompleting).toBe(true);
      // Steps inserted — guard stays up (B8 fix).
      state = runPhaseReducer(state, { type: 'RECORDING_STEPS_INSERTED' });
      expect(state.recordingCompleting).toBe(true);
      // A spurious second RECORDING_DETECTED (e.g., re-poll) — guard stays up.
      state = runPhaseReducer(state, { type: 'RECORDING_DETECTED' });
      expect(state.recordingCompleting).toBe(true);
    });

    it('recordingCompleting only cleared by the 4 explicit clear events', () => {
      const clearActions: Array<RunPhaseAction['type']> = [
        'USER_SWITCHED_VIEW',
        'CASE_CHANGED',
        'NEW_RUN_STARTED',
        'CASE_FINISHED',
      ];
      for (const type of clearActions) {
        const state = { phase: RunPhase.RecordingCompleting, recordingCompleting: true };
        const next = runPhaseReducer(state, { type } as any);
        expect(next.recordingCompleting, `${type} should clear recordingCompleting`).toBe(false);
      }
    });

    it('LAUNCH and RUN_STARTED also clear recordingCompleting (new run resets guard)', () => {
      // These are "new run" semantic equivalents — the guard from a prior
      // recording must not leak into a new launch/run.
      let state = { phase: RunPhase.RecordingCompleting, recordingCompleting: true };
      expect(runPhaseReducer(state, { type: 'LAUNCH' }).recordingCompleting).toBe(false);
      expect(runPhaseReducer(state, { type: 'RUN_STARTED' }).recordingCompleting).toBe(false);
    });
  });
});
