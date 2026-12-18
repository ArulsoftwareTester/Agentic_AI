/**
 * Task 10 — Scenario 8: handleAddRecordedSteps batch insert logic tests.
 *
 * Tests the pure functions extracted from useStepEditor.ts:
 *   - insertRecordedStepsIntoCases: splice + renumber logic
 *   - computeInsertGlobalIndex: 0-based global insert index
 *
 * These tests verify the spec §4 "Frontend Polling + Batch Insert" requirements:
 *   - Recorded steps are spliced into TestStepComplete after the failed/paused step
 *   - step_no is renumbered sequentially (1-based, per-case)
 *   - Recorded steps have NO source field (v3.0: mixed with hand-written steps)
 *   - When failedStepNo is omitted/0, steps append to the last case
 *
 * No React rendering needed — pure functions are exported from useStepEditor.ts.
 */
import { describe, it, expect } from 'vitest';
import {
  insertRecordedStepsIntoCases,
  computeInsertGlobalIndex,
  type SelectedTestCase,
  type TestStepItem,
} from '../useStepEditor';

// ─── Helpers ────────────────────────────────────────────────────────────

function makeCase(id: string, steps: TestStepItem[]): SelectedTestCase {
  return { Id: id, Tag: '', TestStepComplete: steps };
}

function makeStep(action: string, stepNo: number, parameter = ''): TestStepItem {
  return { step_no: stepNo, action, expectation: '', parameter };
}

function makeRecordedSteps(): TestStepItem[] {
  return [
    { step_no: 1, action: "Click 'Retry' button", expectation: '', parameter: '' },
    { step_no: 2, action: "Fill 'Username' input with 'admin'", expectation: '', parameter: 'admin' },
    { step_no: 3, action: "Select 'US' from 'Country' dropdown", expectation: '', parameter: 'US' },
  ];
}

// ─── Tests ──────────────────────────────────────────────────────────────

