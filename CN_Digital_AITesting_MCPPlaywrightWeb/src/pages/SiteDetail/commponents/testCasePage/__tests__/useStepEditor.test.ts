/**
 * Wave 4 Task 15 — Unit tests for useStepEditor pure helpers.
 *
 * The recording-related pure functions (insertRecordedStepsIntoCases,
 * computeInsertGlobalIndex) are covered by useStepEditor.recording.test.ts.
 * This file covers the contract-type helpers used by useRunMonitor and
 * StepEditor to compute variable contract types and labels:
 *   - normalizeContractType: coerce any value to 0/1/2
 *   - getStepContractType: read contractType || ContractType from a step
 *   - getStepVariableContractType: infer In (1) when a parameter is present
 *     but contractType is 0 (none)
 *   - contractTypeToLabel: 2 -> "Out", everything else -> "In"
 *
 * Why pure-function tests (not renderHook):
 *   - vitest config uses `environment: 'node'` (no jsdom).
 *   - These helpers are exported as pure functions with no React deps,
 *     so they can be imported and called directly.
 */
import { describe, it, expect } from 'vitest';
import {
  normalizeContractType,
  getStepContractType,
  getStepVariableContractType,
  contractTypeToLabel,
} from '../useStepEditor';

// --- normalizeContractType ------------------------------------------------

describe('normalizeContractType', () => {
  it('returns 1 for numeric 1', () => {
    expect(normalizeContractType(1)).toBe(1);
  });

  it('returns 1 for string "1"', () => {
    expect(normalizeContractType('1')).toBe(1);
  });

  it('returns 1 for the label "In"', () => {
    expect(normalizeContractType('In')).toBe(1);
  });

  it('returns 2 for numeric 2', () => {
    expect(normalizeContractType(2)).toBe(2);
  });

  it('returns 2 for string "2"', () => {
    expect(normalizeContractType('2')).toBe(2);
  });

  it('returns 2 for the label "Out"', () => {
    expect(normalizeContractType('Out')).toBe(2);
  });

  it('returns 0 for numeric 0 (none)', () => {
    expect(normalizeContractType(0)).toBe(0);
  });

  it('returns 0 for null / undefined / empty string', () => {
    expect(normalizeContractType(null as any)).toBe(0);
    expect(normalizeContractType(undefined as any)).toBe(0);
    expect(normalizeContractType('')).toBe(0);
  });

  it('returns 0 for unrecognized strings (Number fallback)', () => {
    expect(normalizeContractType('unknown')).toBe(0);
    expect(normalizeContractType('In/Out')).toBe(0);
  });

  it('returns 0 for objects / multi-element arrays (Number coercion yields NaN)', () => {
    // Number({}) === NaN -> 0; Number([1,2]) === NaN -> 0.
    // Note: Number([1]) === 1 (JS coerces single-element arrays), so we use
    // a multi-element array to get NaN.
    expect(normalizeContractType({} as any)).toBe(0);
    expect(normalizeContractType([1, 2] as any)).toBe(0);
  });

  it('returns 0 for false / NaN', () => {
    expect(normalizeContractType(false as any)).toBe(0);
    expect(normalizeContractType(NaN)).toBe(0);
  });

  it('is case-sensitive — only the exact "In" / "Out" labels map', () => {
    expect(normalizeContractType('in')).toBe(0);
    expect(normalizeContractType('out')).toBe(0);
    expect(normalizeContractType('IN')).toBe(0);
    expect(normalizeContractType('OUT')).toBe(0);
  });
});

// --- getStepContractType --------------------------------------------------

describe('getStepContractType', () => {
  it('reads the lowercase contractType field', () => {
    expect(getStepContractType({ contractType: 1 })).toBe(1);
    expect(getStepContractType({ contractType: 2 })).toBe(2);
    expect(getStepContractType({ contractType: 'In' })).toBe(1);
    expect(getStepContractType({ contractType: 'Out' })).toBe(2);
  });

  it('reads the PascalCase ContractType field', () => {
    expect(getStepContractType({ ContractType: 1 })).toBe(1);
    expect(getStepContractType({ ContractType: 2 })).toBe(2);
    expect(getStepContractType({ ContractType: 'In' })).toBe(1);
    expect(getStepContractType({ ContractType: 'Out' })).toBe(2);
  });

  it('prefers lowercase contractType over PascalCase ContractType', () => {
    expect(getStepContractType({ contractType: 1, ContractType: 2 })).toBe(1);
    expect(getStepContractType({ contractType: 2, ContractType: 1 })).toBe(2);
  });

  it('falls back to ContractType when contractType is 0', () => {
    expect(getStepContractType({ contractType: 0, ContractType: 2 })).toBe(2);
    expect(getStepContractType({ contractType: 0, ContractType: 1 })).toBe(1);
  });

  it('returns 0 when neither field is present', () => {
    expect(getStepContractType({})).toBe(0);
    expect(getStepContractType(null as any)).toBe(0);
    expect(getStepContractType(undefined as any)).toBe(0);
  });

  it('returns 0 when both fields are 0 / empty', () => {
    expect(getStepContractType({ contractType: 0, ContractType: 0 })).toBe(0);
    expect(getStepContractType({ contractType: '', ContractType: '' })).toBe(0);
  });

  it('normalizes both fields through normalizeContractType', () => {
    expect(getStepContractType({ contractType: 'In', ContractType: 'Out' })).toBe(1);
    expect(getStepContractType({ contractType: 0, ContractType: 'Out' })).toBe(2);
  });
});

