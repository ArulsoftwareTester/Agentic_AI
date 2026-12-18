import { useState, useCallback, useEffect } from 'react';
import { message, Modal } from 'antd';
import type { suiteDetail, StepLockStatusResult } from '@/types/suite';
import {
  CreateOrUpdateIntent,
  GetAllIntentList,
  DeleteIntent,
  BatchCreateOrUpdateIntentMapping,
  DeleteIntentMapping,
  GetAllIntentMappingList,
  BatchAddCasesAndCreateGroup,
  getTestCasePageList,
  getTestCaseVariableContracts,
  updateTestCaseVariableContract,
  deleteTestCaseVariableContract,
} from '@/api/projectApi';

export interface TestStepItem {
  step_no: number;
  action: string;
  expectation: string;
  // Phase B: parameter is now optional — variable contracts live in TestCaseVariable table.
  parameter?: string;
  contractType?: number | string;
  ContractType?: number | string;
  originalValue?: string;
  /**
   * 临时标记：标记录制步骤（前端 only，不存 DB）。
   * - insertRecordedStepsIntoCases 插入时设 true
   * - handleSaveEdit 编辑保存后清除（用户编辑 = 决策保留）
   * - saveTestCaseSteps 序列化时自动丢弃（只取 6 个字段）
   * - 刷新页面后 API 返回无此字段，自然消失
   */
  isRecorded?: boolean;
  /**
   * Screenshot captured at recording time (spec §2.1 改动 3, §11.6).
   * - Populated for recorded steps; undefined for handwritten steps
   * - Used by StepEditor to render an 80x60 thumbnail next to the step row
   * - Clicking the thumbnail opens a full-size Modal preview
   */
  screenshotUrl?: string;
  /**
   * Whether a recorded step's NL has been edited by the user (spec §11.7).
   * - false when first inserted from recording → draft shows in light-gray placeholder
   * - set to true after the user edits+saves the action text → normal black color
   */
  isEdited?: boolean;
  /**
   * Immutable recorder-produced intent hint JSON (snake_case key, matches the
   * field name persisted in DB TestStepComplete JSON).
   * - Source: MCP nl_converter writes "record_intenthint" into each action object
   * - Carries recorded_locator + container_anchor selector data verbatim
   * - Preserved through insertRecordedStepsIntoCases → buildSaveStep → DB →
   *   OrchestratorStepParser(s["record_intenthint"]) → TestStep.RecordIntentHint →
   *   FastPath merge (inject recorded_locator + container_anchor into cached
   *   IntentHintJson).
   * - Cleared by TestStepSaveMergeHelper when the user edits the step
   *   (recorder data is stale after edit).
   *
   * Note: snake_case key (NOT camelCase IntentHint) is intentional — it
   * matches the C# OrchestratorStepParser's `s["record_intenthint"]` lookup
   * so Newtonsoft.Json can read it without case-insensitive fallback.
   * The LLM-standardized hint lives in `intent_hint` (separate field).
   */
  record_intenthint?: string;
}

export interface SelectedTestCase {
  Id: string | null;
  Tag: string | null;
  TestStepComplete: TestStepItem[] | null;
}

/**
 * 纯函数：将录制步骤批量插入到 selectTestCases 数组的失败/暂停步骤之后。
 * 不含副作用（不调 setState / message），仅返回新数组。供 handleAddRecordedSteps 调用，
 * 也供单元测试独立验证 splice + 重新编号逻辑。
 *
 * 行为（spec §4 Frontend Polling + Batch Insert）：
 *   - failedStepNo 是后端返回的 1-based 全局步骤号；找不到时追加到末尾
 *   - 录制步骤无 source 字段（v3.0：与手写步骤完全混排）
 *   - 插入后 case 内 step_no 重新编号（1-based 顺序）
 *
 * @param prev 当前 selectTestCases 快照
 * @param recordedSteps 录制步骤（来自 GET /api/recording/steps/{runGuid}）
 * @param failedStepNo 失败/暂停步骤的全局 1-based 序号（可选）
 * @returns 新的 selectTestCases 数组（原数组不变）
 */
export function insertRecordedStepsIntoCases(
  prev: SelectedTestCase[],
  recordedSteps: TestStepItem[],
  failedStepNo?: number,
): SelectedTestCase[] {
  if (!recordedSteps || recordedSteps.length === 0) {
    return prev;
  }

  // 录制步骤无 source 字段（v3.0），与手写步骤完全混排
  // isRecorded: true 临时标记（前端 only），用户编辑/保存后自动清除
  // screenshotUrl: 透传录制截图 URL（spec §2.1 改动 3），用于 StepEditor 缩略图显示
  // isEdited: false 标记录制草稿未编辑状态（spec §11.7），用户编辑后置 true
  // parameter: 必须置空！后端 RecordedStepItem.Parameter 是用户输入的字面值（如 'admin'），
  // 而 StepEditor 的 parameter 列是 UserVarName（变量名如 username）。直接透传会把字面值
  // 污染到 UserVarName 输入框。字面值已嵌入 action NL 文本（如 "Fill 'Email' with 'a@b.com'"）。
  // record_intenthint: preserve the recorder-captured intent hint JSON (incl.
  // recorded_locator + container_anchor) so buildSaveStep can persist it to
  // TestStepComplete → OrchestratorStepParser reads it → TestStep.RecordIntentHint
  // → FastPath merge injects selectors into cached IntentHintJson on re-runs.
  const newStepsToInsert = recordedSteps.map(s => ({
    step_no: 0,
    action: String(s.action || ''),
    expectation: String(s.expectation || ''),
    parameter: '',
    isRecorded: true,
    screenshotUrl: s.screenshotUrl,
    isEdited: false,
    record_intenthint: s.record_intenthint || '',
  }));

  const targetGlobalStepNo = failedStepNo && failedStepNo > 0 ? failedStepNo : 0;

  const newSelectTestCases: SelectedTestCase[] = [...prev];
  let currentTotalSteps = 0;
  let inserted = false;

  for (let i = 0; i < newSelectTestCases.length; i++) {
    const item = newSelectTestCases[i];
    const stepsArr = item?.TestStepComplete || [];
    const itemStepsCount = stepsArr.length;

    if (targetGlobalStepNo > 0 && targetGlobalStepNo <= currentTotalSteps + itemStepsCount) {
      // 找到目标 case：失败步骤在此 case 内
      const localStepIdx = targetGlobalStepNo - currentTotalSteps - 1; // 0-based local index
      const insertIdx = localStepIdx + 1; // 插入到失败步骤之后
      const updatedSteps = [...stepsArr];
      updatedSteps.splice(insertIdx, 0, ...newStepsToInsert);
      // 重新编号 step_no（case 内 1-based，复用 handleAddStepConfirm 逻辑）
      const renumbered = updatedSteps.map((step, idx) => ({ ...step, step_no: idx + 1 }));
      newSelectTestCases[i] = { ...item, TestStepComplete: renumbered };
      inserted = true;
      break;
    }
    currentTotalSteps += itemStepsCount;
  }

  if (!inserted) {
    // 找不到失败步骤（或 failedStepNo 未传）→ 追加到最后一个 case 末尾
    const lastIdx = newSelectTestCases.length - 1;
    if (lastIdx < 0) {
      newSelectTestCases.push({
        Id: '',
        Tag: '',
        TestStepComplete: newStepsToInsert.map((s, idx) => ({ ...s, step_no: idx + 1 })),
      });
    } else {
      const lastItem = newSelectTestCases[lastIdx];
      const lastSteps = [...(lastItem?.TestStepComplete || [])];
      lastSteps.push(...newStepsToInsert);
      const renumbered = lastSteps.map((step, idx) => ({ ...step, step_no: idx + 1 }));
      newSelectTestCases[lastIdx] = { ...lastItem, TestStepComplete: renumbered };
    }
  }

  return newSelectTestCases;
}

