import React from 'react';
import { Button, Divider, Input, Radio, Select, Segmented, Tooltip } from 'antd';
import {
  DeleteOutlined, AppstoreOutlined, PlusOutlined,
  SaveOutlined, CheckCircleOutlined, UnlockOutlined,
} from '@ant-design/icons';
import linkIcon from '@/assets/icon/link.png';
import moreIcon from '@/assets/icon/more.png';
import closeIcon from '@/assets/icon/close.png';
import setpsIconL from '@/assets/icon/Detail-stepsL.png';
import setpsIconH from '@/assets/icon/Detail-stepsH.png';
import intentIconL from '@/assets/icon/Intent-ViewL.png';
import intentIconH from '@/assets/icon/Intent-ViewH.png';
import type { IntentType } from './useStepEditor';
import { normalizeContractType, contractTypeToLabel } from './useStepEditor';
import IntentView from './IntentView';
import StepModals from './StepModals';
import { RunResultsPanel } from './RunResultsPanel';
import type { TestResult, PreprocessInfo } from '@/types/suite';


const { TextArea } = Input;

interface StepEditorProps {
  selectTestCases: any[];
  detail: any;
  testCaseId: string | undefined;
  currentView: 'edit' | 'run';
  draggedItem: { itemIndex: number; stepIndex: number } | null;
  editingStep: { itemIndex: number; stepIndex: number; field: 'action' | 'expectation' | 'parameter' } | null;
  editingValue: string;
  addStepTarget: { itemIndex: number; stepIndex: number } | null;
  newStepAction: string;
  newStepExpectation: string;
  stepValidationError: string;
  isAddStepModalVisible: boolean;
  isTestCaseModalVisible: boolean;
  maximizeStepModal: { itemIndex: number; stepIndex: number; field: 'action' | 'expectation' } | null;
  maximizeStepValue: string;
  selectedStepIndices: Set<number>;
  intents: IntentType[];
  currentIntentView: 'detail' | 'intent';
  isGroupModalVisible: boolean;
  isViewModalVisible: boolean;
  isAddStepsModalVisible: boolean;
  groupInfo: any;
  intentName: string;
  selectedStepsArray: number[];
  currentIntentIdx: number;
  stepsToAdd: Set<number>;
  selectedRole: string;
  isAddIntentModalVisible: boolean;
  savingIntentId: string | null;
  caseList: any[];
  selectTestCase: any;
  isAddKnowledgeTagVisible: boolean;
  accountList: any[];
  isStepLocked: (stepNo: number) => boolean;
  handleUnlockStep: (stepNo: number) => Promise<void>;
  setNewStepAction: (v: string) => void;
  setNewStepExpectation: (v: string) => void;
  setStepValidationError: (v: string) => void;
  setMaximizeStepValue: (v: string) => void;
  setMaximizeStepModal: (v: { itemIndex: number; stepIndex: number; field: 'action' | 'expectation' } | null) => void;
  setSelectedStepIndices: React.Dispatch<React.SetStateAction<Set<number>>>;
  setIntents: React.Dispatch<React.SetStateAction<IntentType[]>>;
  setCurrentIntentView: (v: 'detail' | 'intent') => void;
  setIsGroupModalVisible: (v: boolean) => void;
  setIsViewModalVisible: (v: boolean) => void;
  setIsAddStepsModalVisible: (v: boolean) => void;
  setIntentName: (v: string) => void;
  setSelectedRole: (v: string) => void;
  setIsAddIntentModalVisible: (v: boolean) => void;
  setSelectTestCase: (v: any) => void;
  setIsAddKnowledgeTagVisible: (v: boolean) => void;
  setIsAddStepModalVisible: (v: boolean) => void;
  handleDragStart: (itemIndex: number, stepIndex: number) => void;
  handleDragOver: (e: React.DragEvent<HTMLDivElement>) => void;
  handleDrop: (targetItemIndex: number, targetStepIndex: number) => void;
  deleteStep: (index: number, stepIndex: number) => void;
  handleStartEdit: (itemIndex: number, stepIndex: number, field: 'action' | 'expectation' | 'parameter', currentValue: string) => void;
  handleSaveEdit: () => void;
  handleCancelEdit: () => void;
  handleEditInputChange: (e: React.ChangeEvent<HTMLTextAreaElement>) => void;
  handleEditKeyDown: (e: React.KeyboardEvent<HTMLTextAreaElement>) => void;
  handleAddStepClick: (itemIndex: number, stepIndex: number) => void;
  handleAddStepModalClose: () => void;
  handleAddStepConfirm: () => void;
  handleCaseStepMoreClick: () => void;
  handleTestCaseModalClose: () => void;
  getAllSteps: () => any[];
  isStepAlreadyAdded: (stepIdx: number) => boolean;
  groupSelectedSteps: () => void;
  handleCreateIntent: () => void;
  openAddStepsModal: (intentIdx: number) => void;
  handleStepSelect: (stepIdx: number) => void;
  handleAddSteps: () => void;
  addIntent: () => void;
  deleteIntent: (intentIdx: number) => void;
  removeStepFromIntent: (intentIdx: number, stepIdx: number) => void;
  updateIntentName: (intentIdx: number, name: string) => void;
  saveIntentMeta: (intentIdx: number) => void;
  previewIntent: (intentIdx: number) => void;
  convertToGroupCase: () => void;
  tagChange: (value: any) => void;
  selectCaseId: (Id: any) => void;
  tagCancel: () => void;
  tagConfirm: () => void;
  assocaiteCase: () => void;
  handleConfirmAddIntent: (intent: any, afterStep: number) => void;
  handleAddIntentClick: () => void;
  setSelectTestCases: React.Dispatch<React.SetStateAction<any[]>>;
  setCurrentView: (v: 'edit' | 'run') => void;
  onOpenDebugInfo?: () => void;
  onViewTrace?: () => void;
  autoStepLock: boolean;
  stepLockStatus?: { LockedStepCount: number; TotalStepCount: number };
  isLockQuery: boolean;
  isRunActionLocked: boolean;
  hasRunData: boolean;
  aiAndUserMessage: TestResult;
  totalSteps: number;
  currentStep: number | null;
  completedSteps: number;
  stepRefs: React.MutableRefObject<(HTMLDivElement | null)[]>;
  setSelectedMcpToolId: (v: string) => void;
  setIsMCPToolsModalVisible: (v: boolean) => void;
  downLoadScript: () => void;
  setMediaMode: (v: 'screenshot' | 'video') => void;
  setCurrentVideoUrl: (v: string) => void;
  mediaSource: { ScreenShortList: string[]; VideoUrl: string };
  runPhase: 'idle' | 'saving' | 'preprocessing' | 'submitting' | 'waiting';
  runMode: 'standard' | 'fromStart' | null;
  preprocessInfo: PreprocessInfo | null;
  testStepComplete?: { action: string; expectation: string; step_no: number; parameter?: string }[];
  writeBackStatus: { IsWriteBackCompleted: boolean; HasArchive: boolean; ArchiveId: number } | null;
  runSourceLabel?: string | null;
  runSourceColor?: string;
  saveTestCaseSteps?: () => Promise<any>;
  /** Click a step row in run results → jump the left Carousel to that step's screenshot. */
  onStepClick?: (stepNo: number) => void;
  /** Unified per-step screenshot mapping (spec step-driven-page-design). */
  stepScreenshots?: Array<{ stepNo: number; urls: string[] }>;
  // Phase B: TestCaseVariable API integration — variable contracts live in a
  // separate table, not TSC JSON. variableContracts is the fetched data;
  // handleVariableParameterChange / handleVariableContractTypeChange call the
  // TestCaseVariable API (not TSC mutation).
  variableContracts?: any[];
  handleVariableParameterChange?: (itemIndex: number, stepIndex: number, stepNo: number, newValue: string) => void;
  handleVariableContractTypeChange?: (itemIndex: number, stepIndex: number, stepNo: number, newValue: string) => void;
}