describe('insertRecordedStepsIntoCases', () => {
  describe('single-case scenarios', () => {
    it('inserts recorded steps after the failed step in a single case', () => {
      const cases: SelectedTestCase[] = [
        makeCase('case-1', [
          makeStep('Login', 1),
          makeStep('Navigate to jobs', 2),
          makeStep('Click filter', 3), // ← fails here (failedStepNo=3)
          makeStep('Verify results', 4),
        ]),
      ];
      const recorded = makeRecordedSteps();

      const result = insertRecordedStepsIntoCases(cases, recorded, 3);

      // 4 original + 3 recorded = 7 total
      expect(result[0].TestStepComplete).toHaveLength(7);
      // Recorded steps inserted after step 3 (index 3, 4, 5)
      expect(result[0].TestStepComplete![0].action).toBe('Login');
      expect(result[0].TestStepComplete![1].action).toBe('Navigate to jobs');
      expect(result[0].TestStepComplete![2].action).toBe('Click filter');
      expect(result[0].TestStepComplete![3].action).toBe("Click 'Retry' button");
      expect(result[0].TestStepComplete![4].action).toBe("Fill 'Username' input with 'admin'");
      expect(result[0].TestStepComplete![5].action).toBe("Select 'US' from 'Country' dropdown");
      expect(result[0].TestStepComplete![6].action).toBe('Verify results');
    });

    it('renumbers step_no sequentially (1-based) after insert', () => {
      const cases: SelectedTestCase[] = [
        makeCase('case-1', [
          makeStep('A', 1),
          makeStep('B', 2),
          makeStep('C', 3), // ← fails here
        ]),
      ];
      const recorded: TestStepItem[] = [
        { step_no: 99, action: 'X', expectation: '', parameter: '' },
        { step_no: 5, action: 'Y', expectation: '', parameter: '' },
      ];

      const result = insertRecordedStepsIntoCases(cases, recorded, 3);

      // After insert: A(1), B(2), C(3), X(4), Y(5)
      const stepNos = result[0].TestStepComplete!.map(s => s.step_no);
      expect(stepNos).toEqual([1, 2, 3, 4, 5]);
    });

    it('inserts at position 1 when failedStepNo=1 (first step fails)', () => {
      const cases: SelectedTestCase[] = [
        makeCase('case-1', [
          makeStep('First', 1), // ← fails immediately
          makeStep('Second', 2),
        ]),
      ];
      const recorded: TestStepItem[] = [{ step_no: 1, action: 'Recovery', expectation: '', parameter: '' }];

      const result = insertRecordedStepsIntoCases(cases, recorded, 1);

      expect(result[0].TestStepComplete).toHaveLength(3);
      expect(result[0].TestStepComplete![0].action).toBe('First');
      expect(result[0].TestStepComplete![1].action).toBe('Recovery');
      expect(result[0].TestStepComplete![2].action).toBe('Second');
    });

    it('inserts at end when failedStepNo equals last step', () => {
      const cases: SelectedTestCase[] = [
        makeCase('case-1', [
          makeStep('A', 1),
          makeStep('B', 2),
          makeStep('C', 3), // ← last step fails
        ]),
      ];
      const recorded: TestStepItem[] = [
        { step_no: 1, action: 'After C', expectation: '', parameter: '' },
      ];

      const result = insertRecordedStepsIntoCases(cases, recorded, 3);

      expect(result[0].TestStepComplete).toHaveLength(4);
      expect(result[0].TestStepComplete![3].action).toBe('After C');
    });
  });

  describe('multi-case scenarios', () => {
    it('inserts into the correct case when failed step is in case-2', () => {
      const cases: SelectedTestCase[] = [
        makeCase('case-1', [makeStep('A1', 1), makeStep('A2', 2)]), // 2 steps (global 1-2)
        makeCase('case-2', [
          makeStep('B1', 1), // global step 3
          makeStep('B2', 2), // global step 4 ← fails here
          makeStep('B3', 3), // global step 5
        ]),
      ];
      const recorded: TestStepItem[] = [
        { step_no: 1, action: 'Recovery B2', expectation: '', parameter: '' },
      ];

      const result = insertRecordedStepsIntoCases(cases, recorded, 4);

      // case-1 unchanged
      expect(result[0].TestStepComplete).toHaveLength(2);
      expect(result[0].TestStepComplete![0].action).toBe('A1');

      // case-2 has 4 steps (3 original + 1 recorded)
      expect(result[1].TestStepComplete).toHaveLength(4);
      expect(result[1].TestStepComplete![0].action).toBe('B1');
      expect(result[1].TestStepComplete![1].action).toBe('B2');
      expect(result[1].TestStepComplete![2].action).toBe('Recovery B2');
      expect(result[1].TestStepComplete![3].action).toBe('B3');

      // case-2 step_no renumbered 1..4 (per-case, 1-based)
      const case2StepNos = result[1].TestStepComplete!.map(s => s.step_no);
      expect(case2StepNos).toEqual([1, 2, 3, 4]);

      // case-1 step_no unchanged
      const case1StepNos = result[0].TestStepComplete!.map(s => s.step_no);
      expect(case1StepNos).toEqual([1, 2]);
    });

    it('inserts into case-3 when failed step is global step 7', () => {
      const cases: SelectedTestCase[] = [
        makeCase('case-1', [makeStep('A', 1), makeStep('B', 2)]), // global 1-2
        makeCase('case-2', [makeStep('C', 1), makeStep('D', 2)]), // global 3-4
        makeCase('case-3', [
          makeStep('E', 1), // global 5
          makeStep('F', 2), // global 6
          makeStep('G', 3), // global 7 ← fails
        ]),
      ];
      const recorded: TestStepItem[] = [{ step_no: 1, action: 'Recovery G', expectation: '', parameter: '' }];

      const result = insertRecordedStepsIntoCases(cases, recorded, 7);

      expect(result[0].TestStepComplete).toHaveLength(2); // case-1 unchanged
      expect(result[1].TestStepComplete).toHaveLength(2); // case-2 unchanged
      expect(result[2].TestStepComplete).toHaveLength(4); // case-3 +1
      // failed step G is at local index 2 (last step); recovery is inserted AFTER it
      // (splice at insertIdx=3 appends Recovery G at the end)
      expect(result[2].TestStepComplete![2].action).toBe('G');
      expect(result[2].TestStepComplete![3].action).toBe('Recovery G');
    });
  });

  describe('fallback: failedStepNo omitted or not found', () => {
    it('appends to last case when failedStepNo is undefined', () => {
      const cases: SelectedTestCase[] = [
        makeCase('case-1', [makeStep('A', 1)]),
        makeCase('case-2', [makeStep('B', 1), makeStep('C', 2)]),
      ];
      const recorded: TestStepItem[] = [
        { step_no: 1, action: 'Appended', expectation: '', parameter: '' },
      ];

      const result = insertRecordedStepsIntoCases(cases, recorded, undefined);

      // case-1 unchanged
      expect(result[0].TestStepComplete).toHaveLength(1);
      // case-2 gets the recorded steps appended
      expect(result[1].TestStepComplete).toHaveLength(3);
      expect(result[1].TestStepComplete![2].action).toBe('Appended');
      // step_no renumbered 1..3
      expect(result[1].TestStepComplete!.map(s => s.step_no)).toEqual([1, 2, 3]);
    });

    it('appends to last case when failedStepNo is 0', () => {
      const cases: SelectedTestCase[] = [
        makeCase('case-1', [makeStep('A', 1)]),
      ];
      const recorded: TestStepItem[] = [
        { step_no: 1, action: 'X', expectation: '', parameter: '' },
      ];

      const result = insertRecordedStepsIntoCases(cases, recorded, 0);

      expect(result[0].TestStepComplete).toHaveLength(2);
      expect(result[0].TestStepComplete![1].action).toBe('X');
    });

    it('appends to last case when failedStepNo exceeds total step count', () => {
      const cases: SelectedTestCase[] = [
        makeCase('case-1', [makeStep('A', 1), makeStep('B', 2)]), // total 2
      ];
      const recorded: TestStepItem[] = [{ step_no: 1, action: 'X', expectation: '', parameter: '' }];

      // failedStepNo=99 exceeds total (2) → fallback to append
      const result = insertRecordedStepsIntoCases(cases, recorded, 99);

      expect(result[0].TestStepComplete).toHaveLength(3);
      expect(result[0].TestStepComplete![2].action).toBe('X');
    });

    it('creates a new case when prev is empty', () => {
      const cases: SelectedTestCase[] = [];
      const recorded: TestStepItem[] = [
        { step_no: 1, action: 'First', expectation: '', parameter: '' },
        { step_no: 2, action: 'Second', expectation: '', parameter: '' },
      ];

      const result = insertRecordedStepsIntoCases(cases, recorded, undefined);

      expect(result).toHaveLength(1);
      expect(result[0].TestStepComplete).toHaveLength(2);
      expect(result[0].TestStepComplete![0].action).toBe('First');
      expect(result[0].TestStepComplete![1].action).toBe('Second');
      expect(result[0].TestStepComplete!.map(s => s.step_no)).toEqual([1, 2]);
    });
  });

  describe('no source field (v3.0) + isRecorded temporary marker', () => {
    it('recorded steps never carry a source field', () => {
      const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1)])];
      // Even if recorded steps had a source field, it should be stripped
      const recorded = [
        { step_no: 1, action: 'X', expectation: '', parameter: '', source: 'recorder' } as any,
      ];

      const result = insertRecordedStepsIntoCases(cases, recorded, 1);

      const insertedStep = result[0].TestStepComplete![1];
      expect((insertedStep as any).source).toBeUndefined();
      // step_no, action, expectation, parameter + isRecorded (temporary marker)
      // + screenshotUrl + isEdited (spec §2.1 改动 3 / §11.7)
      // + record_intenthint (recorded_locator + container_anchor bridge)
      expect(Object.keys(insertedStep).sort()).toEqual(
        ['action', 'expectation', 'isEdited', 'isRecorded', 'parameter', 'record_intenthint', 'screenshotUrl', 'step_no'],
      );
    });

    it('recorded steps carry isRecorded=true temporary marker', () => {
      const cases: SelectedTestCase[] = [
        makeCase('case-1', [makeStep('Hand-written', 1)]),
      ];
      const recorded: TestStepItem[] = [
        { step_no: 1, action: 'Recorded', expectation: '', parameter: '' },
      ];

      const result = insertRecordedStepsIntoCases(cases, recorded, 1);

      const allSteps = result[0].TestStepComplete!;
      // Hand-written step has no isRecorded; recorded step has isRecorded=true
      expect(allSteps[0].isRecorded).toBeUndefined();
      expect(allSteps[1].isRecorded).toBe(true);
    });
  });

  describe('screenshotUrl passthrough (spec §2.1 改动 3 / §4 SubTask 4.2)', () => {
    it('insertRecordedStepsIntoCases_preserves_screenshotUrl after splice + renumber', () => {
      const cases: SelectedTestCase[] = [
        makeCase('case-1', [
          makeStep('Login', 1),
          makeStep('Click filter', 2), // ← fails here (failedStepNo=2)
          makeStep('Verify', 3),
        ]),
      ];
      const recorded: TestStepItem[] = [
        {
          step_no: 1,
          action: "Click 'Submit' button",
          expectation: '',
          parameter: '',
          screenshotUrl: '/uploads/recording/run-1/step_1.png',
        },
        {
          step_no: 2,
          action: "Fill 'Email' input",
          expectation: '',
          parameter: 'admin@test.com',
          screenshotUrl: '/uploads/recording/run-1/step_2.png',
        },
      ];

      const result = insertRecordedStepsIntoCases(cases, recorded, 2);

      const steps = result[0].TestStepComplete!;
      // 3 original + 2 recorded = 5 total, recorded inserted after step 2
      expect(steps).toHaveLength(5);
      expect(steps[0].action).toBe('Login');
      expect(steps[1].action).toBe('Click filter');
      // Recorded steps keep their screenshotUrl after splice + renumber
      expect(steps[2].screenshotUrl).toBe('/uploads/recording/run-1/step_1.png');
      expect(steps[3].screenshotUrl).toBe('/uploads/recording/run-1/step_2.png');
      // Trailing handwritten step has no screenshotUrl
      expect(steps[4].screenshotUrl).toBeUndefined();
      // step_no renumbered sequentially (1-based)
      expect(steps.map(s => s.step_no)).toEqual([1, 2, 3, 4, 5]);
    });

    it('recorded steps get isEdited=false (draft state) on insert', () => {
      const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1)])];
      const recorded: TestStepItem[] = [
        { step_no: 1, action: 'Recorded', expectation: '', parameter: '', screenshotUrl: '/x.png' },
      ];

      const result = insertRecordedStepsIntoCases(cases, recorded, 1);

      const inserted = result[0].TestStepComplete![1];
      expect(inserted.isEdited).toBe(false);
    });

    it('handwritten steps (no screenshotUrl) keep screenshotUrl undefined', () => {
      const cases: SelectedTestCase[] = [
        makeCase('case-1', [makeStep('Handwritten', 1)]),
      ];
      const recorded: TestStepItem[] = [
        { step_no: 1, action: 'Recorded', expectation: '', parameter: '' }, // no screenshotUrl
      ];

      const result = insertRecordedStepsIntoCases(cases, recorded, 1);

      // Inserted recorded step has screenshotUrl undefined (not provided)
      expect(result[0].TestStepComplete![1].screenshotUrl).toBeUndefined();
      // Handwritten step is unchanged
      expect(result[0].TestStepComplete![0].screenshotUrl).toBeUndefined();
    });

    it('preserves screenshotUrl when appending to last case (failedStepNo undefined)', () => {
      const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1)])];
      const recorded: TestStepItem[] = [
        { step_no: 1, action: 'X', expectation: '', parameter: '', screenshotUrl: '/s/1.png' },
        { step_no: 2, action: 'Y', expectation: '', parameter: '', screenshotUrl: '/s/2.png' },
      ];

      const result = insertRecordedStepsIntoCases(cases, recorded, undefined);

      const steps = result[0].TestStepComplete!;
      expect(steps).toHaveLength(3);
      expect(steps[1].screenshotUrl).toBe('/s/1.png');
      expect(steps[2].screenshotUrl).toBe('/s/2.png');
    });
  });

  describe('immutability & edge cases', () => {
    it('does not mutate the input array', () => {
      const originalCases: SelectedTestCase[] = [
        makeCase('case-1', [makeStep('A', 1), makeStep('B', 2)]),
      ];
      const originalCasesCopy = JSON.parse(JSON.stringify(originalCases));
      const recorded: TestStepItem[] = [{ step_no: 1, action: 'X', expectation: '', parameter: '' }];

      insertRecordedStepsIntoCases(originalCases, recorded, 1);

      // Input array unchanged
      expect(originalCases).toEqual(originalCasesCopy);
    });

    it('returns prev unchanged when recorded steps is empty', () => {
      const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1)])];

      const result = insertRecordedStepsIntoCases(cases, [], 1);

      expect(result).toBe(cases); // Same reference (short-circuit)
    });

    it('returns prev unchanged when recorded steps is null', () => {
      const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1)])];

      const result = insertRecordedStepsIntoCases(cases, null as any, 1);

      expect(result).toBe(cases);
    });

    it('handles case with null TestStepComplete', () => {
      const cases: SelectedTestCase[] = [
        { Id: 'case-1', Tag: '', TestStepComplete: null },
      ];
      const recorded: TestStepItem[] = [
        { step_no: 1, action: 'X', expectation: '', parameter: '' },
      ];

      // failedStepNo=1 but case has 0 steps → 1 > 0+0, not found → appends to last case
      const result = insertRecordedStepsIntoCases(cases, recorded, 1);

      // Treated as empty case, recorded steps appended
      expect(result[0].TestStepComplete).toHaveLength(1);
      expect(result[0].TestStepComplete![0].action).toBe('X');
    });

    it('inserts multiple recorded steps in order', () => {
      const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1), makeStep('B', 2)])];
      const recorded: TestStepItem[] = [
        { step_no: 1, action: 'First-rec', expectation: '', parameter: '' },
        { step_no: 2, action: 'Second-rec', expectation: '', parameter: '' },
        { step_no: 3, action: 'Third-rec', expectation: '', parameter: '' },
      ];

      const result = insertRecordedStepsIntoCases(cases, recorded, 1);

      expect(result[0].TestStepComplete).toHaveLength(5);
      expect(result[0].TestStepComplete![0].action).toBe('A');
      expect(result[0].TestStepComplete![1].action).toBe('First-rec');
      expect(result[0].TestStepComplete![2].action).toBe('Second-rec');
      expect(result[0].TestStepComplete![3].action).toBe('Third-rec');
      expect(result[0].TestStepComplete![4].action).toBe('B');
    });

    it('strips literal value from parameter field of recorded steps', () => {
      // RecordedStepItem.Parameter is a literal value (e.g. 'admin', 'US'),
      // but TestStepItem.parameter is the UserVarName column (expects variable
      // name like 'username'). insertRecordedStepsIntoCases must clear the
      // parameter field to avoid polluting the UserVarName input.
      const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1)])];
      const recorded: TestStepItem[] = [
        { step_no: 1, action: "Fill 'X' input with 'val'", expectation: '', parameter: 'val' },
        { step_no: 2, action: "Select 'US' from dropdown", expectation: '', parameter: 'US' },
      ];

      const result = insertRecordedStepsIntoCases(cases, recorded, 1);

      expect(result[0].TestStepComplete![1].parameter).toBe('');
      expect(result[0].TestStepComplete![2].parameter).toBe('');
    });

    it('Recording_StillInsertsStepsCorrectly (Phase C Task C4 — Phase B invariant)', () => {
      // Phase B stripped variable contracts (parameter, contractType,
      // originalValue) from TSC JSON — they now live in TestCaseVariable table.
      // This test verifies that recording still inserts steps correctly after
      // Phase B: the splice + renumber logic is intact, and inserted recorded
      // steps never carry variable fields (contractType / originalValue). The
      // recorder emits a literal parameter, which insertRecordedStepsIntoCases
      // already strips to '' — but it must also NOT inject contractType /
      // originalValue even if the recorded step somehow carried them.
      const cases: SelectedTestCase[] = [
        makeCase('case-1', [
          makeStep('Login', 1),
          makeStep('Click filter', 2), // ← fails here (failedStepNo=2)
          makeStep('Verify', 3),
        ]),
      ];
      // Recorded steps carrying extra variable fields that should be dropped.
      const recorded = [
        {
          step_no: 1,
          action: "Click 'Retry' button",
          expectation: '',
          parameter: 'retry',
          contractType: 1,
          ContractType: 1,
          originalValue: 'retry-old',
          screenshotUrl: '/uploads/recording/run-1/step_1.png',
        },
        {
          step_no: 2,
          action: "Fill 'Username' input with 'admin'",
          expectation: '',
          parameter: 'admin',
          contractType: 2,
          originalValue: 'default-user',
        },
      ] as any[];

      const result = insertRecordedStepsIntoCases(cases, recorded, 2);

      const steps = result[0].TestStepComplete!;
      // 3 original + 2 recorded = 5 total — splice logic intact.
      expect(steps).toHaveLength(5);
      expect(steps[0].action).toBe('Login');
      expect(steps[1].action).toBe('Click filter');
      // Recorded steps inserted after the failed step, in order.
      expect(steps[2].action).toBe("Click 'Retry' button");
      expect(steps[3].action).toBe("Fill 'Username' input with 'admin'");
      expect(steps[4].action).toBe('Verify');
      // step_no renumbered sequentially (1-based) per case.
      expect(steps.map(s => s.step_no)).toEqual([1, 2, 3, 4, 5]);
      // screenshotUrl passthrough preserved (Phase B only strips variable
      // fields — non-variable passthrough fields stay intact).
      expect(steps[2].screenshotUrl).toBe('/uploads/recording/run-1/step_1.png');

      // Phase B invariant: inserted recorded steps must NOT carry variable
      // contract fields. Even if the source recorded step had contractType /
      // originalValue, the insert logic must not propagate them — they belong
      // in TestCaseVariable table, not in TSC JSON.
      const insertedRetry = steps[2] as any;
      expect(insertedRetry.contractType).toBeUndefined();
      expect(insertedRetry.ContractType).toBeUndefined();
      expect(insertedRetry.originalValue).toBeUndefined();
      // parameter is stripped to '' (recorder literal → UserVarName input).
      expect(insertedRetry.parameter).toBe('');

      const insertedFill = steps[3] as any;
      expect(insertedFill.contractType).toBeUndefined();
      expect(insertedFill.ContractType).toBeUndefined();
      expect(insertedFill.originalValue).toBeUndefined();
      expect(insertedFill.parameter).toBe('');
    });

    it('strips expectation to empty string when undefined', () => {
      const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1)])];
      const recorded = [
        { step_no: 1, action: 'X', parameter: '' } as any, // expectation undefined
      ];

      const result = insertRecordedStepsIntoCases(cases, recorded, 1);

      expect(result[0].TestStepComplete![1].expectation).toBe('');
    });

    it('strips action to empty string when undefined', () => {
      const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1)])];
      const recorded = [{ step_no: 1, expectation: '', parameter: '' } as any];

      const result = insertRecordedStepsIntoCases(cases, recorded, 1);

      expect(result[0].TestStepComplete![1].action).toBe('');
    });
  });
});

