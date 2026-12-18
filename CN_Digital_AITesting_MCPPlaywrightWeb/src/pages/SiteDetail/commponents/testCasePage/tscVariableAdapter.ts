/**
 * TSC Variable Adapter
 *
 * Phase B migration: variable contracts (parameter, contractType, originalValue)
 * are stripped from TSC JSON and moved to TestCaseVariable table (suite-specific).
 *
 * These adapters ensure frontend save payloads do not include variable fields.
 */

import type { TestStepItem } from './useStepEditor';

/**
 * Strip variable fields from a step object.
 * Used when displaying steps from TSC — variable fields are now in TestCaseVariable table.
 */
export function stripVariableFields<T extends TestStepItem>(
  step: T,
): Omit<T, 'parameter' | 'contractType' | 'ContractType' | 'originalValue'> {
  const { parameter, contractType, ContractType, originalValue, ...rest } = step;
  return rest;
}

/**
 * Build a save step payload WITHOUT variable fields.
 * Used when saving TSC to TestCase — variable contracts are saved separately via TestCaseVariable API.
 */
export function buildSaveStepWithoutVariables(
  step: TestStepItem,
): Partial<TestStepItem> {
  return {
    step_no: step.step_no,
    action: step.action,
    expectation: step.expectation,
    screenshotUrl: step.screenshotUrl,
    record_intenthint: step.record_intenthint,
    // NO parameter, contractType, ContractType, originalValue
  };
}
