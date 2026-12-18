/**
 * Wave 4 Task 15 — Unit tests for useRunMonitor pure helpers.
 *
 * The buildSaveStep serialization is covered by useRunMonitor.serialization.test.ts.
 * This file covers the remaining pure helpers exported from useRunMonitor.ts:
 *   - getStepScreenshotIndex: unified step → Carousel index lookup
 *     (spec step-driven-page-design §4)
 *   - getStepScreenShortUrls: PascalCase/camelCase screenshot URL extraction
 *   - isAuxiliaryStepAction: detect start/end/login/wait-for-page-load steps
 *     so they can be filtered from displaySteps + saveTestCaseSteps
 *
 * Why pure-function tests (not renderHook):
 *   - vitest config uses `environment: 'node'` (no jsdom).
 *   - These helpers are exported as pure functions with no React deps.
 *
 * Spec ref: step-driven-page-design §4 (getStepScreenshotIndex is the
 * single source of truth for step → Carousel index mapping).
 */
import { describe, it, expect } from 'vitest';
import {
  getStepScreenshotIndex,
  getStepScreenShortUrls,
  isAuxiliaryStepAction,
  canonicalStepSignature,
  STALE_STEPS_CANCELLED,
  type StepScreenshotEntry,
} from '../useRunMonitor';

// --- getStepScreenshotIndex -----------------------------------------------

describe('getStepScreenshotIndex', () => {
  it('returns the flattened index of the first screenshot for the step', () => {
    // Step 1 has 2 urls (indices 0,1), Step 2 has 1 url (index 2).
    // getStepScreenshotIndex returns the FIRST index for a step.
    const entries: StepScreenshotEntry[] = [
      { stepNo: 1, urls: ['a.png', 'b.png'] },
      { stepNo: 2, urls: ['c.png'] },
      { stepNo: 3, urls: ['d.png', 'e.png', 'f.png'] },
    ];
    expect(getStepScreenshotIndex(entries, 1)).toBe(0);
    expect(getStepScreenshotIndex(entries, 2)).toBe(2);
    expect(getStepScreenshotIndex(entries, 3)).toBe(3);
  });

  it('returns null when the step has no screenshots (empty urls)', () => {
    const entries: StepScreenshotEntry[] = [
      { stepNo: 1, urls: ['a.png'] },
      { stepNo: 2, urls: [] }, // step exists but no screenshots
      { stepNo: 3, urls: ['c.png'] },
    ];
    expect(getStepScreenshotIndex(entries, 2)).toBeNull();
  });

  it('returns null when the step is not found', () => {
    const entries: StepScreenshotEntry[] = [
      { stepNo: 1, urls: ['a.png'] },
      { stepNo: 3, urls: ['c.png'] },
    ];
    expect(getStepScreenshotIndex(entries, 2)).toBeNull();
    expect(getStepScreenshotIndex(entries, 99)).toBeNull();
  });

  it('returns null for an empty entries array', () => {
    expect(getStepScreenshotIndex([], 1)).toBeNull();
  });

  it('correctly computes the flattened offset across mixed-length steps', () => {
    // Step 1: 3 urls (indices 0,1,2), Step 2: 0 urls (skipped), Step 3: 2 urls (indices 3,4)
    const entries: StepScreenshotEntry[] = [
      { stepNo: 1, urls: ['1a', '1b', '1c'] },
      { stepNo: 2, urls: [] },
      { stepNo: 3, urls: ['3a', '3b'] },
    ];
    // Step 3 starts at index 3 (3 urls from step 1 + 0 from step 2)
    expect(getStepScreenshotIndex(entries, 3)).toBe(3);
  });

  it('handles a single step with a single screenshot', () => {
    const entries: StepScreenshotEntry[] = [
      { stepNo: 1, urls: ['only.png'] },
    ];
    expect(getStepScreenshotIndex(entries, 1)).toBe(0);
  });

  it('does not match step 10 when looking for step 1 (exact match)', () => {
    // The function uses strict equality (s.stepNo === stepNo), not prefix.
    const entries: StepScreenshotEntry[] = [
      { stepNo: 1, urls: ['a.png'] },
      { stepNo: 10, urls: ['b.png'] },
    ];
    expect(getStepScreenshotIndex(entries, 1)).toBe(0);
    expect(getStepScreenshotIndex(entries, 10)).toBe(1);
  });
});