export const StepEditor: React.FC<StepEditorProps> = ({
  selectTestCases, detail, testCaseId: _testCaseId, currentView,
  draggedItem, editingStep, editingValue,
  addStepTarget: _addStepTarget, newStepAction, newStepExpectation, stepValidationError,
  isAddStepModalVisible, isTestCaseModalVisible,
  maximizeStepModal, maximizeStepValue,
  selectedStepIndices, intents, currentIntentView,
  isGroupModalVisible, isViewModalVisible, isAddStepsModalVisible,
  groupInfo, intentName, selectedStepsArray, currentIntentIdx: _currentIntentIdx,
  stepsToAdd, selectedRole, isAddIntentModalVisible, savingIntentId,
  caseList, selectTestCase, isAddKnowledgeTagVisible, accountList,
  isStepLocked, handleUnlockStep,
  setNewStepAction, setNewStepExpectation, setStepValidationError,
  setMaximizeStepValue, setMaximizeStepModal,
  setSelectedStepIndices, setIntents, setCurrentIntentView,
  setIsGroupModalVisible, setIsViewModalVisible, setIsAddStepsModalVisible,
  setIntentName, setSelectedRole, setIsAddIntentModalVisible,
  setSelectTestCase: _setSelectTestCase, setIsAddKnowledgeTagVisible: _setIsAddKnowledgeTagVisible, setIsAddStepModalVisible: _setIsAddStepModalVisible,
  handleDragStart, handleDragOver, handleDrop,
  deleteStep, handleStartEdit, handleSaveEdit, handleCancelEdit: _handleCancelEdit,
  handleEditInputChange, handleEditKeyDown,
  handleAddStepClick, handleAddStepModalClose, handleAddStepConfirm,
  handleCaseStepMoreClick, handleTestCaseModalClose,
  getAllSteps, isStepAlreadyAdded, groupSelectedSteps, handleCreateIntent,
  openAddStepsModal, handleStepSelect, handleAddSteps,
  addIntent, deleteIntent, removeStepFromIntent,
  updateIntentName, saveIntentMeta, previewIntent, convertToGroupCase,
  tagChange, selectCaseId, tagCancel, tagConfirm, assocaiteCase,
  handleConfirmAddIntent, handleAddIntentClick,
  setSelectTestCases,
  setCurrentView,
  onOpenDebugInfo,
  onViewTrace,
  autoStepLock,
  stepLockStatus,
  isLockQuery,
  isRunActionLocked, hasRunData, aiAndUserMessage, totalSteps,
  currentStep, completedSteps, stepRefs,
  setSelectedMcpToolId, setIsMCPToolsModalVisible, downLoadScript,
  setMediaMode, setCurrentVideoUrl, mediaSource,
  runPhase, runMode, preprocessInfo,
  testStepComplete,
  writeBackStatus,
  runSourceLabel,
  runSourceColor,
  saveTestCaseSteps,
  onStepClick,
  stepScreenshots,
  // Phase B: TestCaseVariable API integration
  variableContracts,
  handleVariableParameterChange,
  handleVariableContractTypeChange,
}) => {
  return (
    <>
      <div style={{ display: 'flex', alignItems: 'center', padding: '8px 12px', borderBottom: '1px solid #f0f0f0' }}>
        <Segmented
          value={currentView}
          onChange={(value) => setCurrentView(value as 'edit' | 'run')}
          options={[
            { label: '✏️ Edit View', value: 'edit' },
            { label: '▶️ Run View', value: 'run' },
          ]}
        />
      </div>
      <div className="timeline-result" style={{ transition: 'min-height 0.2s ease' }}>
        {currentView === 'run' && (
          <RunResultsPanel
          currentView={currentView}
          isRunActionLocked={isRunActionLocked}
          hasRunData={hasRunData}
          aiAndUserMessage={aiAndUserMessage}
          totalSteps={totalSteps}
          currentStep={currentStep}
          completedSteps={completedSteps}
          isStepLocked={isStepLocked}
          stepRefs={stepRefs}
          detail={detail}
          autoStepLock={autoStepLock}
          setSelectedMcpToolId={setSelectedMcpToolId}
          setIsMCPToolsModalVisible={setIsMCPToolsModalVisible}
          downLoadScript={downLoadScript}
          setMediaMode={setMediaMode}
          setCurrentVideoUrl={setCurrentVideoUrl}
          mediaSource={mediaSource}
          onOpenDebugInfo={onOpenDebugInfo}
          onViewTrace={onViewTrace}
          stepLockStatus={stepLockStatus}
          isLockQuery={isLockQuery}
          runPhase={runPhase}
          runMode={runMode}
            preprocessInfo={preprocessInfo}
            testStepComplete={testStepComplete}
            writeBackStatus={writeBackStatus}
            runSourceLabel={runSourceLabel}
            runSourceColor={runSourceColor}
            onStepClick={onStepClick}
            stepScreenshots={stepScreenshots}
          />
      )}
      {currentView === 'edit' && (
        <div className="intent-toolbar" style={{ background: '#e6f7ff', borderBottom: '1px solid #91d5ff', fontWeight: 600, fontSize: '14px', color: '#1890ff' }}>
          Standardization Test Case
          <Divider type="vertical" style={{ height: '24px', margin: '0 4px' }} />
          <div className="intent-view-switch" role="tablist" style={{ borderRadius: '8px' }}>
            <Tooltip title="Detail steps" placement="bottom">
              <button type="button" className={`intent-view-switch__btn ${currentIntentView === 'detail' ? 'is-active' : ''}`} onClick={() => setCurrentIntentView('detail')} style={{ width: '38px', height: '28px', borderRadius: 0 }}>
                <img className="intent-view-switch__icon" src={currentIntentView === 'detail' ? setpsIconL : setpsIconH} alt="" style={{ width: '16px', height: '16px', flex: '0 0 16px' }} />
              </button>
            </Tooltip>
            <Tooltip title="Intent view" placement="bottom">
              <button type="button" className={`intent-view-switch__btn ${currentIntentView === 'intent' ? 'is-active' : ''}`} onClick={() => setCurrentIntentView('intent')} style={{ width: '38px', height: '28px', borderRadius: 0 }}>
                <img className="intent-view-switch__icon" src={currentIntentView === 'intent' ? intentIconL : intentIconH} alt="" style={{ width: '16px', height: '16px', flex: '0 0 16px' }} />
              </button>
            </Tooltip>
          </div>
          <Button type="link" size="small" onClick={groupSelectedSteps} disabled={selectedStepIndices.size === 0} icon={<AppstoreOutlined />}>Convert to Intent</Button>
          <Button type="link" size="small" onClick={convertToGroupCase} icon={<SaveOutlined />}>Convert Intent to Case</Button>
        </div>
      )}
      {currentView === 'edit' && currentIntentView === 'detail' && (
        <>
          <div className="case-header">
            <div className="case-header-step">Test Step</div>
            <div className="case-header-expectation">Expectation</div>
            <div className="case-header-parameter">User Variable Name</div>
          </div>
          {selectTestCases?.length > 0 ? selectTestCases.map(((item: any, itemIndex: number) => (
            <div className="case-step-content" key={itemIndex} style={item.Id ? { border: '1px solid #D8D8D8' } : { border: 'none' }}>
              {item.Tag && <div className='case-step-title'><span className='ref-tag'>Ref</span> {item.Tag}</div>}
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div className='case-step-subTitle'>{item.Id ? 'Test Steps' : 'The following are the standardized test cases.'}</div>
                {!item.Id && (
                  <div className="case-step-header-actions">
                    <div className='case-step-more' onClick={handleCaseStepMoreClick}>
                      <img src={moreIcon} alt="" style={{ width: '16px', height: '16px' }} />
                    </div>
                  </div>
                )}
              </div>
              <div className='case-step-complete'>
                {(item?.TestStepComplete || []).map((step: any, idx: number) => {
                  const globalIndex = selectTestCases.slice(0, itemIndex).reduce((acc: number, testCase: any) => acc + (testCase.TestStepComplete?.length || 0), 0) + idx + 1;
                  const globalStepIdx = selectTestCases.slice(0, itemIndex).reduce((acc: number, testCase: any) => acc + (testCase.TestStepComplete?.length || 0), 0) + idx;
                  const isSelected = selectedStepIndices.has(globalStepIdx);
                  const isGrouped = intents.some((i: IntentType) => i.steps.includes(globalStepIdx));
                  // Spec §11.7: recorded draft NL shows in light-gray until the user edits it.
                  // isDraftAction = step has a screenshot (recorded) and has not been edited yet.
                  const isDraftAction = !!step.screenshotUrl && !step.isEdited;
                  // Phase B: edit via TestCaseVariable API, not TSC mutation.
                  // Look up the variable contract for this step from the fetched
                  // TestCaseVariable data (keyed by step_no). Display values come
                  // from this lookup, not from step.parameter/step.contractType.
                  const stepNo = step.step_no;
                  const stepVariableContract = variableContracts?.find((vc: any) => {
                    const vcStepNo = vc.step_no ?? vc.StepNo ?? vc.stepNo;
                    return Number(vcStepNo) === Number(stepNo);
                  });
                  const parameterValue = stepVariableContract?.userVarName ?? stepVariableContract?.UserVarName ?? '';
                  const contractTypeValue = stepVariableContract
                    ? normalizeContractType(stepVariableContract.contractType ?? stepVariableContract.ContractType)
                    : 0;
                  const handleParameterBlur = async () => {
                    if (saveTestCaseSteps) {
                      try { await saveTestCaseSteps(); } catch (e) { console.error('Failed to save parameter:', e); }
                    }
                  };
                  return (
                    <div
                      className={`case-step ${draggedItem?.itemIndex === itemIndex && draggedItem?.stepIndex === idx ? 'dragging' : ''} ${isSelected ? 'selected' : ''} ${isGrouped ? 'bg-green-50' : ''}`}
                      draggable
                      onDragStart={() => handleDragStart(itemIndex, idx)}
                      onDragOver={handleDragOver}
                      onDrop={() => handleDrop(itemIndex, idx)}
                      key={idx}
                      onClick={(e) => {
                        e.stopPropagation();
                        const newSelected = new Set(selectedStepIndices);
                        const wasSelected = newSelected.has(globalStepIdx);
                        if (wasSelected) {
                          newSelected.delete(globalStepIdx);
                        } else {
                          newSelected.add(globalStepIdx);
                          // Step-driven linkage (spec step-driven-page-design):
                          // always notify parent so it can jump the left
                          // Carousel via getStepScreenshotIndex. Steps with no
                          // screenshot are handled gracefully (no jump, no error).
                          if (onStepClick) {
                            onStepClick(globalIndex);
                          }
                        }
                        setSelectedStepIndices(newSelected);
                      }}
                      style={{ cursor: 'pointer' }}
                    >
                      <div className='case-step-operate'>
                        <div className='drag-handle'>⋮⋮</div>
                        <input className="case-step-checkbox" type="checkbox" checked={isSelected}
                          onChange={(e) => { e.stopPropagation(); const newSelected = new Set(selectedStepIndices); if (e.target.checked) { newSelected.add(globalStepIdx); } else { newSelected.delete(globalStepIdx); } setSelectedStepIndices(newSelected); }}
                        />
                      </div>
                      <div className='case-step-no'>
                        {globalIndex}
                        {step.isRecorded && (
                          <Tooltip title="Recorded step. Edit or save to dismiss.">
                            <span style={{
                              display: 'inline-block',
                              marginLeft: '4px',
                              padding: '0 4px',
                              fontSize: '9px',
                              lineHeight: '14px',
                              height: '14px',
                              borderRadius: '2px',
                              background: '#fa8c16',
                              color: '#fff',
                              verticalAlign: 'middle',
                              fontWeight: 600,
                            }}>REC</span>
                          </Tooltip>
                        )}
                        {isStepLocked(globalIndex) && (
                          <Tooltip title={`Step ${globalIndex} is locked. Click to unlock.`}>
                            <UnlockOutlined style={{ fontSize: '14px', color: '#faad14', marginLeft: '4px', cursor: 'pointer', padding: '2px' }}
                              onClick={(e) => { e.stopPropagation(); handleUnlockStep(globalIndex); }}
                            />
                          </Tooltip>
                        )}
                      </div>
                      {editingStep && editingStep.itemIndex === itemIndex && editingStep.stepIndex === idx && editingStep.field === 'action' ? (
                        <TextArea className="case-step-action-input" value={editingValue} onChange={handleEditInputChange} onKeyDown={handleEditKeyDown} onBlur={handleSaveEdit} autoFocus autoSize={{ minRows: 3, maxRows: 5 }} />
                      ) : (
                        // Spec §11.7: recorded draft NL shows in light-gray (#999) until edited;
                        // user-edited NL shows in normal black (#262626). Hovering a draft shows a
                        // tooltip telling the user the action verb is fixed and only intent nouns
                        // (business name / value / description) should be edited.
                        isDraftAction ? (
                          <Tooltip title="Action verb is fixed. Edit only intent nouns (business name / value / description)." placement="top">
                            <div className="case-step-action" onClick={(e) => { e.stopPropagation(); handleStartEdit(itemIndex, idx, 'action', step.action); }} style={{ cursor: 'pointer', color: '#999' }}>{step.action}</div>
                          </Tooltip>
                        ) : (
                          <div className="case-step-action" title={step.action} onClick={(e) => { e.stopPropagation(); handleStartEdit(itemIndex, idx, 'action', step.action); }} style={{ cursor: 'pointer', color: '#262626' }}>{step.action}</div>
                        )
                      )}
                      {isGrouped && <span style={{ color: '#52c41a', fontSize: '12px', marginLeft: '8px' }}><CheckCircleOutlined /> grouped</span>}
                      {editingStep && editingStep.itemIndex === itemIndex && editingStep.stepIndex === idx && editingStep.field === 'expectation' ? (
                        <TextArea className="case-step-expect-input" value={editingValue} onChange={handleEditInputChange} onKeyDown={handleEditKeyDown} onBlur={handleSaveEdit} autoFocus autoSize={{ minRows: 3, maxRows: 5 }} />
                      ) : (
                        <div className="case-step-expect" title={step.expectation} onClick={(e) => { e.stopPropagation(); handleStartEdit(itemIndex, idx, 'expectation', step.expectation); }} style={{ cursor: 'pointer' }}>{step.expectation}</div>
                      )}
                      <div style={{ flex: 1, minWidth: '375px', margin: '0 8px' }}>
                        <div style={{ display: 'flex', alignItems: 'center' }}>
                          <Select style={{ width: 60, marginRight: '8px' }} value={contractTypeToLabel(contractTypeValue)}
                            options={[{ value: 'In', label: 'In' }, { value: 'Out', label: 'Out' }]}
                            disabled={!parameterValue || parameterValue.trim() === ''}
                            onClick={(e) => e.stopPropagation()} onMouseDown={(e) => e.stopPropagation()}
                            onChange={(v) => handleVariableContractTypeChange?.(itemIndex, idx, step.step_no, v)}
                          />
                          <Input className="case-step-parameter-input" placeholder="Enter variable name" value={parameterValue}
                            onChange={(e) => handleVariableParameterChange?.(itemIndex, idx, step.step_no, e.target.value)} onBlur={handleParameterBlur} style={{ flex: 1 }}
                            onClick={(e) => e.stopPropagation()} onMouseDown={(e) => e.stopPropagation()} onFocus={(e) => e.stopPropagation()}
                          />
                        </div>
                      </div>
                      <div className="step-row-icon-actions">
                        <button type="button" className="circle-icon-btn" aria-label="Add step"
                          onClick={(e) => { e.stopPropagation(); handleAddStepClick(itemIndex, idx); }}
                        ><PlusOutlined /></button>
                        <button type="button" className="circle-icon-btn" aria-label="Delete step"
                          disabled={isLockQuery}
                          title={isLockQuery ? 'Unlock the case first to delete steps' : 'Delete step'}
                          onClick={(e) => { e.stopPropagation(); deleteStep(itemIndex, idx); }}
                        ><DeleteOutlined /></button>
                      </div>
                    </div>
                  );
                })}
              </div>
              {!item.Id && (
                <div className='step-btns' style={{ margin: '10px' }}>
                  <Button shape="round" icon={<img src={linkIcon} alt="link" style={{ width: 13, height: 13 }} />} onClick={handleAddIntentClick}>Add Intent</Button>
                </div>
              )}
            </div>
          ))) : (
            <div className='step-btns' style={{ margin: '10px' }}>
              <Button shape="round" icon={<img src={linkIcon} alt="link" style={{ width: 13, height: 13 }} />} onClick={() => assocaiteCase()}>Associate BVT case</Button>
            </div>
          )}
        </>
      )}
      {currentView === 'edit' && currentIntentView === 'intent' && (
        <IntentView
          intents={intents}
          accountList={accountList}
          savingIntentId={savingIntentId}
          getAllSteps={getAllSteps}
          addIntent={addIntent}
          deleteIntent={deleteIntent}
          removeStepFromIntent={removeStepFromIntent}
          updateIntentName={updateIntentName}
          saveIntentMeta={saveIntentMeta}
          previewIntent={previewIntent}
          openAddStepsModal={openAddStepsModal}
          setIntents={setIntents}
        />
      )}

      {isAddKnowledgeTagVisible && (
        <div className='tagKnowledgeDrawer'>
          <div className='tagKnowledgeTitle'>Add knowledge tag</div>
          <div className='tagKnowledgeSearch'>
            <Input size="large" placeholder="Search knowledge tag of BVT case" onChange={(e) => tagChange(e.target.value)} />
          </div>
          <div className="tagKnowledgeBody">
            <div className='tagKnowledgeLeft'>
              <Radio.Group value={selectTestCase.Id} onChange={(e) => selectCaseId(e.target.value)} defaultValue={caseList.length > 0 ? caseList[0].Id : undefined}>
                {caseList.map((item: any) => (<Radio key={item.Id} value={item.Id}>{item.Tag}</Radio>))}
              </Radio.Group>
            </div>
            <div className='tagKnowledgeRight'>
              <div className="testSteps">Test Steps:</div>
              <div className='testStepsContent'>
                {selectTestCase.TestStepComplete?.map((item: any, index: number) => (
                  <div key={index} className='stepItem'><div className='stepNo'>{index + 1}.</div><div className='action'>{item.action}</div></div>
                ))}
              </div>
            </div>
          </div>
          <div className="tagKnowledgeFooter">
            <div className="tagCancel" onClick={tagCancel}>Cancel</div>
            <div className="tagComfirm" onClick={tagConfirm}>Comfirm</div>
          </div>
        </div>
      )}

      {isTestCaseModalVisible && (
        <>
          <div className='testCaseModalOverlay' onClick={handleTestCaseModalClose}></div>
          <div className='testCaseModalDrawer'>
            <div className='testCaseModalTitle'>Test Case Details<img src={closeIcon} alt="close" className='testCaseModalClose' onClick={handleTestCaseModalClose} /></div>
            <div className="testCaseModalBody">
              <div className="case-header"><div className="case-header-step">Test Step</div><div className="case-header-expectation" style={{ paddingLeft: '450px' }}>Expectation</div></div>
              <div className='testCaseModalContent'>
                {selectTestCases?.length > 0 ? selectTestCases.map(((item: any, itemIndex: number) => (
                  <div className="case-step-content" key={itemIndex} style={item.Id ? { border: '1px solid #D8D8D8' } : { border: 'none' }}>
                    {item.Tag && <div className='case-step-title'>{item.Tag}</div>}
                    <div className='case-step-subTitle'>{item.Id ? 'Test Steps' : 'The following are the standardized test cases.'}</div>
                    <div className='case-step-complete'>
                      {(item?.TestStepComplete || []).map((step: any, idx: number) => {
                        const globalIndex = selectTestCases.slice(0, itemIndex).reduce((acc: number, testCase: any) => acc + (testCase.TestStepComplete?.length || 0), 0) + idx + 1;
                        return (
                          <div className={`case-step ${draggedItem?.itemIndex === itemIndex && draggedItem?.stepIndex === idx ? 'dragging' : ''}`} draggable
                            onDragStart={() => handleDragStart(itemIndex, idx)} onDragOver={handleDragOver} onDrop={() => handleDrop(itemIndex, idx)} key={idx}>
                            <div className='case-step-operate'><div className='drag-handle'>⋮⋮</div></div>
                            <div className='case-step-no'>{globalIndex}</div>
                            {editingStep && editingStep.itemIndex === itemIndex && editingStep.stepIndex === idx && editingStep.field === 'action' ? (
                              <TextArea className="case-step-action-input" value={editingValue} onChange={handleEditInputChange} onKeyDown={handleEditKeyDown} onBlur={handleSaveEdit} autoFocus autoSize={{ minRows: 3, maxRows: 5 }} />
                            ) : (<div className="case-step-action" title={isLockQuery ? 'Unlock the case first to edit steps' : step.action} onClick={() => !isLockQuery && handleStartEdit(itemIndex, idx, 'action', step.action)} style={{ cursor: isLockQuery ? 'not-allowed' : 'pointer' }}>{step.action}</div>)}
                            {editingStep && editingStep.itemIndex === itemIndex && editingStep.stepIndex === idx && editingStep.field === 'expectation' ? (
                              <TextArea className="case-step-expect-input" value={editingValue} onChange={handleEditInputChange} onKeyDown={handleEditKeyDown} onBlur={handleSaveEdit} autoFocus autoSize={{ minRows: 3, maxRows: 5 }} />
                            ) : (<div className="case-step-expect" title={isLockQuery ? 'Unlock the case first to edit steps' : step.expectation} onClick={() => !isLockQuery && handleStartEdit(itemIndex, idx, 'expectation', step.expectation)} style={{ cursor: isLockQuery ? 'not-allowed' : 'pointer' }}>{step.expectation}</div>)}
                            <button type="button" className="circle-icon-btn" aria-label="Delete step"
                              disabled={isLockQuery}
                              title={isLockQuery ? 'Unlock the case first to delete steps' : 'Delete step'}
                              onClick={() => deleteStep(itemIndex, idx)}
                            ><DeleteOutlined /></button>
                          </div>
                        );
                      })}
                    </div>
                    {!item.Id && (
                      <div className='step-btns' style={{ margin: '10px' }}>
                        <Button shape="round" icon={<img src={linkIcon} alt="link" style={{ width: 13, height: 13 }} />} onClick={() => assocaiteCase()}>Associate BVT case</Button>
                      </div>
                    )}
                  </div>
                ))) : (
                  <div className='step-btns' style={{ margin: '10px' }}>
                    <Button shape="round" icon={<img src={linkIcon} alt="link" style={{ width: 13, height: 13 }} />} onClick={() => assocaiteCase()}>Associate BVT case</Button>
                  </div>
                )}
              </div>
            </div>
          </div>
        </>
      )}
      </div>

      <StepModals
        isAddStepModalVisible={isAddStepModalVisible}
        handleAddStepModalClose={handleAddStepModalClose}
        stepValidationError={stepValidationError}
        newStepAction={newStepAction}
        setNewStepAction={setNewStepAction}
        setStepValidationError={setStepValidationError}
        newStepExpectation={newStepExpectation}
        setNewStepExpectation={setNewStepExpectation}
        handleAddStepConfirm={handleAddStepConfirm}
        selectedStepsArray={selectedStepsArray}
        isGroupModalVisible={isGroupModalVisible}
        handleCreateIntent={handleCreateIntent}
        setIsGroupModalVisible={setIsGroupModalVisible}
        intentName={intentName}
        setIntentName={setIntentName}
        selectedRole={selectedRole}
        setSelectedRole={setSelectedRole}
        getAllSteps={getAllSteps}
        isViewModalVisible={isViewModalVisible}
        setIsViewModalVisible={setIsViewModalVisible}
        groupInfo={groupInfo}
        intents={intents}
        isAddStepsModalVisible={isAddStepsModalVisible}
        setIsAddStepsModalVisible={setIsAddStepsModalVisible}
        handleAddSteps={handleAddSteps}
        stepsToAdd={stepsToAdd}
        isStepAlreadyAdded={isStepAlreadyAdded}
        handleStepSelect={handleStepSelect}
        isAddIntentModalVisible={isAddIntentModalVisible}
        setIsAddIntentModalVisible={setIsAddIntentModalVisible}
        handleConfirmAddIntent={handleConfirmAddIntent}
        selectTestCases={selectTestCases}
        maximizeStepModal={maximizeStepModal}
        maximizeStepValue={maximizeStepValue}
        setMaximizeStepModal={setMaximizeStepModal}
        setMaximizeStepValue={setMaximizeStepValue}
        setSelectTestCases={setSelectTestCases}
      />
    </>
  );
};

export default StepEditor;