/**
 * 纯函数：计算录制步骤插入后的全局 step 索引（0-based）。
 * 用于 updateIntentStepIndices 的 globalIndex 参数。失败/暂停步骤之后的位置。
 */
export function computeInsertGlobalIndex(
  selectTestCases: SelectedTestCase[],
  failedStepNo?: number,
): number {
  const targetGlobalStepNo = failedStepNo && failedStepNo > 0 ? failedStepNo : 0;
  if (targetGlobalStepNo === 0) {
    // 追加到末尾：当前总步数
    return selectTestCases.reduce(
      (sum, tc) => sum + (tc?.TestStepComplete?.length || 0),
      0,
    );
  }
  let cumulative = 0;
  for (let i = 0; i < selectTestCases.length; i++) {
    const itemStepsCount = selectTestCases[i]?.TestStepComplete?.length || 0;
    if (targetGlobalStepNo <= cumulative + itemStepsCount) {
      const localStepIdx = targetGlobalStepNo - cumulative - 1;
      return cumulative + localStepIdx + 1;
    }
    cumulative += itemStepsCount;
  }
  return cumulative;
}

export interface IntentType {
  id: string;
  name: string;
  steps: number[];
  role: string;
  mappingData?: any[];
  token?: string | null;
  baseCreateTime?: string;
  baseCreatorId?: number;
  baseVersion?: number;
  baseModifyTime?: string;
  baseModifierId?: number;
  baseIsDelete?: number;
  testcaseId?: string | number;
}

interface UseStepEditorParams {
  testCaseId: string | undefined;
  detail: suiteDetail;
  selectTestCases: any[];
  setSelectTestCases: React.Dispatch<React.SetStateAction<any[]>>;
  formValues: suiteDetail;
  environmentId: string;
  currentSuiteId: string | undefined;
  stepLockStatus: StepLockStatusResult | null;
  isStepLocked: (stepNo: number) => boolean;
  handleUnlockStep: (stepNo: number) => Promise<void>;
  autoStepLock: boolean;
  currentView: 'edit' | 'run';
  accountList: any[];
  getSelectedProject: () => string | number;
}

/**
 * Task 9: Mobile step semantic keywords. Used to detect whether a step's
 * `action` text describes an Appium-driven mobile interaction (tap/swipe/
 * scroll/locator strategies/context switches) rather than a Playwright web
 * verb (navigate/click/fill). Used to let mobile verbs pass through any
 * web-oriented normalization/validation that previously assumed only
 * browser actions.
 */
export const MOBILE_ACTION_KEYWORDS = [
  'tap',
  'swipe',
  'scroll',
  'find_by_accessibility_id',
  'find_by_xpath',
  'long_press',
  'switch_to_webview',
  'switch_to_native',
];

/**
 * Task 9: Returns true when the given action text contains a mobile
 * (Appium) verb. Example: `isMobileAction('tap login')` → true,
 * `isMobileAction('click submit')` → false.
 */
export function isMobileAction(action: string): boolean {
  if (!action) return false;
  const lowered = action.toLowerCase();
  return MOBILE_ACTION_KEYWORDS.some(kw => lowered.includes(kw));
}

export function normalizeContractType(value: any): number {
  if (value === 1 || value === '1' || value === 'In') return 1;
  if (value === 2 || value === '2' || value === 'Out') return 2;
  return Number(value) || 0;
}

export function getStepContractType(step: any): number {
  const lowerContractType = normalizeContractType(step?.contractType);
  const upperContractType = normalizeContractType(step?.ContractType);
  return lowerContractType || upperContractType;
}

export function getStepVariableContractType(step: any, variableContracts?: any[]): number {
  // Phase B: read from TestCaseVariable data, not TSC step fields
  if (variableContracts && step?.step_no != null) {
    const contract = variableContracts.find((vc: any) => {
      const vcStepNo = vc.step_no ?? vc.StepNo ?? vc.stepNo;
      return Number(vcStepNo) === Number(step.step_no);
    });
    if (contract) {
      const ct = normalizeContractType(contract.contractType ?? contract.ContractType);
      const hasParam = typeof (contract.userVarName ?? contract.UserVarName) === 'string'
        && (contract.userVarName ?? contract.UserVarName).trim() !== '';
      return hasParam && ct === 0 ? 1 : ct;
    }
    return 0;
  }
  // Fallback: read from TSC step fields (backward compat for useRunMonitor save + unit tests)
  const hasParameter = typeof step?.parameter === 'string' && step.parameter.trim() !== '';
  const contractType = getStepContractType(step);
  return hasParameter && contractType === 0 ? 1 : contractType;
}

export function contractTypeToLabel(value: any): string {
  return normalizeContractType(value) === 2 ? 'Out' : 'In';
}