// --- getStepScreenShortUrls -----------------------------------------------

describe('getStepScreenShortUrls', () => {
  it('reads the PascalCase ScreenShortUrls field', () => {
    const step = { ScreenShortUrls: ['a.png', 'b.png'] };
    expect(getStepScreenShortUrls(step)).toEqual(['a.png', 'b.png']);
  });

  it('reads the camelCase screenShortUrls field', () => {
    const step = { screenShortUrls: ['c.png'] };
    expect(getStepScreenShortUrls(step)).toEqual(['c.png']);
  });

  it('prefers PascalCase ScreenShortUrls over camelCase', () => {
    // Uses ?? — ScreenShortUrls wins when defined.
    const step = {
      ScreenShortUrls: ['pascal.png'],
      screenShortUrls: ['camel.png'],
    };
    expect(getStepScreenShortUrls(step)).toEqual(['pascal.png']);
  });

  it('falls back to camelCase when PascalCase is undefined', () => {
    const step = {
      ScreenShortUrls: undefined,
      screenShortUrls: ['camel.png'],
    };
    expect(getStepScreenShortUrls(step)).toEqual(['camel.png']);
  });

  it('returns [] when both fields are undefined', () => {
    expect(getStepScreenShortUrls({})).toEqual([]);
    expect(getStepScreenShortUrls({ ScreenShortUrls: undefined, screenShortUrls: undefined })).toEqual([]);
  });

  it('returns [] when the step is null/undefined', () => {
    expect(getStepScreenShortUrls(undefined)).toEqual([]);
    expect(getStepScreenShortUrls(null as any)).toEqual([]);
  });

  it('returns [] when the field is not an array (defensive)', () => {
    // Array.isArray check — non-array values return [].
    expect(getStepScreenShortUrls({ ScreenShortUrls: 'not-an-array' as any })).toEqual([]);
    expect(getStepScreenShortUrls({ screenShortUrls: { 0: 'x' } as any })).toEqual([]);
  });

  it('returns [] for an empty array (valid but no screenshots)', () => {
    expect(getStepScreenShortUrls({ ScreenShortUrls: [] })).toEqual([]);
    expect(getStepScreenShortUrls({ screenShortUrls: [] })).toEqual([]);
  });

  it('preserves the array contents without modification', () => {
    const urls = ['x.png', 'y.png', 'z.png'];
    const step = { ScreenShortUrls: urls };
    const result = getStepScreenShortUrls(step);
    expect(result).toBe(urls); // same reference, not a copy
    expect(result).toHaveLength(3);
  });
});

// --- isAuxiliaryStepAction ------------------------------------------------

