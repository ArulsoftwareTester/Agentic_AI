/**
 * Phase C Task C4 — Unit tests for tscVariableAdapter (Phase B variable stripping).
 *
 * Phase B stripped variable contracts (parameter, contractType, originalValue)
 * from TSC JSON; they now live in the suite-specific TestCaseVariable table.
 * tscVariableAdapter.ts exposes two pure adapters used by useRunMonitor and the
 * StepEditor save path:
 *   - stripVariableFields: removes variable fields from a step object
 *   - buildSaveStepWithoutVariables: builds a save payload with only non-variable
 *     fields (step_no, action, expectation, screenshotUrl, record_intenthint)
 *
 * Why pure-function tests (not renderHook):
 *   - vitest config uses `environment: 'node'` (no jsdom).
 *   - These adapters are exported as pure functions with no React deps,
 *     so they can be imported and called directly.
 */
import { describe, it, expect } from 'vitest';
import {
  stripVariableFields,
  buildSaveStepWithoutVariables,
} from '../tscVariableAdapter';
import type { TestStepItem } from '../useStepEditor';

// ─── stripVariableFields ────────────────────────────────────────────────

describe('stripVariableFields (Phase B — variable field stripping)', () => {
  it('stripVariableFields_RemovesVariableFields', () => {
    // Arrange: a step carrying all three Phase B variable fields (lower +
    // Pascal case). stripVariableFields must drop every one of them.
    const step = {
      step_no: 1,
      action: "Select 'US' from 'Country' dropdown",
      expectation: 'Country is selected',
      parameter: 'US',
      contractType: 1,
      ContractType: 1,
      originalValue: 'en-US',
    };

    const result = stripVariableFields(step);

    // All three lower-case variable fields must be absent from the output.
    expect((result as any).parameter).toBeUndefined();
    expect((result as any).contractType).toBeUndefined();
    expect((result as any).originalValue).toBeUndefined();
    // The Pascal-case variable field must also be stripped (test the
    // adapter's destructuring of both casings).
    expect((result as any).ContractType).toBeUndefined();
  });

  it('stripVariableFields_PreservesNonVariableFields', () => {
    // Arrange: a step whose non-variable fields (step_no, action, expectation,
    // plus passthrough fields like screenshotUrl and record_intenthint) must
    // survive the strip operation unchanged.
    const step = {
      step_no: 5,
      action: 'Fill the Username input',
      expectation: 'Username is filled',
      parameter: 'admin',
      contractType: 2,
      originalValue: 'default-user',
      screenshotUrl: '/uploads/recording/run-1/step_5.png',
      record_intenthint: '{"action":"fill"}',
    };

    const result = stripVariableFields(step);

    // Non-variable fields preserved verbatim.
    expect(result.step_no).toBe(5);
    expect(result.action).toBe('Fill the Username input');
    expect(result.expectation).toBe('Username is filled');
    expect(result.screenshotUrl).toBe('/uploads/recording/run-1/step_5.png');
    expect(result.record_intenthint).toBe('{"action":"fill"}');
  });

  it('stripVariableFields_DoesNotMutateInput', () => {
    // Defense-in-depth: the caller's step object must remain untouched so
    // StepEditor's in-memory state is not corrupted by the strip operation.
    const step: TestStepItem = {
      step_no: 1,
      action: 'A',
      expectation: '',
      parameter: 'var1',
      contractType: 1,
      originalValue: 'orig',
    };
    const snapshot = JSON.parse(JSON.stringify(step));

    stripVariableFields(step);

    expect(step).toEqual(snapshot);
  });
});

// ─── buildSaveStepWithoutVariables ──────────────────────────────────────

describe('buildSaveStepWithoutVariables (Phase B — TSC save payload)', () => {
  it('buildSaveStepWithoutVariables_OutputHasNoVariableFields', () => {
    // Arrange: a step that still carries variable fields from the editor's
    // in-memory state. buildSaveStepWithoutVariables must produce a save
    // payload that contains step_no / action / expectation but excludes
    // parameter / contractType / ContractType / originalValue entirely.
    const step = {
      step_no: 3,
      action: "Click 'Submit' button",
      expectation: 'Form is submitted',
      parameter: 'form_id',
      contractType: 2,
      ContractType: 2,
      originalValue: 'default-form',
      screenshotUrl: '/uploads/recording/run-2/step_3.png',
      record_intenthint: '{"action":"click"}',
    } as TestStepItem;

    const result = buildSaveStepWithoutVariables(step);

    // Required non-variable fields are present.
    expect(result.step_no).toBe(3);
    expect(result.action).toBe("Click 'Submit' button");
    expect(result.expectation).toBe('Form is submitted');
    // Passthrough fields retained (Phase B only strips variable fields).
    expect(result.screenshotUrl).toBe('/uploads/recording/run-2/step_3.png');
    expect(result.record_intenthint).toBe('{"action":"click"}');
    // All variable fields are absent from the save payload.
    expect((result as any).parameter).toBeUndefined();
    expect((result as any).contractType).toBeUndefined();
    expect((result as any).ContractType).toBeUndefined();
    expect((result as any).originalValue).toBeUndefined();
  });

  it('buildSaveStepWithoutVariables_DoesNotMutateInput', () => {
    const step: TestStepItem = {
      step_no: 1,
      action: 'A',
      expectation: 'E',
      parameter: 'p',
      contractType: 1,
      originalValue: 'o',
    };
    const snapshot = JSON.parse(JSON.stringify(step));

    buildSaveStepWithoutVariables(step);

    expect(step).toEqual(snapshot);
  });
});