export function useStepEditor({
  testCaseId,
  detail,
  selectTestCases,
  setSelectTestCases,
  formValues: _formValues,
  environmentId,
  currentSuiteId,
  stepLockStatus: _stepLockStatus,
  isStepLocked: _isStepLocked,
  handleUnlockStep: _handleUnlockStep,
  autoStepLock: _autoStepLock,
  currentView: _currentView,
  accountList: _accountList,
  getSelectedProject,
}: UseStepEditorParams) {
  const [draggedItem, setDraggedItem] = useState<{ itemIndex: number; stepIndex: number } | null>(null);
  const [editingStep, setEditingStep] = useState<{ itemIndex: number; stepIndex: number; field: 'action' | 'expectation' | 'parameter' } | null>(null);
  const [editingValue, setEditingValue] = useState<string>('');
  const [isJustStartedEditing, setIsJustStartedEditing] = useState<boolean>(false);
  const [addStepTarget, setAddStepTarget] = useState<{ itemIndex: number; stepIndex: number } | null>(null);
  const [newStepAction, setNewStepAction] = useState('');
  const [newStepExpectation, setNewStepExpectation] = useState('');
  const [stepValidationError, setStepValidationError] = useState('');
  const [isAddStepModalVisible, setIsAddStepModalVisible] = useState(false);
  const [isTestCaseModalVisible, setIsTestCaseModalVisible] = useState(false);
  const [maximizeStepModal, setMaximizeStepModal] = useState<{ itemIndex: number; stepIndex: number; field: 'action' | 'expectation' } | null>(null);
  const [maximizeStepValue, setMaximizeStepValue] = useState('');
  const [selectedStepIndices, setSelectedStepIndices] = useState<Set<number>>(new Set());
  const [intents, setIntents] = useState<IntentType[]>([]);
  const [currentIntentView, setCurrentIntentView] = useState<'detail' | 'intent'>('detail');
  const [isGroupModalVisible, setIsGroupModalVisible] = useState(false);
  const [isViewModalVisible, setIsViewModalVisible] = useState(false);
  const [isAddStepsModalVisible, setIsAddStepsModalVisible] = useState(false);
  const [groupInfo, setGroupInfo] = useState<any>(null);
  const [intentName, setIntentName] = useState('');
  const [selectedStepsArray, setSelectedStepsArray] = useState<number[]>([]);
  const [currentIntentIdx, setCurrentIntentIdx] = useState<number>(-1);
  const [stepsToAdd, setStepsToAdd] = useState<Set<number>>(new Set());
  const [selectedRole, setSelectedRole] = useState('');
  const [isAddIntentModalVisible, setIsAddIntentModalVisible] = useState(false);
  const [savingIntentId, setSavingIntentId] = useState<string | null>(null);
  const [caseList, setCaseList] = useState<any[]>([]);
  const [selectTestCase, setSelectTestCase] = useState<SelectedTestCase>({
    Id: '',
    Tag: '',
    TestStepComplete: null,
  });
  // Phase B: variable contracts fetched from TestCaseVariable table (suite-specific).
  // Replaces step.parameter/contractType as the source of truth for the variable UI.
  const [variableContracts, setVariableContracts] = useState<any[]>([]);

  const getGlobalStepIdx = useCallback((itemIndex: number, stepIndex: number): number => {
    let globalIndex = 0;
    for (let i = 0; i < itemIndex; i++) {
      globalIndex += (selectTestCases[i]?.TestStepComplete?.length || 0);
    }
    return globalIndex + stepIndex;
  }, [selectTestCases]);

  const updateIntentStepIndices = useCallback((params: {
    type: 'insert' | 'delete' | 'move';
    globalIndex: number;
    count?: number;
    targetIndex?: number;
  }) => {
    const { type, globalIndex, count = 1, targetIndex } = params;
    setIntents(prev => {
      if (prev.length === 0) return prev;
      return prev.map(intent => {
        let newSteps = [...intent.steps];
        switch (type) {
          case 'insert':
            newSteps = newSteps.map(s => s >= globalIndex ? s + count : s);
            break;
          case 'delete':
            newSteps = newSteps.filter(s => s !== globalIndex).map(s => s > globalIndex ? s - count : s);
            break;
          case 'move': {
            const from = globalIndex;
            const to = targetIndex!;
            newSteps = newSteps.map(s => {
              if (s === from) return to;
              if (from < to) {
                if (s > from && s <= to) return s - 1;
              } else {
                if (s >= to && s < from) return s + 1;
              }
              return s;
            });
            break;
          }
        }
        return { ...intent, steps: newSteps };
      });
    });
  }, []);

  const handleDragStart = useCallback((itemIndex: number, stepIndex: number) => {
    setDraggedItem({ itemIndex, stepIndex });
  }, []);

  const handleDragOver = useCallback((e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
  }, []);

  const handleDrop = useCallback((targetItemIndex: number, targetStepIndex: number) => {
    if (!draggedItem) return;
    const { itemIndex: sourceItemIndex, stepIndex: sourceStepIndex } = draggedItem;
    if (sourceItemIndex === targetItemIndex && sourceStepIndex === targetStepIndex) {
      setDraggedItem(null);
      return;
    }
    const oldGlobalIdx = getGlobalStepIdx(sourceItemIndex, sourceStepIndex);
    let newGlobalIdx = getGlobalStepIdx(targetItemIndex, targetStepIndex);
    if (sourceItemIndex < targetItemIndex) {
      newGlobalIdx -= 1;
    }
    setSelectTestCases(prev => {
      const newSelectTestCases = [...prev];
      const draggedStep = newSelectTestCases[sourceItemIndex].TestStepComplete[sourceStepIndex];
      if (sourceItemIndex === targetItemIndex) {
        const newSteps = [...newSelectTestCases[sourceItemIndex].TestStepComplete];
        newSteps.splice(sourceStepIndex, 1);
        newSteps.splice(targetStepIndex, 0, draggedStep);
        newSelectTestCases[sourceItemIndex] = { ...newSelectTestCases[sourceItemIndex], TestStepComplete: newSteps };
      } else {
        const sourceSteps = [...newSelectTestCases[sourceItemIndex].TestStepComplete];
        const targetSteps = [...newSelectTestCases[targetItemIndex].TestStepComplete];
        sourceSteps.splice(sourceStepIndex, 1);
        targetSteps.splice(targetStepIndex, 0, draggedStep);
        newSelectTestCases[sourceItemIndex] = { ...newSelectTestCases[sourceItemIndex], TestStepComplete: sourceSteps };
        newSelectTestCases[targetItemIndex] = { ...newSelectTestCases[targetItemIndex], TestStepComplete: targetSteps };
      }
      return newSelectTestCases;
    });
    updateIntentStepIndices({ type: 'move', globalIndex: oldGlobalIdx, targetIndex: newGlobalIdx });
    setDraggedItem(null);
  }, [draggedItem, setSelectTestCases, selectTestCases, getGlobalStepIdx, updateIntentStepIndices]);

  const deleteStep = useCallback((index: number, stepIndex: number) => {
    // Phase B: clean up TestCaseVariable row on step delete
    const testCase = selectTestCases[index];
    const step = testCase?.TestStepComplete?.[stepIndex];
    const stepNo = step?.step_no;

    const globalIndex = getGlobalStepIdx(index, stepIndex);
    setSelectTestCases(prev => {
      const newSelectTestCases = [...prev];
      const testCase = newSelectTestCases[index];
      if (testCase && testCase.TestStepComplete) {
        const newTestSteps = [...testCase.TestStepComplete];
        newTestSteps.splice(stepIndex, 1);
        if (newTestSteps.length === 0) {
          const updatedTestCases = [...newSelectTestCases];
          updatedTestCases.splice(index, 1);
          return updatedTestCases;
        }
        newSelectTestCases[index] = { ...testCase, TestStepComplete: newTestSteps };
      }
      return newSelectTestCases;
    });
    updateIntentStepIndices({ type: 'delete', globalIndex, count: 1 });

    // Phase B: clean up TestCaseVariable row on step delete
    if (testCaseId && currentSuiteId && stepNo) {
      deleteTestCaseVariableContract(testCaseId, currentSuiteId, stepNo)
        .then(() => {
          // Remove from local variableContracts state
          setVariableContracts(prev => prev.filter((vc: any) => {
            const vcStepNo = vc.step_no ?? vc.StepNo ?? vc.stepNo;
            return Number(vcStepNo) !== Number(stepNo);
          }));
        })
        .catch((e: any) => {
          console.error('Phase B: failed to delete variable contract:', e);
        });
    }
  }, [setSelectTestCases, selectTestCases, getGlobalStepIdx, updateIntentStepIndices, testCaseId, currentSuiteId]);

  const handleStartEdit = useCallback((itemIndex: number, stepIndex: number, field: 'action' | 'expectation' | 'parameter', currentValue: string) => {
    setIsJustStartedEditing(true);
    setEditingStep({ itemIndex, stepIndex, field });
    setEditingValue(currentValue);
    setTimeout(() => { setIsJustStartedEditing(false); }, 100);
  }, []);

  const handleSaveEdit = useCallback(() => {
    if (!editingStep || isJustStartedEditing) return;
    const { itemIndex, stepIndex, field } = editingStep;
    setSelectTestCases(prev => {
      const newSelectTestCases = [...prev];
      const testCase = newSelectTestCases[itemIndex];
      if (testCase && testCase.TestStepComplete && testCase.TestStepComplete[stepIndex]) {
        const newTestSteps = [...testCase.TestStepComplete];
        // 用户编辑 = 决策保留，清除 isRecorded 临时标记
        // 同时标记 isEdited=true（spec §11.7）：录制草稿已人审，NL 显示正常黑色
        const { isRecorded: _dropped, ...rest } = newTestSteps[stepIndex];
        newTestSteps[stepIndex] = { ...rest, [field]: editingValue, isEdited: true };
        newSelectTestCases[itemIndex] = { ...testCase, TestStepComplete: newTestSteps };
      }
      return newSelectTestCases;
    });
    setEditingStep(null);
    setEditingValue('');
  }, [editingStep, isJustStartedEditing, editingValue, setSelectTestCases]);

  const handleCancelEdit = useCallback(() => {
    setEditingStep(null);
    setEditingValue('');
  }, []);

  const handleEditInputChange = useCallback((e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setEditingValue(e.target.value);
  }, []);

  const handleEditKeyDown = useCallback((e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter') { handleSaveEdit(); }
    else if (e.key === 'Escape') { handleCancelEdit(); }
  }, [handleSaveEdit, handleCancelEdit]);

  const handleCaseStepMoreClick = useCallback(() => { setIsTestCaseModalVisible(true); }, []);
  const handleTestCaseModalClose = useCallback(() => { setIsTestCaseModalVisible(false); }, []);

  const handleAddStepClick = useCallback((itemIndex: number, stepIndex: number) => {
    setAddStepTarget({ itemIndex, stepIndex });
    setIsAddStepModalVisible(true);
  }, []);

  const handleAddStepModalClose = useCallback(() => {
    setIsAddStepModalVisible(false);
    setNewStepAction('');
    setNewStepExpectation('');
    setStepValidationError('');
    setAddStepTarget(null);
  }, []);

  const handleAddStepConfirm = useCallback(() => {
    if (!newStepAction.trim()) { setStepValidationError('Please enter Action'); return; }
    if (!addStepTarget) { message.error('No target step selected'); return; }
    const { itemIndex, stepIndex } = addStepTarget;
    const globalIndex = getGlobalStepIdx(itemIndex, stepIndex + 1);
    setSelectTestCases(prev => {
      const newSelectTestCases = [...prev];
      const targetCase = newSelectTestCases[itemIndex];
      if (!targetCase || !targetCase.TestStepComplete) { message.error('Invalid target case'); return prev; }
      const newSteps = [...targetCase.TestStepComplete];
      const insertIndex = stepIndex + 1;
      const newStep = { step_no: 0, action: newStepAction.trim(), expectation: newStepExpectation.trim(), parameter: '' };
      newSteps.splice(insertIndex, 0, newStep);
      const updatedSteps = newSteps.map((step: any, i: number) => ({ ...step, step_no: i + 1 }));
      newSelectTestCases[itemIndex] = { ...targetCase, TestStepComplete: updatedSteps };
      return newSelectTestCases;
    });
    updateIntentStepIndices({ type: 'insert', globalIndex, count: 1 });
    handleAddStepModalClose();
    setAddStepTarget(null);
    message.success('Step added successfully');
  }, [newStepAction, newStepExpectation, addStepTarget, setSelectTestCases, handleAddStepModalClose, selectTestCases, getGlobalStepIdx, updateIntentStepIndices]);

  /**
   * 批量插入录制步骤到 TestStepComplete（Task 9，v3.0）
   * 复用 handleAddStepConfirm 的 splice + 重新编号逻辑（useStepEditor.ts L297-318）。
   *
   * - 批量 splice 到 selectTestCases[i].TestStepComplete（插入到失败/暂停步骤之后）
   * - 重新编号 step_no（case 内 1-based）
   * - 录制步骤无 source 标记（v3.0：与手写步骤完全混排）
   * - 编辑/删除复用现有 handleStartEdit / handleSaveEdit / deleteStep（无需改动）
   *
   * @param steps 录制步骤数组（来自 GET /api/recording/steps/{runGuid}）
   * @param failedStepNo 失败/暂停步骤的全局 1-based 序号（来自后端 TriggerStepNo）
   */
  const handleAddRecordedSteps = useCallback((steps: TestStepItem[], failedStepNo?: number) => {
    if (!steps || steps.length === 0) {
      message.warning('No recorded steps to insert');
      return;
    }

    const insertCount = steps.length;
    // 计算插入位置（0-based global index），基于当前 selectTestCases
    const insertGlobalIndex = computeInsertGlobalIndex(selectTestCases, failedStepNo);

    setSelectTestCases(prev => insertRecordedStepsIntoCases(prev, steps, failedStepNo));

    // 更新 intent step indices（批量插入）
    updateIntentStepIndices({ type: 'insert', globalIndex: insertGlobalIndex, count: insertCount });
    message.success(`Inserted ${insertCount} recorded step(s)${failedStepNo ? ` after step ${failedStepNo}` : ''}`);
  }, [selectTestCases, setSelectTestCases, updateIntentStepIndices]);

  const getAllSteps = useCallback((): any[] => {
    const steps: any[] = [];
    try {
      if (selectTestCases && Array.isArray(selectTestCases)) {
        selectTestCases.forEach((testCase) => {
          if (testCase && testCase.TestStepComplete && Array.isArray(testCase.TestStepComplete)) {
            steps.push(...testCase.TestStepComplete);
          }
        });
      }
    } catch (error) { console.error('Error in getAllSteps:', error); }
    return steps;
  }, [selectTestCases]);

  const showIntentToast = useCallback((msg: string, isError = false) => {
    if (isError) { message.error(msg); } else { message.success(msg); }
  }, []);

  const isStepAlreadyAdded = useCallback((stepIdx: number): boolean => {
    return intents.some((intent) => intent.steps.includes(stepIdx));
  }, [intents]);

  const areStepsConsecutive = useCallback((steps: number[]): boolean => {
    if (steps.length === 0) return true;
    const sortedSteps = [...steps].sort((a, b) => a - b);
    for (let i = 1; i < sortedSteps.length; i++) {
      if (sortedSteps[i] !== sortedSteps[i - 1] + 1) return false;
    }
    return true;
  }, []);

  const groupSelectedSteps = useCallback(() => {
    if (selectedStepIndices.size === 0) { showIntentToast('Please select steps first', true); return; }
    const stepsArray = Array.from(selectedStepIndices).sort((a, b) => a - b);
    const alreadyAddedSteps = stepsArray.filter(stepIdx => isStepAlreadyAdded(stepIdx));
    if (alreadyAddedSteps.length > 0) { showIntentToast(`Steps ${alreadyAddedSteps.map(idx => idx + 1).join(', ')} have already been added to intents`, true); return; }
    if (!areStepsConsecutive(stepsArray)) { showIntentToast('Selected steps must be consecutive', true); return; }
    if (intents.length > 0) {
      const lastIntent = intents[intents.length - 1];
      const lastStepIdx = Math.max(...lastIntent.steps);
      const invalidSteps = stepsArray.filter(stepIdx => stepIdx <= lastStepIdx);
      if (invalidSteps.length > 0) { showIntentToast(`Steps ${invalidSteps.map(idx => idx + 1).join(', ')} cannot be added. Please select steps after step ${lastStepIdx + 1}`, true); return; }
    }
    setSelectedStepsArray(stepsArray);
    setIntentName('intent.' + Date.now());
    setSelectedRole('');
    setIsGroupModalVisible(true);
  }, [selectedStepIndices, intents, isStepAlreadyAdded, areStepsConsecutive, showIntentToast]);

  const handleCreateIntent = useCallback(async () => {
    try {
      if (!intentName) { showIntentToast('Please enter intent name', true); return; }
      if (!testCaseId) { showIntentToast('Test case ID is required', true); return; }
      const intentData = { testcaseId: testCaseId, intentName: intentName, role: selectedRole };
      const intentResponse = await CreateOrUpdateIntent(intentData);
      if (intentResponse.data && intentResponse.data.Tag === 1) {
        const intentId = intentResponse.data.Data;
        const mappingData = selectedStepsArray.map((stepIdx, index) => {
          const allStepsList = getAllSteps();
          return { IntentId: intentId, TestStep: allStepsList[stepIdx]?.action || '', Parameter: allStepsList[stepIdx]?.parameter || '', SortOrder: index + 1 };
        });
        if (mappingData.length > 0) { await BatchCreateOrUpdateIntentMapping(mappingData); }
        setIntents((prev: IntentType[]) => [...prev, { id: intentId.toString(), name: intentName, steps: selectedStepsArray || [], role: selectedRole }]);
        setSelectedStepIndices(new Set());
        showIntentToast('Created intent "' + intentName + '" with ' + (selectedStepsArray?.length || 0) + ' steps');
        setCurrentIntentView('intent');
        setIsGroupModalVisible(false);
        setSelectedRole('');
      } else { showIntentToast('Failed to create intent: ' + (intentResponse.data?.Message || 'Unknown error'), true); }
    } catch (error) { console.error('Error in handleCreateIntent:', error); showIntentToast('Failed to create intent', true); }
  }, [intentName, testCaseId, selectedRole, selectedStepsArray, getAllSteps, showIntentToast]);

  const openAddStepsModal = useCallback((intentIdx: number) => {
    setCurrentIntentIdx(intentIdx);
    setStepsToAdd(new Set());
    setIsAddStepsModalVisible(true);
  }, []);

  const handleStepSelect = useCallback((stepIdx: number) => {
    setStepsToAdd(prev => {
      const newSteps = new Set(prev);
      if (newSteps.has(stepIdx)) { newSteps.delete(stepIdx); } else { newSteps.add(stepIdx); }
      return newSteps;
    });
  }, []);

  const handleAddSteps = useCallback(async () => {
    try {
      if (stepsToAdd.size === 0) { showIntentToast('Please select steps first', true); return; }
      if (currentIntentIdx < 0 || currentIntentIdx >= intents.length) { showIntentToast('Invalid intent index', true); return; }
      const currentIntent = intents[currentIntentIdx];
      if (!currentIntent || !currentIntent.id) { showIntentToast('Invalid intent', true); return; }
      const stepsArray = Array.from(stepsToAdd).sort((a, b) => a - b);
      const alreadyAddedSteps = stepsArray.filter(stepIdx => isStepAlreadyAdded(stepIdx));
      if (alreadyAddedSteps.length > 0) { showIntentToast(`Steps ${alreadyAddedSteps.map(idx => idx + 1).join(', ')} have already been added to intents`, true); return; }
      if (!areStepsConsecutive(stepsArray)) { showIntentToast('Selected steps must be consecutive', true); return; }
      if (currentIntent.steps.length > 0) {
        const lastStepIdx = Math.max(...currentIntent.steps);
        const invalidSteps = stepsArray.filter(stepIdx => stepIdx <= lastStepIdx);
        if (invalidSteps.length > 0) { showIntentToast(`Steps ${invalidSteps.map(idx => idx + 1).join(', ')} cannot be added. Please select steps after step ${lastStepIdx + 1}`, true); return; }
      }
      const mappingData = stepsArray.map((stepIdx) => {
        const allStepsList = getAllSteps();
        return { IntentId: currentIntent.id, TestStep: allStepsList[stepIdx]?.action || '', Parameter: allStepsList[stepIdx]?.parameter || '', SortOrder: stepIdx + 1 };
      });
      if (mappingData.length > 0) {
        const response = await BatchCreateOrUpdateIntentMapping(mappingData);
        if (response.data && response.data.Tag !== 1) { showIntentToast('Failed to add steps: ' + (response.data?.Message || 'Unknown error'), true); return; }
      }
      setIntents(prev => {
        const newIntents = [...prev];
        if (newIntents[currentIntentIdx]) {
          if (!newIntents[currentIntentIdx].steps) { newIntents[currentIntentIdx].steps = []; }
          stepsArray.forEach(stepIdx => { if (!newIntents[currentIntentIdx].steps.includes(stepIdx)) { newIntents[currentIntentIdx].steps.push(stepIdx); } });
          newIntents[currentIntentIdx].steps.sort((a, b) => a - b);
        }
        return newIntents;
      });
      showIntentToast(`Added ${stepsArray.length} steps to intent`);
      setIsAddStepsModalVisible(false);
    } catch (error) { console.error('Error in handleAddSteps:', error); showIntentToast('Failed to add steps', true); }
  }, [stepsToAdd, currentIntentIdx, intents, isStepAlreadyAdded, areStepsConsecutive, getAllSteps, showIntentToast]);

  const addIntent = useCallback(() => {
    setIntentName('intent.' + Date.now());
    setSelectedStepsArray([]);
    setSelectedRole('');
    setIsGroupModalVisible(true);
  }, []);

  const deleteIntent = useCallback((intentIdx: number) => {
    const intent = intents[intentIdx];
    if (!intent || !intent.id) { showIntentToast('Invalid intent', true); return; }
    Modal.confirm({
      title: 'Confirm Delete',
      content: 'Delete this intent? Steps will become ungrouped.',
      onOk: async () => {
        try {
          const response = await DeleteIntent({ ids: intent.id });
          if (response.data && response.data.Tag === 1) {
            setIntents((prev: IntentType[]) => prev.filter((_, idx) => idx !== intentIdx));
            showIntentToast('Intent deleted');
          } else { showIntentToast('Failed to delete intent: ' + (response.data?.Message || 'Unknown error'), true); }
        } catch (error) { console.error('Error in deleteIntent:', error); showIntentToast('Failed to delete intent', true); }
      },
      okText: 'Confirm',
      cancelText: 'Cancel'
    });
  }, [intents, showIntentToast]);

  const removeStepFromIntent = useCallback(async (intentIdx: number, stepIdx: number) => {
    const intent = intents[intentIdx];
    if (!intent || !intent.id) { showIntentToast('Invalid intent', true); return; }
    try {
      let mappingItem: any = null;
      if (intent.mappingData && intent.mappingData.length > 0) {
        for (const mapping of intent.mappingData) {
          const sortOrder = mapping.sortOrder || mapping.SortOrder || mapping.sortorder || 0;
          const mappingStepIdx = sortOrder > 0 ? sortOrder - 1 : 0;
          if (mappingStepIdx === stepIdx) { mappingItem = mapping; break; }
        }
      }
      const params: any = { ids: intent.id };
      if (mappingItem) {
        if (mappingItem.id) params.ids = mappingItem.id;
        if (mappingItem.Id) params.ids = mappingItem.Id;
        if (mappingItem.mappingId) params.ids = mappingItem.mappingId;
        if (mappingItem.MappingId) params.ids = mappingItem.MappingId;
      }
      const response = await DeleteIntentMapping(params);
      if (response.data && response.data.Tag === 1) {
        setIntents((prev: IntentType[]) => {
          const newIntents = [...prev];
          newIntents[intentIdx].steps = newIntents[intentIdx].steps.filter((s: number) => s !== stepIdx);
          if (newIntents[intentIdx].mappingData) {
            newIntents[intentIdx].mappingData = newIntents[intentIdx].mappingData?.filter((mapping: any) => {
              const sortOrder = mapping.sortOrder || mapping.SortOrder || mapping.sortorder || 0;
              const mappingStepIdx = sortOrder > 0 ? sortOrder - 1 : 0;
              return mappingStepIdx !== stepIdx;
            });
          }
          return newIntents;
        });
        showIntentToast('Step removed from intent');
      } else { showIntentToast('Failed to remove step: ' + (response.data?.Message || 'Unknown error'), true); }
    } catch (error) { console.error('Error in removeStepFromIntent:', error); showIntentToast('Failed to remove step', true); }
  }, [intents, showIntentToast]);

  const updateIntentName = useCallback((intentIdx: number, name: string) => {
    setIntents((prev: IntentType[]) => {
      const newIntents = [...prev];
      if (newIntents[intentIdx]) newIntents[intentIdx].name = name;
      return newIntents;
    });
  }, []);

  const numericOrStringId = useCallback((raw: string | number | undefined | null) => {
    if (raw === undefined || raw === null || raw === '') return 0;
    const s = String(raw).trim();
    if (!/^\d+$/.test(s)) return 0;
    const n = Number(s);
    return Number.isSafeInteger(n) ? n : s;
  }, []);

  const buildCreateOrUpdateIntentBody = useCallback((intent: IntentType) => {
    const nowIso = new Date().toISOString();
    return {
      id: numericOrStringId(intent.id),
      token: intent.token ?? '',
      baseCreateTime: intent.baseCreateTime ?? nowIso,
      baseCreatorId: intent.baseCreatorId ?? 0,
      baseVersion: intent.baseVersion ?? 0,
      baseModifyTime: intent.baseModifyTime ?? nowIso,
      baseModifierId: intent.baseModifierId ?? 0,
      baseIsDelete: intent.baseIsDelete ?? 0,
      testcaseId: numericOrStringId(intent.testcaseId ?? testCaseId),
      intentName: (intent.name || '').trim(),
      role: intent.role || '',
    };
  }, [testCaseId, numericOrStringId]);

  const saveIntentMeta = useCallback(async (intentIdx: number) => {
    const intent = intents[intentIdx];
    if (!intent?.id) { message.warning('Intent id is missing'); return; }
    if (!testCaseId) { message.warning('Test case ID is missing'); return; }
    if (!(intent.name || '').trim()) { message.warning('Please enter intent name'); return; }
    setSavingIntentId(intent.id);
    try {
      const body = buildCreateOrUpdateIntentBody(intent);
      const res = await CreateOrUpdateIntent(body);
      if (res?.data?.Tag === 1) {
        message.success('Intent saved');
        const d = res.data.Data as any;
        if (d && typeof d === 'object') {
          setIntents((prev) => {
            const next = [...prev];
            const cur = next[intentIdx];
            if (!cur || cur.id !== intent.id) return prev;
            next[intentIdx] = {
              ...cur,
              name: d.intentName ?? d.IntentName ?? cur.name,
              role: d.role ?? d.Role ?? cur.role,
              token: d.token ?? d.Token ?? cur.token,
              baseCreateTime: d.baseCreateTime ?? d.BaseCreateTime ?? cur.baseCreateTime,
              baseCreatorId: Number(d.baseCreatorId ?? d.BaseCreatorId ?? cur.baseCreatorId ?? 0),
              baseVersion: Number(d.baseVersion ?? d.BaseVersion ?? cur.baseVersion ?? 0),
              baseModifyTime: d.baseModifyTime ?? d.BaseModifyTime ?? cur.baseModifyTime,
              baseModifierId: Number(d.baseModifierId ?? d.BaseModifierId ?? cur.baseModifierId ?? 0),
              baseIsDelete: Number(d.baseIsDelete ?? d.BaseIsDelete ?? cur.baseIsDelete ?? 0),
              testcaseId: d.testcaseId ?? d.TestcaseId ?? cur.testcaseId,
            };
            return next;
          });
        }
      } else { message.error(res?.data?.Message || 'Save failed'); }
    } catch (e: any) { message.error(e?.message || 'Save failed'); }
    finally { setSavingIntentId(null); }
  }, [intents, testCaseId, buildCreateOrUpdateIntentBody]);

  const previewIntent = useCallback((intentIdx: number) => {
    const intent = intents[intentIdx];
    showIntentToast('Preview: ' + intent.name + '\n' + intent.steps.length + ' steps, role: ' + (intent.role || 'none'));
  }, [intents, showIntentToast]);

  const convertToGroupCase = useCallback(async () => {
    const allStepsList = getAllSteps();
    const totalSteps = intents.reduce((sum: number, i: IntentType) => sum + i.steps.length, 0);
    if (!testCaseId) { showIntentToast('Test case ID is required', true); return; }
    if (intents.length === 0) { showIntentToast('At least one intent is required', true); return; }
    if (!environmentId) { showIntentToast('Environment ID is required', true); return; }
    const groupCaseInfo = {
      name: 'Group: ' + (intents[0]?.name?.split('.')[0] || 'Project') + ' Full Workflow',
      intents: intents.map((intent: IntentType, idx: number) => ({
        name: intent.name,
        steps: intent.steps.map((s: number) => allStepsList[s]?.action || ''),
        role: intent.role || 'role_' + idx
      }))
    };
    const apiParams = {
      cases: intents.map((intent: IntentType) => ({
        id: 0, token: '', baseCreateTime: new Date().toISOString(), baseCreatorId: 0, baseVersion: 0,
        baseModifyTime: new Date().toISOString(), baseModifierId: 0, baseIsDelete: 0,
        projectId: getSelectedProject(), libraryId: 0, fileUploadId: 0, testId: testCaseId,
        testName: intent.name,
        testCaseDetail: intent.steps.map((s: number) => allStepsList[s]?.action || '').join('\n'),
        module: detail.Module || '', priority: parseInt(detail.Priority?.toString() || '0') || 0,
        status: '', expectedResult: '', actualResult: '', runResult: 0, runStatus: 0,
        isLockQuery: true, mD5: '', tag: '', testPhase: '', preconditions: '',
        roleId: detail.Role || '', optimizeBatchLogId: 0, casetempId: 0, caseArchiveId: 0,
        requestresolution: '', isAutomation: 0, newCreate: 0
      })),
      environmentId: environmentId,
      suiteId: currentSuiteId || '0'
    };
    try {
      const response = await BatchAddCasesAndCreateGroup(apiParams);
      if (response.data && response.data.Tag === 1) {
        showIntentToast('✅ Group Case created! ' + intents.length + ' intents, ' + totalSteps + ' steps. Check the Library.');
        setGroupInfo(groupCaseInfo);
        setIsViewModalVisible(true);
      } else { showIntentToast('Failed to create Group Case: ' + (response.data?.Message || 'Unknown error'), true); }
    } catch (error) { console.error('Error creating Group Case:', error); showIntentToast('Failed to create Group Case. Please try again.', true); }
  }, [intents, testCaseId, environmentId, currentSuiteId, detail, getAllSteps, getSelectedProject, showIntentToast]);

  const tagChange = useCallback(async (value: any) => {
    const res = await getTestCasePageList({ tag: value, pageIndex: 1, pageSize: 100 });
    let caseListTab = res.data.Data.filter((item: any) => item.Tag && item.TestStepComplete?.length > 0);
    setCaseList(caseListTab);
  }, []);

  const selectCaseId = useCallback((Id: any) => {
    let obj = caseList.find(item => item.Id == Id);
    setSelectTestCase(prev => ({ ...prev, ...obj }));
  }, [caseList]);

  const tagCancel = useCallback(() => { setIsAddKnowledgeTagVisible(false); }, []);

  const tagConfirm = useCallback(() => {
    const updatedSelectTestCase = { ...selectTestCase, TestStepComplete: selectTestCase.TestStepComplete };
    setSelectTestCases(prev => [...prev, updatedSelectTestCase]);
    setIsAddKnowledgeTagVisible(false);
  }, [selectTestCase, setSelectTestCases]);

  const assocaiteCase = useCallback(() => { setIsAddKnowledgeTagVisible(true); tagChange(null); }, [tagChange]);

  const handleConfirmAddIntent = useCallback((intent: any, afterStep: number) => {
    setIsAddIntentModalVisible(false);
    const newStepsToInsert = (intent.steps || []).map((s: any) => ({ action: s.action, expectation: s.expectation || '', parameter: '' }));
    if (newStepsToInsert.length === 0) { message.warning("The selected intent has no steps."); return; }
    setSelectTestCases((prev: any[]) => {
      const newList = [...prev];
      let currentTotalSteps = 0;
      let inserted = false;
      for (let i = 0; i < newList.length; i++) {
        const item = newList[i];
        const steps = item.TestStepComplete || [];
        const itemStepsCount = steps.length;
        if (afterStep >= currentTotalSteps && afterStep <= currentTotalSteps + itemStepsCount) {
          const insertIdx = afterStep - currentTotalSteps;
          const updatedSteps = [...steps];
          updatedSteps.splice(insertIdx, 0, ...newStepsToInsert);
          newList[i] = { ...item, TestStepComplete: updatedSteps };
          inserted = true;
          break;
        }
        currentTotalSteps += itemStepsCount;
      }
      if (!inserted && newList.length > 0) {
        const lastIdx = newList.length - 1;
        const lastSteps = newList[lastIdx].TestStepComplete || [];
        newList[lastIdx] = { ...newList[lastIdx], TestStepComplete: [...lastSteps, ...newStepsToInsert] };
      } else if (!inserted && newList.length === 0) {
        newList.push({ Id: "", Tag: "Intent Steps", TestStepComplete: newStepsToInsert });
      }
      return newList;
    });
    updateIntentStepIndices({ type: 'insert', globalIndex: afterStep + 1, count: newStepsToInsert.length });
    message.success(`Intent "${intent.name}" added successfully.`);
  }, [setSelectTestCases, updateIntentStepIndices]);

  const handleAddIntentClick = useCallback(() => { setIsAddIntentModalVisible(true); }, []);

  const [isAddKnowledgeTagVisible, setIsAddKnowledgeTagVisible] = useState(false);

  const fetchIntents = useCallback(async () => {
    if (!testCaseId) return;
    try {
      const response = await GetAllIntentList({ caseId: testCaseId });
      if (response.data && response.data.Tag === 1) {
        if (response.data.Data && response.data.Data.length > 0) {
          const intentData = response.data.Data;
          const formattedIntents: IntentType[] = intentData.map((item: any) => ({
            id: item.id?.toString() || item.Id?.toString() || item.IntentId?.toString() || item.intentId?.toString() || '',
            name: item.name || item.intentName || item.IntentName || item.Intentname || item.IntentName || '',
            steps: [],
            role: item.role || item.Role || item.roleId || item.RoleId || '',
            token: item.token ?? item.Token ?? '',
            baseCreateTime: item.baseCreateTime ?? item.BaseCreateTime,
            baseCreatorId: Number(item.baseCreatorId ?? item.BaseCreatorId ?? 0),
            baseVersion: Number(item.baseVersion ?? item.BaseVersion ?? 0),
            baseModifyTime: item.baseModifyTime ?? item.BaseModifyTime,
            baseModifierId: Number(item.baseModifierId ?? item.BaseModifierId ?? 0),
            baseIsDelete: Number(item.baseIsDelete ?? item.BaseIsDelete ?? 0),
            testcaseId: item.testcaseId ?? item.TestcaseId ?? item.testCaseId ?? item.TestCaseId,
          }));
          const validIntents = formattedIntents.filter(intent => intent.id);
          for (const intent of validIntents) {
            try {
              const mappingResponse = await GetAllIntentMappingList({ intentId: intent.id });
              if (mappingResponse.data && mappingResponse.data.Tag === 1) {
                const mappingData = mappingResponse.data.Data;
                if (mappingData && mappingData.length > 0) {
                  intent.mappingData = mappingData;
                  const stepIndices: number[] = mappingData
                    .map((mapping: any) => { const sortOrder = mapping.sortOrder || mapping.SortOrder || mapping.sortorder || 0; return sortOrder > 0 ? sortOrder - 1 : 0; })
                    .sort((a: number, b: number) => a - b);
                  intent.steps = stepIndices;
                }
              }
            } catch (error) { console.error(`获取 Intent ${intent.id} 的 mapping 数据失败:`, error); }
          }
          setIntents(validIntents);
          setCurrentIntentView('intent');
        } else { setIntents([]); }
      } else {
        const mockIntents: IntentType[] = [
          { id: '1', name: 'Test Intent 1', steps: [0], role: 'admin' },
          { id: '2', name: 'Test Intent 2', steps: [1], role: 'user' },
          { id: '3', name: 'Test Intent 3', steps: [], role: 'manager' }
        ];
        setIntents(mockIntents);
        setCurrentIntentView('intent');
      }
    } catch (error) {
      console.error('获取 intent 数据失败:', error);
      const mockIntents: IntentType[] = [
        { id: '1', name: 'Test Intent 1', steps: [0], role: 'admin' },
        { id: '2', name: 'Test Intent 2', steps: [1], role: 'user' }
      ];
      setIntents(mockIntents);
      setCurrentIntentView('intent');
    }
  }, [testCaseId]);

  // Phase B: fetch variable contracts from TestCaseVariable table on mount / when
  // testCaseId or currentSuiteId changes. Replaces reading step.parameter/contractType
  // from TSC JSON (which is stripped in Phase B).
  const fetchVariableContracts = useCallback(async () => {
    if (!testCaseId || !currentSuiteId) return;
    try {
      const response = await getTestCaseVariableContracts(testCaseId, currentSuiteId);
      if (response?.data?.Tag === 1) {
        const data = response.data.Data;
        setVariableContracts(Array.isArray(data) ? data : []);
      } else {
        setVariableContracts([]);
      }
    } catch (error) {
      console.error('Phase B: failed to fetch variable contracts:', error);
      setVariableContracts([]);
    }
  }, [testCaseId, currentSuiteId]);

  useEffect(() => {
    if (testCaseId && currentSuiteId) {
      fetchVariableContracts();
    }
  }, [testCaseId, currentSuiteId, fetchVariableContracts]);

  // Phase B: edit via TestCaseVariable API, not TSC mutation.
  // Replaces the inline handleParameterChange in StepEditor that mutated step.parameter.
  const handleVariableParameterChange = useCallback((
    itemIndex: number,
    stepIndex: number,
    stepNo: number,
    newValue: string,
  ) => {
    if (!testCaseId || !currentSuiteId || !stepNo) return;

    // Read old value from variableContracts (source of truth in Phase B)
    const oldContract = variableContracts.find((vc: any) => {
      const vcStepNo = vc.step_no ?? vc.StepNo ?? vc.stepNo;
      return Number(vcStepNo) === Number(stepNo);
    });
    const oldParameter = oldContract?.userVarName ?? oldContract?.UserVarName ?? '';
    const currentContractType = oldContract
      ? normalizeContractType(oldContract.contractType ?? oldContract.ContractType)
      : 1;

    // Optimistic update: update local variableContracts state immediately for responsive UI
    setVariableContracts(prev => {
      const exists = prev.some((vc: any) => {
        const vcStepNo = vc.step_no ?? vc.StepNo ?? vc.stepNo;
        return Number(vcStepNo) === Number(stepNo);
      });
      if (exists) {
        return prev.map((vc: any) => {
          const vcStepNo = vc.step_no ?? vc.StepNo ?? vc.stepNo;
          return Number(vcStepNo) === Number(stepNo)
            ? { ...vc, userVarName: newValue, UserVarName: newValue }
            : vc;
        });
      }
      return [...prev, {
        step_no: stepNo, StepNo: stepNo,
        userVarName: newValue, UserVarName: newValue,
        contractType: currentContractType, ContractType: currentContractType,
      }];
    });

    // Replace {oldParameter} placeholders in action/expectation with {newValue} (UX feature).
    // This mutates step.action/step.expectation (step fields, not variable fields — allowed).
    if (oldParameter && oldParameter !== newValue) {
      setSelectTestCases(prev => {
        const newSelectTestCases = [...prev];
        const targetCase = newSelectTestCases[itemIndex];
        if (targetCase && targetCase.TestStepComplete && targetCase.TestStepComplete[stepIndex]) {
          const newSteps = [...targetCase.TestStepComplete];
          const updatedStep = { ...newSteps[stepIndex] };
          const oldPlaceholder = `{${oldParameter}}`;
          const newPlaceholder = `{${newValue}}`;
          if (updatedStep.action) {
            updatedStep.action = updatedStep.action.split(oldPlaceholder).join(newPlaceholder);
          }
          if (updatedStep.expectation) {
            updatedStep.expectation = updatedStep.expectation.split(oldPlaceholder).join(newPlaceholder);
          }
          if (updatedStep.originalValue && updatedStep.originalValue === oldPlaceholder) {
            updatedStep.originalValue = newPlaceholder;
          }
          newSteps[stepIndex] = updatedStep;
          newSelectTestCases[itemIndex] = { ...targetCase, TestStepComplete: newSteps };
        }
        return newSelectTestCases;
      });
    }

    // Persist via TestCaseVariable API (fire-and-forget with revert on failure)
    updateTestCaseVariableContract({
      TestCaseId: testCaseId,
      SuiteId: currentSuiteId,
      step_no: stepNo,
      UserVarName: newValue,
      ContractType: currentContractType,
    }).catch((e: any) => {
      const errMsg = e?.response?.data?.Message || e?.message || 'Failed to save variable';
      message.error(errMsg);
      // Revert optimistic update
      setVariableContracts(prev => prev.map((vc: any) => {
        const vcStepNo = vc.step_no ?? vc.StepNo ?? vc.stepNo;
        return Number(vcStepNo) === Number(stepNo)
          ? { ...vc, userVarName: oldParameter, UserVarName: oldParameter }
          : vc;
      }));
    });
  }, [testCaseId, currentSuiteId, variableContracts, setSelectTestCases]);

  // Phase B: edit via TestCaseVariable API, not TSC mutation.
  // Replaces the inline handleContractTypeChange in StepEditor that mutated step.contractType.
  const handleVariableContractTypeChange = useCallback((
    _itemIndex: number,
    _stepIndex: number,
    stepNo: number,
    newValue: string,
  ) => {
    if (!testCaseId || !currentSuiteId || !stepNo) return;

    const nextContractType = normalizeContractType(newValue);
    const oldContract = variableContracts.find((vc: any) => {
      const vcStepNo = vc.step_no ?? vc.StepNo ?? vc.stepNo;
      return Number(vcStepNo) === Number(stepNo);
    });
    const currentUserVarName = oldContract?.userVarName ?? oldContract?.UserVarName ?? '';
    const prevContractType = oldContract
      ? normalizeContractType(oldContract.contractType ?? oldContract.ContractType)
      : 0;

    // Optimistic update
    setVariableContracts(prev => {
      const exists = prev.some((vc: any) => {
        const vcStepNo = vc.step_no ?? vc.StepNo ?? vc.stepNo;
        return Number(vcStepNo) === Number(stepNo);
      });
      if (exists) {
        return prev.map((vc: any) => {
          const vcStepNo = vc.step_no ?? vc.StepNo ?? vc.stepNo;
          return Number(vcStepNo) === Number(stepNo)
            ? { ...vc, contractType: nextContractType, ContractType: nextContractType }
            : vc;
        });
      }
      return [...prev, {
        step_no: stepNo, StepNo: stepNo,
        userVarName: currentUserVarName, UserVarName: currentUserVarName,
        contractType: nextContractType, ContractType: nextContractType,
      }];
    });

    // Persist via TestCaseVariable API
    updateTestCaseVariableContract({
      TestCaseId: testCaseId,
      SuiteId: currentSuiteId,
      step_no: stepNo,
      UserVarName: currentUserVarName,
      ContractType: nextContractType,
    }).catch((e: any) => {
      const errMsg = e?.response?.data?.Message || e?.message || 'Failed to save contract type';
      message.error(errMsg);
      // Revert optimistic update
      setVariableContracts(prev => prev.map((vc: any) => {
        const vcStepNo = vc.step_no ?? vc.StepNo ?? vc.stepNo;
        return Number(vcStepNo) === Number(stepNo)
          ? { ...vc, contractType: prevContractType, ContractType: prevContractType }
          : vc;
      }));
    });
  }, [testCaseId, currentSuiteId, variableContracts]);

  const resetStepEditorState = useCallback(() => {
    setSelectedStepIndices(new Set());
    setIntents([]);
    setCurrentIntentView('detail');
    setStepsToAdd(new Set());
    setCurrentIntentIdx(-1);
    setDraggedItem(null);
    setEditingStep(null);
    setEditingValue('');
    setIsJustStartedEditing(false);
    setVariableContracts([]);
  }, []);

  return {
    draggedItem, editingStep, editingValue, isJustStartedEditing,
    addStepTarget, newStepAction, newStepExpectation, stepValidationError,
    isAddStepModalVisible, isTestCaseModalVisible,
    maximizeStepModal, maximizeStepValue,
    selectedStepIndices, intents, currentIntentView,
    isGroupModalVisible, isViewModalVisible, isAddStepsModalVisible,
    groupInfo, intentName, selectedStepsArray, currentIntentIdx,
    stepsToAdd, selectedRole, isAddIntentModalVisible, savingIntentId,
    caseList, selectTestCase, isAddKnowledgeTagVisible,
    setNewStepAction, setNewStepExpectation, setStepValidationError,
    setMaximizeStepValue, setMaximizeStepModal,
    setSelectedStepIndices, setIntents, setCurrentIntentView,
    setIsGroupModalVisible, setIsViewModalVisible, setIsAddStepsModalVisible,
    setIntentName, setSelectedRole, setIsAddIntentModalVisible,
    setSelectTestCase, setIsAddKnowledgeTagVisible, setIsAddStepModalVisible,
    handleDragStart, handleDragOver, handleDrop,
    deleteStep, handleStartEdit, handleSaveEdit, handleCancelEdit,
    handleEditInputChange, handleEditKeyDown,
    handleAddStepClick, handleAddStepModalClose, handleAddStepConfirm,
    handleCaseStepMoreClick, handleTestCaseModalClose,
    handleAddRecordedSteps,
    getAllSteps, showIntentToast, isStepAlreadyAdded, areStepsConsecutive,
    groupSelectedSteps, handleCreateIntent,
    openAddStepsModal, handleStepSelect, handleAddSteps,
    addIntent, deleteIntent, removeStepFromIntent,
    updateIntentName, saveIntentMeta, previewIntent,
    convertToGroupCase, tagChange, selectCaseId, tagCancel, tagConfirm,
    assocaiteCase, handleConfirmAddIntent, handleAddIntentClick,
    fetchIntents, resetStepEditorState,
    normalizeContractType, contractTypeToLabel,
    // Phase B: TestCaseVariable API integration
    variableContracts, fetchVariableContracts,
    handleVariableParameterChange, handleVariableContractTypeChange,
  };
}