describe('isAuxiliaryStepAction', () => {
  it('detects "start" prefix actions as auxiliary', () => {
    // "start:10" is the step-count marker; "start test case" is also auxiliary.
    expect(isAuxiliaryStepAction('start:10')).toBe(true);
    expect(isAuxiliaryStepAction('Start the test')).toBe(true);
    expect(isAuxiliaryStepAction('  start  ')).toBe(true); // trimmed
  });

  it('detects "end" prefix actions as auxiliary', () => {
    expect(isAuxiliaryStepAction('end')).toBe(true);
    expect(isAuxiliaryStepAction('End of test case')).toBe(true);
    expect(isAuxiliaryStepAction('  end  ')).toBe(true);
  });

  it('detects "login" anywhere in the action as auxiliary', () => {
    // includes('login') — substring match, not prefix.
    expect(isAuxiliaryStepAction('Login as admin')).toBe(true);
    expect(isAuxiliaryStepAction('Please login first')).toBe(true);
    expect(isAuxiliaryStepAction('LOGIN')).toBe(true); // case-insensitive
  });

  it('detects "workflow formatted prompt words" as auxiliary', () => {
    // The special LLM-prompt-marker action.
    expect(isAuxiliaryStepAction('workflow formatted prompt words')).toBe(true);
    expect(isAuxiliaryStepAction('  Workflow Formatted Prompt Words  ')).toBe(true);
  });

  it('detects "wait for page to load" as auxiliary (no action verb)', () => {
    // hasWait && hasPage && hasLoad && !hasActionVerb
    expect(isAuxiliaryStepAction('wait for page to load')).toBe(true);
    expect(isAuxiliaryStepAction('Wait for Page to Load')).toBe(true);
  });

  it('does NOT treat "click" actions containing wait/page/load as auxiliary', () => {
    // hasActionVerb (click/fill/select/navigate/verify) overrides the
    // wait-for-page-load heuristic — these are real user actions.
    expect(isAuxiliaryStepAction('Click the wait button on the page to load data')).toBe(false);
    expect(isAuxiliaryStepAction('Fill the page load wait input')).toBe(false);
    expect(isAuxiliaryStepAction('Navigate to the wait page and load')).toBe(false);
    expect(isAuxiliaryStepAction('Verify the page load wait completed')).toBe(false);
    expect(isAuxiliaryStepAction('Select the wait option on the load page')).toBe(false);
  });

  it('returns false for normal user actions', () => {
    expect(isAuxiliaryStepAction('Click the Submit button')).toBe(false);
    expect(isAuxiliaryStepAction("Fill 'Username' input with 'admin'")).toBe(false);
    expect(isAuxiliaryStepAction("Select 'US' from 'Country' dropdown")).toBe(false);
    expect(isAuxiliaryStepAction('Verify the results table is displayed')).toBe(false);
    expect(isAuxiliaryStepAction('Navigate to the jobs page')).toBe(false);
  });

  it('returns false for empty / null / undefined action', () => {
    expect(isAuxiliaryStepAction('')).toBe(false);
    expect(isAuxiliaryStepAction('   ')).toBe(false);
    expect(isAuxiliaryStepAction(null as any)).toBe(false);
    expect(isAuxiliaryStepAction(undefined as any)).toBe(false);
  });

  it('does not match "end" as a substring (only prefix)', () => {
    // startsWith('end') — "append" should NOT be auxiliary.
    expect(isAuxiliaryStepAction('Append text to the field')).toBe(false);
    expect(isAuxiliaryStepAction('Mend the broken flow')).toBe(false);
    expect(isAuxiliaryStepAction('Recommend an action')).toBe(false);
  });

  it('does not match "start" as a substring (only prefix)', () => {
    // startsWith('start') — "restart" should NOT be auxiliary via prefix,
    // but 'restart' contains none of the other markers, so it's not auxiliary.
    expect(isAuxiliaryStepAction('Restart the server')).toBe(false);
    expect(isAuxiliaryStepAction('Upstart the service')).toBe(false);
  });

  it('is case-insensitive for all detections', () => {
    expect(isAuxiliaryStepAction('START:10')).toBe(true);
    expect(isAuxiliaryStepAction('END')).toBe(true);
    expect(isAuxiliaryStepAction('LOGIN NOW')).toBe(true);
    expect(isAuxiliaryStepAction('WAIT FOR PAGE TO LOAD')).toBe(true);
  });
});

// --- canonicalStepSignature (Fix B) ----------------------------------------
//
// Fix B: saveTestCaseSteps compares the CURRENT DB steps signature against
// the editor baseline. Identical content → identical signature (no false
// positive); any step_no/action drift → different signature (guard fires).

