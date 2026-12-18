/**
 * TestCaseInfoSection — the test case info form + action buttons section.
 *
 * Extracted from testCasePage.tsx (Wave 4 Task 14). Renders the collapsible
 * form at the top of the test case page containing:
 *   - Test Case Name / Module / Priority / Role inputs (left column)
 *   - Precondition / Expected Result textareas (middle column)
 *   - Test Step textarea (right column)
 *   - Action buttons: Save, Variable Panel, AI, Run From Start, Run Standard,
 *     Run with Recording, Stop, Auto Lock, WriteBack, Export Standard
 *   - Expand/Collapse toggle
 *
 * The textarea heights are dynamically computed by useCaseInfoMeasurements
 * (passed in via props) to align fields visually in both collapsed and
 * expanded modes.
 */
import React, { useState } from 'react';
import { Button, Input, Tooltip, Switch, Select, message } from 'antd';
import {
  PlayCircleOutlined,
  CaretRightOutlined,
  StopOutlined,
  SwapOutlined,
  SaveOutlined,
  LockOutlined,
  VideoCameraOutlined,
  DownloadOutlined,
  UpOutlined,
  DownOutlined,
  ApartmentOutlined,
} from '@ant-design/icons';
import bookmarkPrimary from '@/assets/icon/bookmark-plus-primary.png';
import type { suiteDetail } from '@/types/suite';
import { VariablePanel } from './VariablePanel';
import RunModeFlowDiagram from '../RunModeFlowDiagram/RunModeFlowDiagram';

const { TextArea } = Input;

// 详情页平台三选（路由语义，来自 GetTestcase PlatformInt：0=Web/1=Android/2=iOS；
// 注意与创建表单 0-4 的 platform 语义不同，提交映射见 useRunMonitor.toInputPlatform）
const routePlatformOptions = [
  { value: 0, label: 'Web' },
  { value: 1, label: 'Android' },
  { value: 2, label: 'iOS' },
];

export interface WriteBackStatus {
  IsWriteBackCompleted: boolean;
  HasArchive: boolean;
  ArchiveId: number;
}

export interface TestCaseInfoSectionProps {
  formValues: suiteDetail;
  handleInputChange: (field: keyof suiteDetail, value: string | number) => void;
  handleConfirm: (type: string) => void;
  handleExportStandard: () => void;
  // Expand/collapse
  isCaseInfoExpanded: boolean;
  toggleCaseInfoExpanded: () => void;
  // Associate suite
  // Measurement refs + heights (from useCaseInfoMeasurements)
  caseInfoLeftColRef: React.RefObject<HTMLDivElement | null>;
  caseInfoContentRef: React.RefObject<HTMLDivElement | null>;
  expectedTextareaHeightPx: number | undefined;
  expandedPairHeightPx: number | undefined;
  expandedTestStepHeightPx: number | undefined;
  expandedNameModuleInputHeightPx: number | undefined;
  expandedPriorityRoleInputHeightPx: number | undefined;
  // Run state
  isRunActionLocked: boolean;
  isRunLoading: boolean;
  isBatchRun: boolean;
  isLockScriptMode: boolean;
  runFromStartDisabled: boolean;
  autoStepLock: boolean;
  handleAutoStepLockChange: (checked: boolean) => void;
  handleForceCancelRun: () => void;
  displaySteps: any[];
  // WriteBack
  writeBackDisabled: boolean;
  writeBackStatus: WriteBackStatus | null;
  allStepsPassed: boolean;
  isRunFinished: boolean;
  // Recording
  recordingEnabled: boolean;
  setRecordingEnabled: (enabled: boolean) => void;
  recordingShowModal: boolean;
  handleRunStandardWithRecording: () => void;
  // Run launch
  setIsRunLaunching: (launching: boolean) => void;
  onRunFromStart: () => void;
  onRunStandard: () => void;
  // Step editor reset (for Run From Start)
  resetStepEditorState: () => void;
  clearRecordingCompletingGuard: () => void;
  // Variable panel
  isGlobalVariableModalVisible: boolean;
  openGlobalVariableModal: () => void;
  closeGlobalVariableModal: () => void;
  variablePanelCurrentSuiteId?: string;
  // AI suggestion
  onOpenAiSuggestion: () => void;
}