// --- getStepVariableContractType ------------------------------------------

describe('getStepVariableContractType', () => {
  it('returns the explicit contractType when set (1)', () => {
    expect(getStepVariableContractType({ contractType: 1, parameter: 'var1' })).toBe(1);
  });

  it('returns the explicit contractType when set (2)', () => {
    expect(getStepVariableContractType({ contractType: 2, parameter: 'var1' })).toBe(2);
  });

  it('infers 1 (In) when parameter is present but contractType is 0', () => {
    // The key behavior: a step with a parameter but no explicit contractType
    // is treated as an In variable. Without this, saveTestCaseSteps would
    // skip the step when filtering for variables (ct === 1 || ct === 2).
    expect(getStepVariableContractType({ contractType: 0, parameter: 'var1' })).toBe(1);
    expect(getStepVariableContractType({ parameter: 'var1' })).toBe(1);
  });

  it('returns 0 when parameter is empty and contractType is 0', () => {
    expect(getStepVariableContractType({ contractType: 0, parameter: '' })).toBe(0);
    expect(getStepVariableContractType({ parameter: '' })).toBe(0);
    expect(getStepVariableContractType({})).toBe(0);
  });

  it('returns 0 when parameter is whitespace-only and contractType is 0', () => {
    expect(getStepVariableContractType({ contractType: 0, parameter: '   ' })).toBe(0);
    expect(getStepVariableContractType({ parameter: '   ' })).toBe(0);
  });

  it('does NOT infer 1 when parameter is present but contractType is 2 (Out)', () => {
    expect(getStepVariableContractType({ contractType: 2, parameter: 'var1' })).toBe(2);
  });

  it('treats null/undefined parameter as no parameter', () => {
    expect(getStepVariableContractType({ contractType: 0, parameter: null as any })).toBe(0);
    expect(getStepVariableContractType({ contractType: 0, parameter: undefined as any })).toBe(0);
  });

  it('reads contractType via getStepContractType (PascalCase fallback)', () => {
    expect(getStepVariableContractType({ ContractType: 2, parameter: 'var1' })).toBe(2);
    expect(getStepVariableContractType({ ContractType: 1, parameter: 'var1' })).toBe(1);
    expect(getStepVariableContractType({ ContractType: 0, parameter: 'var1' })).toBe(1);
  });

  it('handles step being null/undefined without throwing', () => {
    expect(getStepVariableContractType(null as any)).toBe(0);
    expect(getStepVariableContractType(undefined as any)).toBe(0);
  });
});

// --- contractTypeToLabel --------------------------------------------------

describe('contractTypeToLabel', () => {
  it('returns "Out" for numeric 2', () => {
    expect(contractTypeToLabel(2)).toBe('Out');
  });

  it('returns "Out" for string "2"', () => {
    expect(contractTypeToLabel('2')).toBe('Out');
  });

  it('returns "Out" for the label "Out"', () => {
    expect(contractTypeToLabel('Out')).toBe('Out');
  });

  it('returns "In" for numeric 1', () => {
    expect(contractTypeToLabel(1)).toBe('In');
  });

  it('returns "In" for string "1"', () => {
    expect(contractTypeToLabel('1')).toBe('In');
  });

  it('returns "In" for the label "In"', () => {
    expect(contractTypeToLabel('In')).toBe('In');
  });

  it('returns "In" for numeric 0 (none defaults to In label)', () => {
    expect(contractTypeToLabel(0)).toBe('In');
  });

  it('returns "In" for null / undefined / unrecognized values', () => {
    expect(contractTypeToLabel(null as any)).toBe('In');
    expect(contractTypeToLabel(undefined as any)).toBe('In');
    expect(contractTypeToLabel('')).toBe('In');
    expect(contractTypeToLabel('unknown')).toBe('In');
  });
});
