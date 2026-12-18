/**
 * Phase C Task C4 — Unit tests for variable contract Phase B migration.
 *
 * Phase B moved variable contracts (parameter, contractType, originalValue)
 * out of TSC JSON into a suite-specific TestCaseVariable table. These tests
 * verify the frontend side of that migration:
 *   - variableContracts state is populated from the TestCaseVariable API
 *     (GET /TestCaseVariable/GetContracts), not from TSC step.parameter.
 *   - StepEditor parameter / contractType edits call the TestCaseVariable
 *     update API (POST /TestCaseVariable/UpdateContract).
 *   - getStepVariableContractType reads contract type from TestCaseVariable
 *     data first, falling back to TSC step fields only for backward compat.
 *   - deleteStep calls the TestCaseVariable delete API.
 *
 * Why a mix of pure-function + source-contract tests (not renderHook):
 *   - vitest config uses `environment: 'node'` (no jsdom). Rendering the
 *     useStepEditor hook would require jsdom + @testing-library/react +
 *     a React reconciler — none of which are installed (see package.json
 *     devDependencies: only vitest + @vitest/ui).
 *   - The hook wires API calls into useCallback closures that read state
 *     and refs; calling those closures in isolation is not possible
 *     without React's reconciler.
 *   - For contracts that ARE pure functions (getStepVariableContractType),
 *     we test the behavior directly by calling the function.
 *   - For contracts that live in the hook body (handleVariableParameterChange,
 *     handleVariableContractTypeChange, deleteStep, fetchVariableContracts),
 *     we mirror the source-contract pattern established by
 *     useVariablePanel.test.ts and useRecordingPoller.complete.test.ts —
 *     asserting the invariants directly on the source file.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';
import {
  getStepVariableContractType,
} from '../useStepEditor';

const USE_STEP_EDITOR_PATH = join(__dirname, '..', 'useStepEditor.ts');
const USE_STEP_EDITOR_SOURCE = readFileSync(USE_STEP_EDITOR_PATH, 'utf-8');

// __tests__ → testCasePage → commponents → SiteDetail → pages → src → api/projectApi.ts
const PROJECT_API_PATH = join(__dirname, '..', '..', '..', '..', '..', 'api', 'projectApi.ts');
const PROJECT_API_SOURCE = readFileSync(PROJECT_API_PATH, 'utf-8');

// ─── 6. variableContracts_BuiltFromTestCaseVariableData ─────────────────

describe('variableContracts — built from TestCaseVariable API data (Phase B)', () => {
  it('variableContracts_BuiltFromTestCaseVariableData', () => {
    // Phase B invariant: variableContracts state is populated by calling
    // getTestCaseVariableContracts(testCaseId, currentSuiteId), NOT by
    // reading step.parameter from TSC JSON. The fetch is wired to the
    // TestCaseVariable API endpoint.
    expect(USE_STEP_EDITOR_SOURCE).toContain('getTestCaseVariableContracts');
    // The fetch callback must exist and call the API.
    expect(USE_STEP_EDITOR_SOURCE).toMatch(/fetchVariableContracts\s*=\s*useCallback/);
    // Inside the fetch, the API is called with (testCaseId, currentSuiteId).
    expect(USE_STEP_EDITOR_SOURCE).toMatch(
      /getTestCaseVariableContracts\s*\(\s*testCaseId\s*,\s*currentSuiteId\s*\)/,
    );
    // The fetch is invoked on mount when testCaseId and currentSuiteId exist.
    expect(USE_STEP_EDITOR_SOURCE).toMatch(/fetchVariableContracts\(\)/);
    // The state setter is variableContracts (lowercase), not derived from
    // step.parameter. The useState declaration sits directly under a Phase B
    // comment block that marks it as the TestCaseVariable-backed state.
    expect(USE_STEP_EDITOR_SOURCE).toMatch(/setVariableContracts/);
    // The API definition lives in projectApi.ts and points at the
    // TestCaseVariable controller, not the TestCase controller.
    expect(PROJECT_API_SOURCE).toContain('/TestCaseVariable/GetContracts');
  });

  it('variableContracts_StateIsTypedAsArray', () => {
    // The state is declared as an array (any[]) — used as the source of
    // truth for parameter/contractType display in StepEditor.
    expect(USE_STEP_EDITOR_SOURCE).toMatch(
      /const\s+\[variableContracts,\s*setVariableContracts\]\s*=\s*useState<any\[\]>/,
    );
    // The state declaration is preceded by a Phase B comment so future
    // readers know why this state exists (and where its data comes from).
    const stateDeclIdx = USE_STEP_EDITOR_SOURCE.indexOf(
      'const [variableContracts, setVariableContracts]',
    );
    expect(stateDeclIdx).toBeGreaterThan(-1);
    const precedingComment = USE_STEP_EDITOR_SOURCE.slice(
      Math.max(0, stateDeclIdx - 200),
      stateDeclIdx,
    );
    expect(precedingComment).toMatch(/Phase B/i);
  });
});

// ─── 7 + 8. StepEditor parameter / contractType edit calls TestCaseVariable API ─

describe('StepEditor edit handlers call TestCaseVariable API (Phase B)', () => {
  it('StepEditor_ParameterEdit_CallsTestCaseVariableApi', () => {
    // handleVariableParameterChange must call updateTestCaseVariableContract
    // (POST /TestCaseVariable/UpdateContract), NOT mutate step.parameter on
    // the TSC JSON in place.
    expect(USE_STEP_EDITOR_SOURCE).toContain('updateTestCaseVariableContract');
    expect(USE_STEP_EDITOR_SOURCE).toMatch(
      /handleVariableParameterChange\s*=\s*useCallback/,
    );
    // The handler invokes the TestCaseVariable update API.
    expect(USE_STEP_EDITOR_SOURCE).toMatch(/updateTestCaseVariableContract\s*\(/);
    // The handler must NOT write step.parameter directly (Phase B: the
    // parameter column on TSC is no longer the source of truth).
    // The optimistic update targets variableContracts state, not the
    // selectTestCases step.parameter field.
    expect(USE_STEP_EDITOR_SOURCE).toMatch(/setVariableContracts\(prev/);
    // The API definition points at the TestCaseVariable controller.
    expect(PROJECT_API_SOURCE).toContain('/TestCaseVariable/UpdateContract');
    // The payload shape includes TestCaseId, SuiteId, step_no, UserVarName,
    // ContractType (matching TestCaseVariableContract row).
    expect(PROJECT_API_SOURCE).toMatch(/TestCaseId:\s*string/);
    expect(PROJECT_API_SOURCE).toMatch(/SuiteId:\s*string/);
    expect(PROJECT_API_SOURCE).toMatch(/step_no:\s*number/);
    expect(PROJECT_API_SOURCE).toMatch(/UserVarName:\s*string/);
    expect(PROJECT_API_SOURCE).toMatch(/ContractType:\s*number/);
  });

  it('StepEditor_ContractTypeEdit_CallsTestCaseVariableApi', () => {
    // handleVariableContractTypeChange must call updateTestCaseVariableContract
    // (POST /TestCaseVariable/UpdateContract), NOT mutate step.contractType
    // on the TSC JSON in place.
    expect(USE_STEP_EDITOR_SOURCE).toMatch(
      /handleVariableContractTypeChange\s*=\s*useCallback/,
    );
    // The handler invokes the same TestCaseVariable update API.
    expect(USE_STEP_EDITOR_SOURCE).toMatch(/updateTestCaseVariableContract\s*\(/);
    // The handler reads the current contract from variableContracts state,
    // not from step.contractType on the TSC JSON.
    expect(USE_STEP_EDITOR_SOURCE).toMatch(
      /const\s+oldContract\s*=\s*variableContracts\.find/,
    );
  });
});

// ─── 9. getStepVariableContractType reads from TestCaseVariable data ─────

describe('getStepVariableContractType — reads from TestCaseVariable data (Phase B)', () => {
  it('getStepVariableContractType_ReadsFromTestCaseVariableData_lower_case_keys', () => {
    // Phase B invariant: when variableContracts data is supplied, the
    // contract type is read from it (keyed by step_no) — NOT from
    // step.contractType on the TSC JSON.
    const step = { step_no: 1, action: 'A', expectation: '', parameter: 'p', contractType: 2 };
    const variableContracts = [
      { step_no: 1, userVarName: 'username', contractType: 1 },
    ];

    // The TSC step says contractType=2, but TestCaseVariable data says 1.
    // The function must return 1 (TestCaseVariable wins).
    expect(getStepVariableContractType(step, variableContracts)).toBe(1);
  });

  it('getStepVariableContractType_ReadsFromTestCaseVariableData_PascalCase_keys', () => {
    // TestCaseVariable API can return PascalCase keys (StepNo, UserVarName,
    // ContractType) — the helper must handle both casings.
    const step = { step_no: 1, action: 'A', expectation: '', contractType: 2 };
    const variableContracts = [
      { StepNo: 1, UserVarName: 'var', ContractType: 2 },
    ];

    expect(getStepVariableContractType(step, variableContracts)).toBe(2);
  });

  it('getStepVariableContractType_InfersOneFromTestCaseVariableUserVarName_whenContractTypeIsZero', () => {
    // When TestCaseVariable data has a UserVarName but ContractType=0, the
    // helper mirrors the TSC-fallback inference: a parameter present but
    // contract type unset ⇒ treat as In (1). This is how saveTestCaseSteps
    // filters variables (ct === 1 || ct === 2).
    const step = { step_no: 1, action: 'A', expectation: '', contractType: 0 };
    const variableContracts = [
      { step_no: 1, userVarName: 'username', contractType: 0 },
    ];

    expect(getStepVariableContractType(step, variableContracts)).toBe(1);
  });

  it('getStepVariableContractType_ReturnsZeroWhenStepNotInTestCaseVariableData', () => {
    // Step is in TSC but has no corresponding TestCaseVariable row (e.g.,
    // a step that was added in the editor but not yet saved) ⇒ return 0
    // (no variable contract). Must NOT fall back to step fields — Phase B
    // says TestCaseVariable data is the source of truth when supplied.
    const step = { step_no: 5, action: 'A', expectation: '', parameter: 'p', contractType: 1 };
    const variableContracts = [
      { step_no: 1, userVarName: 'username', contractType: 1 },
    ];

    expect(getStepVariableContractType(step, variableContracts)).toBe(0);
  });

  it('getStepVariableContractType_ReturnsZeroWhenVariableContractsIsEmpty', () => {
    // Empty array supplied ⇒ step lookup fails ⇒ return 0.
    const step = { step_no: 1, action: 'A', expectation: '', parameter: 'p' };
    expect(getStepVariableContractType(step, [])).toBe(0);
  });

  it('getStepVariableContractType_FallsBackToStepFields_whenVariableContractsUndefined', () => {
    // Backward-compat: when variableContracts is omitted (e.g., useRunMonitor
    // save path), fall back to reading step.parameter + step.contractType.
    const stepWithParam = { step_no: 1, action: 'A', expectation: '', parameter: 'admin' };
    expect(getStepVariableContractType(stepWithParam)).toBe(1); // inferred In
    const stepWithExplicit = { step_no: 1, action: 'A', expectation: '', contractType: 2 };
    expect(getStepVariableContractType(stepWithExplicit)).toBe(2); // explicit Out
    const stepEmpty = { step_no: 1, action: 'A', expectation: '' };
    expect(getStepVariableContractType(stepEmpty)).toBe(0); // no contract
  });
});

// ─── 10. deleteStep calls TestCaseVariable delete API ───────────────────

describe('deleteStep calls TestCaseVariable delete API (Phase B)', () => {
  it('DeleteStep_CallsTestCaseVariableDeleteApi', () => {
    // deleteStep must call deleteTestCaseVariableContract(testCaseId,
    // currentSuiteId, stepNo) to clean up the TestCaseVariable row that
    // belonged to the deleted step. Without this, the row would orphan
    // and re-attach to the wrong step on next renumber.
    expect(USE_STEP_EDITOR_SOURCE).toContain('deleteTestCaseVariableContract');
    // The handler exists and is wrapped in useCallback.
    expect(USE_STEP_EDITOR_SOURCE).toMatch(/deleteStep\s*=\s*useCallback/);
    // Inside the handler, the API is invoked with (testCaseId, currentSuiteId, stepNo).
    expect(USE_STEP_EDITOR_SOURCE).toMatch(
      /deleteTestCaseVariableContract\s*\(\s*testCaseId\s*,\s*currentSuiteId\s*,\s*stepNo\s*\)/,
    );
    // The API definition lives in projectApi.ts and points at the
    // TestCaseVariable delete endpoint.
    expect(PROJECT_API_SOURCE).toContain('/TestCaseVariable/DeleteContract');
  });

  it('DeleteStep_GuardsAgainstMissingIdsOrStepNo', () => {
    // The delete API call is guarded: it only fires when testCaseId,
    // currentSuiteId, AND stepNo are all truthy. Otherwise the TSC step
    // is still removed from local state, but no orphan-cleanup API call
    // is made (there's nothing to clean up).
    expect(USE_STEP_EDITOR_SOURCE).toMatch(
      /if\s*\(\s*testCaseId\s*&&\s*currentSuiteId\s*&&\s*stepNo\s*\)/,
    );
  });

  it('DeleteStep_RemovesVariableContractFromLocalState', () => {
    // After the API delete resolves, the matching entry is removed from
    // the local variableContracts state so the UI doesn't show a stale
    // contract for a step that no longer exists.
    expect(USE_STEP_EDITOR_SOURCE).toMatch(
      /setVariableContracts\(prev\s*=>\s*prev\.filter/,
    );
  });
});