export const TestCaseInfoSection: React.FC<TestCaseInfoSectionProps> = (props) => {
  const {
    formValues,
    handleInputChange,
    handleConfirm,
    handleExportStandard,
    isCaseInfoExpanded,
    toggleCaseInfoExpanded,
    caseInfoLeftColRef,
    caseInfoContentRef,
    expectedTextareaHeightPx,
    expandedPairHeightPx,
    expandedTestStepHeightPx,
    expandedNameModuleInputHeightPx,
    expandedPriorityRoleInputHeightPx,
    isRunActionLocked,
    isRunLoading,
    isBatchRun,
    isLockScriptMode,
    runFromStartDisabled,
    autoStepLock,
    handleAutoStepLockChange,
    handleForceCancelRun,
    displaySteps,
    writeBackDisabled,
    allStepsPassed: _allStepsPassed,
    isRunFinished,
    recordingEnabled: _recordingEnabled,
    setRecordingEnabled,
    recordingShowModal,
    handleRunStandardWithRecording,
    setIsRunLaunching,
    onRunFromStart,
    onRunStandard,
    resetStepEditorState,
    clearRecordingCompletingGuard,
    isGlobalVariableModalVisible,
    openGlobalVariableModal,
    closeGlobalVariableModal,
    variablePanelCurrentSuiteId,
    onOpenAiSuggestion,
  } = props;

  // Run Mode Flow Diagram modal state (architecture documentation)
  const [flowDiagramOpen, setFlowDiagramOpen] = useState(false);

  // Shared style fragment for expanded Name/Module/Priority/Role inputs
  const expandedInputProps = (heightPx: number | undefined) =>
    isCaseInfoExpanded && heightPx != null
      ? {
          styles: { input: { height: heightPx, lineHeight: `${heightPx}px` } },
          style: { height: heightPx },
        }
      : {};

  // Shared style fragment for expanded Precondition/Expected textareas
  const expandedTextareaProps = (heightPx: number | undefined) =>
    isCaseInfoExpanded
      ? {
          autoSize: false as const,
          styles:
            heightPx != null
              ? { textarea: { height: heightPx, minHeight: heightPx, maxHeight: heightPx, overflow: 'auto', resize: 'none' as const } }
              : undefined,
          style: { resize: 'none' as const },
        }
      : { rows: 3, style: { resize: 'none' as const, overflow: 'auto' } };

  return (
    <div className={`test-case-info ${isCaseInfoExpanded ? 'expanded' : ''}`}>
      <div className="case-title">
        Test case info
        {/* P1-2 平台查看/修改：路由平台三选（回显 PlatformInt），随 Save 走既有保存链路 */}
        <div style={{ display: 'flex', alignItems: 'center' }}>
          <span style={{ fontFamily: 'Source Han Sans', fontSize: 12, color: '#666', marginRight: 8 }}>
            Platform:
          </span>
          <Select
            size="small"
            style={{ minWidth: 96 }}
            value={formValues.PlatformInt ?? 0}
            onChange={(value) => handleInputChange('PlatformInt', value)}
            options={routePlatformOptions}
          />
        </div>
        <div className="associate-testSuite">
          <div className="associate-label">Associate Suite:</div>
          <div className="associate-value">{formValues.AssociateTestSuite}</div>
          <div className="associate-line"></div>
          <div className="associate-add" onClick={() => handleConfirm('associate')}>
            <img src={bookmarkPrimary} alt="" />
          </div>
        </div>
      </div>
      <div className="case-info-content" ref={caseInfoContentRef}>
        <div className="case-info-list" ref={caseInfoLeftColRef}>
          <div className="case-item">
            <div className="case-label">Test Case Name</div>
            <div className="case-value">
              <Input
                className="custom-input input1"
                value={formValues.TestName}
                onChange={(e) => handleInputChange('TestName', e.target.value)}
                {...expandedInputProps(expandedNameModuleInputHeightPx)}
              />
            </div>
          </div>
          <div className="case-item">
            <div className="case-label">Module</div>
            <div className="case-value">
              <Input
                className="custom-input input1"
                value={formValues.Module}
                onChange={(e) => handleInputChange('Module', e.target.value)}
                {...expandedInputProps(expandedNameModuleInputHeightPx)}
              />
            </div>
          </div>
          <div className="case-item">
            <div className="case-label">Priority</div>
            <div className="case-value">
              <Input
                className="custom-input input1"
                value={formValues.Priority}
                onChange={(e) => handleInputChange('Priority', e.target.value)}
                {...expandedInputProps(expandedPriorityRoleInputHeightPx)}
              />
            </div>
          </div>
          <div className="case-item">
            <div className="case-label">Role</div>
            <div className="case-value">
              <Input
                className="custom-input input1"
                value={formValues.Role}
                onChange={(e) => handleInputChange('Role', e.target.value)}
                {...expandedInputProps(expandedPriorityRoleInputHeightPx)}
              />
            </div>
          </div>
        </div>
        <div className="case-info-list">
          <div className="case-item">
            <div className="case-label">Precondition</div>
            <div className="case-value">
              <TextArea
                className="custom-input input2"
                value={formValues.Preconditions}
                onChange={(e) => handleInputChange('Preconditions', e.target.value)}
                {...expandedTextareaProps(expandedPairHeightPx)}
              />
            </div>
          </div>
          <div className="case-item case-item-expected">
            <div className="case-label">Expected Results</div>
            <div className="case-value">
              <TextArea
                className="custom-input input2"
                value={formValues.ExpectedResult}
                onChange={(e) => handleInputChange('ExpectedResult', e.target.value)}
                {...(isCaseInfoExpanded
                  ? expandedTextareaProps(expandedPairHeightPx)
                  : {
                      autoSize: false as const,
                      styles:
                        expectedTextareaHeightPx != null
                          ? { textarea: { height: expectedTextareaHeightPx, minHeight: expectedTextareaHeightPx, maxHeight: expectedTextareaHeightPx, resize: 'none' as const, overflow: 'auto' } }
                          : undefined,
                      style: { resize: 'none' as const, overflow: 'auto' },
                    })}
              />
            </div>
          </div>
        </div>
        <div className="case-info-list">
          <div className="case-item">
            <div className="case-label">Test step</div>
            <div className="case-value">
              <TextArea
                className="custom-input input3 case-textarea-tall"
                value={formValues.TestCaseDetail}
                onChange={(e) => handleInputChange('TestCaseDetail', e.target.value)}
                {...(isCaseInfoExpanded
                  ? expandedTextareaProps(expandedTestStepHeightPx)
                  : { rows: 6, style: { resize: 'none' as const, overflow: 'auto' } })}
              />
            </div>
          </div>
        </div>
        <div className="case-info-btn">
          <div className="case-btn-row">
            <Button
              type="link"
              size="small"
              icon={<SaveOutlined />}
              disabled={isRunActionLocked}
              onClick={() => handleConfirm('Save')}
            >
              Save
            </Button>
            <VariablePanel
              isGlobalVariableModalVisible={isGlobalVariableModalVisible}
              openGlobalVariableModal={openGlobalVariableModal}
              closeGlobalVariableModal={closeGlobalVariableModal}
              currentSuiteId={variablePanelCurrentSuiteId ?? ''}
              isRunActionLocked={isRunActionLocked}
            />
            <Tooltip title="View AI Analysis">
              <Button
                type="link"
                size="small"
                onClick={onOpenAiSuggestion}
                style={{ fontWeight: 'bold', padding: '0 4px' }}
              >
                AI
              </Button>
            </Tooltip>
            <Tooltip title="查看运行模式流程图 / View Run Mode Flow Diagram">
              <Button
                type="link"
                size="small"
                icon={<ApartmentOutlined />}
                onClick={() => setFlowDiagramOpen(true)}
                style={{ padding: '0 4px' }}
              />
            </Tooltip>
          </div>
          <div className="case-btn-row">
            <Tooltip
              overlayStyle={{ whiteSpace: 'pre-wrap' }}
              title={
                isLockScriptMode
                  ? 'Currently in Lock Script mode. Please Unlock Script before running from start.'
                  : isRunActionLocked && isBatchRun
                    ? 'This case is currently running in BatchRun. Please wait or force stop.'
                    : isRunActionLocked
                      ? 'This case is currently running.'
                      : recordingShowModal
                        ? 'Recording in progress. Please complete or cancel recording first.'
                        : '清空 lock，所有步骤走 AI 重新执行（智能同步变量，不重新标准化）\nClear lock, all steps run via AI route (smart-syncs variables, no re-standardization)'
              }
            >
              <Button
                type="link"
                size="small"
                icon={<PlayCircleOutlined />}
                loading={isRunLoading}
                disabled={runFromStartDisabled}
                onClick={() => {
                  setRecordingEnabled(false);
                  clearRecordingCompletingGuard();
                  resetStepEditorState();
                  setIsRunLaunching(true);
                  message.info({ content: 'Starting run from scratch...', duration: 3 });
                  onRunFromStart();
                }}
              >
                Run From Start
              </Button>
            </Tooltip>
            <Tooltip
              overlayStyle={{ whiteSpace: 'pre-wrap' }}
              title={
                isRunActionLocked && isBatchRun
                  ? 'This case is currently running in BatchRun. Please wait or force stop.'
                  : recordingShowModal
                    ? 'Recording in progress. Please complete or cancel recording first.'
                    : '按 lock 状态路由，lock 步骤走脚本，非 lock 走 AI\nPer-step routing: locked steps use lock scripts, unlocked steps use AI'
              }
            >
              <Button
                type="link"
                size="small"
                icon={<CaretRightOutlined />}
                loading={isRunLoading}
                disabled={isRunLoading || isRunActionLocked || recordingShowModal}
                onClick={() => {
                  setRecordingEnabled(false);
                  clearRecordingCompletingGuard();
                  resetStepEditorState();
                  setIsRunLaunching(true);
                  message.info({ content: 'Starting standard run...', duration: 3 });
                  onRunStandard();
                }}
              >
                Run Standard
              </Button>
            </Tooltip>
            <Tooltip
              title={
                isLockScriptMode
                  ? 'Currently in Lock Script mode. Please Unlock Script before running from start.'
                  : isRunActionLocked
                    ? 'This case is currently running.'
                    : recordingShowModal
                      ? 'Recording in progress. Please complete or cancel recording first.'
                      : 'Run from start and record patch steps on failure/pause'
              }
            >
              <Button
                type="link"
                size="small"
                icon={<VideoCameraOutlined />}
                loading={isRunLoading}
                disabled={runFromStartDisabled}
                onClick={() => {
                  resetStepEditorState();
                  setIsRunLaunching(true);
                  handleRunStandardWithRecording();
                }}
              >
                Run with Recording
              </Button>
            </Tooltip>
            {isRunActionLocked && (
              <Button type="link" size="small" danger icon={<StopOutlined />} onClick={handleForceCancelRun}>
                Stop
              </Button>
            )}
          </div>
          <div className="case-btn-row">
            <span className={`case-btn-auto-lock ${autoStepLock ? 'is-active' : ''}`}>
              <LockOutlined className="case-btn-auto-lock-icon" />
              <Switch size="small" checked={autoStepLock} onChange={handleAutoStepLockChange} disabled={isLockScriptMode} />
              <span className="case-btn-auto-lock-label">Auto Lock</span>
            </span>
            <Tooltip
              title={
                writeBackDisabled
                  ? props.writeBackStatus?.IsWriteBackCompleted
                    ? 'Already written back'
                    : !isRunFinished
                      ? 'Run must complete before write-back'
                      : !displaySteps || displaySteps.length === 0
                        ? 'No steps to write back'
                        : 'Currently running'
                  : 'Write standardized steps back to test case'
              }
            >
              <Button
                type="link"
                size="small"
                icon={<SwapOutlined />}
                disabled={writeBackDisabled}
                onClick={() => handleConfirm('writeBack')}
              >
                WriteBack
              </Button>
            </Tooltip>
            <Tooltip title="Export current standardized steps to a text file (with step numbers)">
              <Button
                type="link"
                size="small"
                icon={<DownloadOutlined />}
                onClick={handleExportStandard}
                disabled={!displaySteps || displaySteps.length === 0}
              >
                Export Standard
              </Button>
            </Tooltip>
          </div>
        </div>
        <div className="expand-collapse">
          <div className="expand-collapse-btn" onClick={toggleCaseInfoExpanded}>
            {isCaseInfoExpanded ? 'Collapse' : 'Expand'}
            <span style={{ marginLeft: 6, display: 'inline-flex', alignItems: 'center' }}>
              {isCaseInfoExpanded ? <UpOutlined /> : <DownOutlined />}
            </span>
          </div>
        </div>
      </div>
      <RunModeFlowDiagram open={flowDiagramOpen} onClose={() => setFlowDiagramOpen(false)} />
    </div>
  );
};

export default TestCaseInfoSection;
