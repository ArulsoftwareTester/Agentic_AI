/**
 * Task 6.2 — Unit tests for buildSaveStep (screenshotUrl persistence).
 *
 * Verifies that the save payload serialization includes screenshotUrl so that
 * recorded screenshots survive the save → refresh cycle. Previously the
 * serialization only included 6 fields (step_no, action, expectation, parameter,
 * contractType, originalValue), discarding screenshotUrl and causing recorded
 * screenshots to be lost after the user clicked Save.
 *
 * Spec ref: recording-human-in-the-loop/spec.md §2.1 改动 3 + §5 (TestStepComplete
 * is a JSON column on TestCase, so screenshotUrl is stored as part of the JSON
 * string — no DB migration needed).
 */
import { describe, it, expect } from 'vitest';
import { buildSaveStep } from '../useRunMonitor';

describe('buildSaveStep (Task 6.2 — screenshotUrl persistence)', () => {
  it('includes screenshotUrl when step has a recorded screenshot', () => {
    const step = {
      action: "Select 'English' from 'Language' dropdown",
      expectation: 'Language is changed',
      parameter: 'US',
      originalValue: 'en-US',
      screenshotUrl: '/uploads/recording/run-abc/step_1.png',
    };
    const result = buildSaveStep(step, 1, 0);
    expect(result.screenshotUrl).toBe('/uploads/recording/run-abc/step_1.png');
  });

  it('serializes screenshotUrl as empty string for handwritten steps (no screenshot)', () => {
    const step = {
      action: 'Click the Submit button',
      expectation: 'Form is submitted',
      parameter: '',
      // screenshotUrl intentionally omitted — handwritten step
    };
    const result = buildSaveStep(step, 2, 0);
    expect(result.screenshotUrl).toBe('');
  });

  it('normalizes undefined screenshotUrl to empty string (not "undefined")', () => {
    // Explicitly pass undefined to ensure no "undefined" string leaks into JSON
    const step = {
      action: 'Click the Submit button',
      expectation: '',
      parameter: '',
      screenshotUrl: undefined,
    };
    const result = buildSaveStep(step as any, 3, 0);
    expect(result.screenshotUrl).toBe('');
    expect(result.screenshotUrl).not.toBe('undefined');
  });

  it('preserves all other fields (step_no, action, expectation, screenshotUrl)', () => {
    const step = {
      action: 'Fill the Username input',
      expectation: 'Username is filled',
      parameter: 'admin',
      originalValue: 'default-user',
      screenshotUrl: '/uploads/recording/run-xyz/step_2.png',
    };
    const result = buildSaveStep(step, 5, 2);
    expect(result.step_no).toBe(5);
    expect(result.action).toBe('Fill the Username input');
    expect(result.expectation).toBe('Username is filled');
    // Phase B: variable fields (parameter, contractType, originalValue) are
    // stripped from the TSC save payload — they live in TestCaseVariable table.
    expect((result as any).parameter).toBeUndefined();
    expect((result as any).contractType).toBeUndefined();
    expect((result as any).originalValue).toBeUndefined();
    expect(result.screenshotUrl).toBe('/uploads/recording/run-xyz/step_2.png');
  });

  it('falls back to OriginalValue (capitalized) when originalValue is absent', () => {
    // Phase B: originalValue is a variable field and is no longer serialized.
    // This test now verifies the field is absent regardless of input casing.
    const step = {
      action: 'Click the Submit button',
      expectation: '',
      parameter: '',
      OriginalValue: 'fallback-value',
      screenshotUrl: '/uploads/recording/run-1/step_1.png',
    };
    const result = buildSaveStep(step as any, 1, 0);
    expect((result as any).originalValue).toBeUndefined();
    expect(result.screenshotUrl).toBe('/uploads/recording/run-1/step_1.png');
  });

  it('assigns the provided globalStepNo (1-based, caller-managed)', () => {
    // globalStepNo is managed by the caller (incremented per step across all cases).
    // buildSaveStep should use the value passed in, not compute its own.
    const step = { action: 'A', expectation: '', parameter: '' };
    expect(buildSaveStep(step, 1, 0).step_no).toBe(1);
    expect(buildSaveStep(step, 7, 0).step_no).toBe(7);
    expect(buildSaveStep(step, 100, 0).step_no).toBe(100);
  });

  it('normalizes empty action/expectation to empty strings (not undefined)', () => {
    // Ensure the serialized JSON never contains undefined values (would break JSON.stringify).
    const step = {} as any;
    const result = buildSaveStep(step, 1, 0);
    expect(result.action).toBe('');
    expect(result.expectation).toBe('');
    // Phase B: parameter / originalValue are variable fields and are no longer
    // present on the save payload.
    expect(result.screenshotUrl).toBe('');
  });

  it('excludes contractType from payload (Phase B: variable contracts in TestCaseVariable table)', () => {
    const step = { action: 'X', expectation: '', parameter: 'var1' };
    // Phase B: contractType is a variable field and is no longer serialized.
    expect((buildSaveStep(step, 1, 0) as any).contractType).toBeUndefined();
    expect((buildSaveStep(step, 1, 1) as any).contractType).toBeUndefined();
    expect((buildSaveStep(step, 1, 2) as any).contractType).toBeUndefined();
  });

  it('buildSaveStep_OutputHasNoVariableFields (Phase C Task C4 invariant)', () => {
    // Phase B invariant: ALL three variable fields (parameter, contractType,
    // originalValue) must be absent from buildSaveStep's output regardless of
    // what the input step carries. They live in TestCaseVariable table now and
    // are synced via the TestCaseVariable API, never via the TSC save payload.
    const step = {
      action: "Fill 'Username' input",
      expectation: 'Username is filled',
      parameter: 'admin',
      contractType: 1,
      ContractType: 1,
      originalValue: 'default-user',
      OriginalValue: 'default-user',
      screenshotUrl: '/uploads/recording/run-1/step_1.png',
    };

    const result = buildSaveStep(step as any, 1, 1);

    // Non-variable fields are present and correct.
    expect(result.step_no).toBe(1);
    expect(result.action).toBe("Fill 'Username' input");
    expect(result.expectation).toBe('Username is filled');
    expect(result.screenshotUrl).toBe('/uploads/recording/run-1/step_1.png');

    // All three variable fields (lower + Pascal case) are absent.
    expect((result as any).parameter).toBeUndefined();
    expect((result as any).contractType).toBeUndefined();
    expect((result as any).ContractType).toBeUndefined();
    expect((result as any).originalValue).toBeUndefined();
    expect((result as any).OriginalValue).toBeUndefined();
  });
});