describe('canonicalStepSignature', () => {
  it('joins step_no:action pairs with |', () => {
    const steps = [
      { step_no: 1, action: 'Click the Submit button' },
      { step_no: 2, action: 'Verify the results table is displayed' },
    ];
    expect(canonicalStepSignature(steps))
      .toBe('1:Click the Submit button|2:Verify the results table is displayed');
  });

  it('returns identical signatures for content-equal step arrays', () => {
    // Same content, different extra fields / field order — signature must match.
    const a = [{ step_no: 1, action: 'Fill form', expectation: 'Saved', contractType: 0 }];
    const b = [{ expectation: 'Saved', action: 'Fill form', step_no: 1 }];
    expect(canonicalStepSignature(a)).toBe(canonicalStepSignature(b));
  });

  it('produces different signatures when an action changes', () => {
    const a = [{ step_no: 1, action: '模拟键盘输入<Enter>' }];
    const b = [{ step_no: 1, action: 'Press the Enter key' }];
    expect(canonicalStepSignature(a)).not.toBe(canonicalStepSignature(b));
  });

  it('produces different signatures when step numbers shift', () => {
    const a = [
      { step_no: 1, action: 'Click' },
      { step_no: 2, action: 'Verify' },
    ];
    const b = [
      { step_no: 1, action: 'Click' },
      { step_no: 3, action: 'Verify' },
    ];
    expect(canonicalStepSignature(a)).not.toBe(canonicalStepSignature(b));
  });

  it('produces different signatures when steps are added or removed', () => {
    const a = [{ step_no: 1, action: 'Click' }];
    const b = [
      { step_no: 1, action: 'Click' },
      { step_no: 2, action: 'Verify' },
    ];
    expect(canonicalStepSignature(a)).not.toBe(canonicalStepSignature(b));
    expect(canonicalStepSignature(b)).not.toBe(canonicalStepSignature(a));
  });

  it('coerces step_no and action via toString', () => {
    // DB JSON may yield string step_no ("1") while editor state has number 1.
    const a = [{ step_no: 1, action: 'Click' }];
    const b = [{ step_no: '1', action: 'Click' }];
    expect(canonicalStepSignature(a)).toBe(canonicalStepSignature(b));
  });

  it('handles missing step_no / action without throwing', () => {
    const steps = [{ action: 'Click' }, { step_no: 2 }, {}];
    expect(canonicalStepSignature(steps)).toBe(':Click|2:|:');
  });

  it('returns empty string for non-array input', () => {
    expect(canonicalStepSignature(null)).toBe('');
    expect(canonicalStepSignature(undefined)).toBe('');
    expect(canonicalStepSignature('not an array' as any)).toBe('');
    expect(canonicalStepSignature({ steps: [] } as any)).toBe('');
  });

  it('returns empty string for an empty array', () => {
    expect(canonicalStepSignature([])).toBe('');
  });
});

// --- STALE_STEPS_CANCELLED (Fix B) ------------------------------------------

describe('STALE_STEPS_CANCELLED marker', () => {
  it('is a unique sentinel string, not null/undefined', () => {
    // runStepsInternal checks `saveRes === STALE_STEPS_CANCELLED` to unwind
    // the run UI quietly. It must never collide with a real axios response.
    expect(typeof STALE_STEPS_CANCELLED).toBe('string');
    expect(STALE_STEPS_CANCELLED.length).toBeGreaterThan(0);
    expect(STALE_STEPS_CANCELLED).not.toBe('__cancelled');
  });

  it('is distinguishable from a TData-like save response', () => {
    // useTestCaseActions.handleSaveData checks res?.data?.Data — the marker
    // has no .data property, so no false success toast fires.
    const marker = STALE_STEPS_CANCELLED as any;
    expect(marker?.data?.Data).toBeUndefined();
    expect((marker as any) === STALE_STEPS_CANCELLED).toBe(true);
  });
});