// ─── IntentHint passthrough (spec: Recorder Selector-First Location) ────

describe('IntentHint passthrough (recorded_locator + container_anchor bridge)', () => {
  /**
   * Spec: recorder-selector-first-location/spec.md "Recorded Locator in IntentHint"
   *   — "recorded_locator survives through insertRecordedStepsIntoCases →
   *      buildSaveStep → DB round-trip, enabling FastPath / LLM routing to
   *      reuse the recorded locator on future runs."
   *
   * The fetchRecordedSteps mapper in useRecordingPoller.ts maps
   * `record_intenthint:String(item.record_intenthint || '')`. insertRecordedStepsIntoCases
   * must preserve this field so buildSaveStep can persist it to DB.
   */
  it('preserves IntentHint JSON string from recorded steps after splice + renumber', () => {
    const cases: SelectedTestCase[] = [
      makeCase('case-1', [
        makeStep('Login', 1),
        makeStep('Click filter', 2), // ← fails here (failedStepNo=2)
        makeStep('Verify', 3),
      ]),
    ];
    const intentHintJson = JSON.stringify({
      action: 'click',
      target: {
        type: 'button',
        semantic_locator: {
          recorded_locator: { css_selector: 'button.retry', ordinal_index: 1 },
          container_anchor: { heading: 'QA Multiplier' },
        },
      },
    });
    const recorded: TestStepItem[] = [
      {
        step_no: 1,
        action: "Click 'Retry' button",
        expectation: '',
        parameter: '',
        record_intenthint:intentHintJson,
      },
    ];

    const result = insertRecordedStepsIntoCases(cases, recorded, 2);

    const steps = result[0].TestStepComplete!;
    expect(steps).toHaveLength(4);
    // Inserted recorded step (index 2) must carry IntentHint
    const inserted = steps[2];
    expect(inserted.record_intenthint).toBe(intentHintJson);
    // Trailing handwritten step has no IntentHint (undefined)
    expect(steps[3].record_intenthint).toBeUndefined();
    // step_no renumbered sequentially (1-based)
    expect(steps.map(s => s.step_no)).toEqual([1, 2, 3, 4]);
  });

  it('preserves IntentHint for multiple recorded steps', () => {
    const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1)])];
    const recorded: TestStepItem[] = [
      { step_no: 1, action: 'X', expectation: '', parameter: '', record_intenthint:'{"action":"click"}' },
      { step_no: 2, action: 'Y', expectation: '', parameter: '', record_intenthint:'{"action":"fill"}' },
    ];

    const result = insertRecordedStepsIntoCases(cases, recorded, 1);

    const steps = result[0].TestStepComplete!;
    expect(steps[1].record_intenthint).toBe('{"action":"click"}');
    expect(steps[2].record_intenthint).toBe('{"action":"fill"}');
  });

  it('defaults IntentHint to empty string when not provided', () => {
    const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1)])];
    const recorded: TestStepItem[] = [
      { step_no: 1, action: 'X', expectation: '', parameter: '' }, // no IntentHint
    ];

    const result = insertRecordedStepsIntoCases(cases, recorded, 1);

    // IntentHint defaults to '' (not undefined) per s.record_intenthint || ''
    expect(result[0].TestStepComplete![1].record_intenthint).toBe('');
  });

  it('preserves IntentHint when appending to last case (failedStepNo undefined)', () => {
    const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1)])];
    const recorded: TestStepItem[] = [
      {
        step_no: 1,
        action: 'X',
        expectation: '',
        parameter: '',
        record_intenthint:'{"recorded_locator":{"css_selector":"#go"}}',
      },
    ];

    const result = insertRecordedStepsIntoCases(cases, recorded, undefined);

    expect(result[0].TestStepComplete![1].record_intenthint).toBe(
      '{"recorded_locator":{"css_selector":"#go"}}',
    );
  });

  it('preserves IntentHint with container_anchor only (no recorded_locator)', () => {
    const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1)])];
    const intentHintJson = JSON.stringify({
      action: 'toggle',
      container_anchor: { heading: 'Settings', card_selector: 'div.card:has(h3)' },
    });
    const recorded: TestStepItem[] = [
      { step_no: 1, action: 'Toggle switch', expectation: '', parameter: '', record_intenthint:intentHintJson },
    ];

    const result = insertRecordedStepsIntoCases(cases, recorded, 1);

    expect(result[0].TestStepComplete![1].record_intenthint).toBe(intentHintJson);
  });

  it('preserves complex nested IntentHint JSON (full recorded_locator)', () => {
    const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1)])];
    const intentHintJson = JSON.stringify({
      action: 'click',
      target_type: 'button',
      label: 'Submit',
      target: {
        type: 'button',
        text: 'Submit',
        selector: 'button#submit',
        semantic_locator: {
          context: 'form',
          role: 'button',
          recorded_locator: {
            css_selector: 'button#submit',
            ordinal_index: 2,
            depth_path: 'main>div:nth-child(3)>button:nth-child(2)',
            composite_key: 'button|submit|2|QA',
          },
          container_anchor: {
            heading: 'QA Multiplier',
            heading_tag: 'h3',
            card_class: 'div.rounded-lg.border',
            card_selector: 'div.rounded-lg.border:has(h3:has-text("QA"))',
          },
        },
      },
      context: 'form',
    });
    const recorded: TestStepItem[] = [
      { step_no: 1, action: "Click 'Submit' button", expectation: '', parameter: '', record_intenthint:intentHintJson },
    ];

    const result = insertRecordedStepsIntoCases(cases, recorded, 1);

    // Full nested JSON survives the splice + renumber round-trip
    const inserted = result[0].TestStepComplete![1];
    expect(inserted.record_intenthint).toBe(intentHintJson);
    // Verify it's still valid JSON
    const parsed = JSON.parse(inserted.record_intenthint!);
    expect(parsed.target.semantic_locator.recorded_locator.css_selector).toBe('button#submit');
    expect(parsed.target.semantic_locator.container_anchor.heading).toBe('QA Multiplier');
  });

  it('handwritten steps do not gain IntentHint field when recorded steps are inserted', () => {
    const cases: SelectedTestCase[] = [
      makeCase('case-1', [
        makeStep('Handwritten-1', 1),
        makeStep('Handwritten-2', 2), // ← fails here
        makeStep('Handwritten-3', 3),
      ]),
    ];
    const recorded: TestStepItem[] = [
      { step_no: 1, action: 'Recorded', expectation: '', parameter: '', record_intenthint:'{"action":"click"}' },
    ];

    const result = insertRecordedStepsIntoCases(cases, recorded, 2);

    const steps = result[0].TestStepComplete!;
    // Handwritten steps (0, 1, 3) have no IntentHint
    expect(steps[0].record_intenthint).toBeUndefined();
    expect(steps[1].record_intenthint).toBeUndefined();
    expect(steps[3].record_intenthint).toBeUndefined();
    // Only the recorded step (index 2) has IntentHint
    expect(steps[2].record_intenthint).toBe('{"action":"click"}');
  });

  it('handles empty IntentHint string gracefully', () => {
    const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1)])];
    const recorded: TestStepItem[] = [
      { step_no: 1, action: 'X', expectation: '', parameter: '', record_intenthint:'' },
    ];

    const result = insertRecordedStepsIntoCases(cases, recorded, 1);

    expect(result[0].TestStepComplete![1].record_intenthint).toBe('');
  });
});

describe('computeInsertGlobalIndex', () => {
  it('returns position after failed step in single case', () => {
    const cases: SelectedTestCase[] = [
      makeCase('case-1', [makeStep('A', 1), makeStep('B', 2), makeStep('C', 3)]),
    ];

    // failedStepNo=2 (global) → insert after step 2 → global index 2 (0-based)
    expect(computeInsertGlobalIndex(cases, 2)).toBe(2);
  });

  it('returns position after failed step in multi-case', () => {
    const cases: SelectedTestCase[] = [
      makeCase('case-1', [makeStep('A', 1), makeStep('B', 2)]), // global 1-2
      makeCase('case-2', [makeStep('C', 1), makeStep('D', 2)]), // global 3-4
    ];

    // failedStepNo=3 (global, in case-2) → insert after step 3 → global index 3 (0-based)
    expect(computeInsertGlobalIndex(cases, 3)).toBe(3);
  });

  it('returns total step count when failedStepNo is undefined', () => {
    const cases: SelectedTestCase[] = [
      makeCase('case-1', [makeStep('A', 1), makeStep('B', 2)]),
      makeCase('case-2', [makeStep('C', 1)]),
    ];

    // 3 total steps → append at end → global index 3
    expect(computeInsertGlobalIndex(cases, undefined)).toBe(3);
  });

  it('returns total step count when failedStepNo is 0', () => {
    const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1), makeStep('B', 2)])];

    expect(computeInsertGlobalIndex(cases, 0)).toBe(2);
  });

  it('returns 0 for empty cases array', () => {
    expect(computeInsertGlobalIndex([], undefined)).toBe(0);
    expect(computeInsertGlobalIndex([], 5)).toBe(0);
  });

  it('handles case with null TestStepComplete', () => {
    const cases: SelectedTestCase[] = [
      { Id: 'case-1', Tag: '', TestStepComplete: null },
    ];

    // 0 steps → append at 0
    expect(computeInsertGlobalIndex(cases, undefined)).toBe(0);
  });

  it('returns total when failedStepNo exceeds total', () => {
    const cases: SelectedTestCase[] = [makeCase('case-1', [makeStep('A', 1)])];

    // failedStepNo=99 → not found → return cumulative (total = 1)
    expect(computeInsertGlobalIndex(cases, 99)).toBe(1);
  });
});
