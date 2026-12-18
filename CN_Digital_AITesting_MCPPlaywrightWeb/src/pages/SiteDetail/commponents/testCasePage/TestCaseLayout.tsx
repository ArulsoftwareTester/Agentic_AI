import React from 'react';
import type { suiteDetail } from '@/types/suite';
import { RunMonitor } from './RunMonitor';
import { StepEditor } from './StepEditor';
import { useLayoutResize } from './useLayoutResize';
import { useRunMonitor } from './useRunMonitor';
import { useStepEditor } from './useStepEditor';

/**
 * Wave 4 Task 14: Extracted from testCasePage.tsx (case-layout section).
 *
 * Renders the left/right split layout:
 *   - Left pane: RunMonitor (run progress, screenshots, video, step lock status)
 *   - Resize handle (drag to adjust width) + collapse toggle
 *   - Right pane: StepEditor (test steps, intents, drag/drop, modals)
 *
 * Purely presentational — all state and handlers come via props. The hook
 * return types are re-exported via `ReturnType<typeof ...>` so we don't have
 * to maintain a parallel prop interface (single source of truth = the hook
 * itself).
 *
 * Why extract: testCasePage.tsx was 817 lines, with ~220 of those being
 * pure prop-passing JSX for RunMonitor + StepEditor. Moving that block here
 * keeps the main page focused on state orchestration.
 */

export interface TestCaseLayoutProps {
  /** Layout resize hook return (left width / drag / collapse). */
  layoutResize: ReturnType<typeof useLayoutResize>;
  /** Run monitor hook return (run state, media, step lock, screenshots). */
  runMonitor: ReturnType<typeof useRunMonitor>;
  /** Step editor hook return (step CRUD, intents, modals, drag/drop). */
  stepEditor: ReturnType<typeof useStepEditor>;
  /** Test case detail (TestId, TestName, RunResult, RunGuid, Id, ...). */
  detail: suiteDetail;
  /** Route-derived test case id (passed through to StepEditor). NOT detail.TestId. */
  testCaseId?: string;
  /** Currently selected test cases (length 1 in normal use; run-from-start clears it). */
  selectTestCases: any[];
  /** Setter for selectTestCases (passed through to StepEditor). */
  setSelectTestCases: React.Dispatch<React.SetStateAction<any[]>>;
  /** Account list for the current environment (passed through to StepEditor). */
  accountList: any[];
  /** True when script is locked (Lock Script mode). */
  isLockScriptMode: boolean;
  /** True the instant a Run button is clicked — drives the launching mask. */
  isRunLaunching: boolean;
  /** WriteBack status (passed through to StepEditor for the WriteBack button). */
  writeBackStatus: { IsWriteBackCompleted: boolean; HasArchive: boolean; ArchiveId: number } | null;
  /** Switch between edit/run view (clears recording guard on user-initiated switch). */
  handleViewSwitch: (view: 'edit' | 'run') => void;
  /** Click a step row → jump the left Carousel to that step's first screenshot. */
  handleJumpToStepScreenshot: (stepNo: number) => void;
  /** Open the Debug Info drawer (passed through from page props). */
  onOpenDebugInfo?: () => void;
  /** Open the Execution Trace panel. */
  setExecTraceVisible: (visible: boolean) => void;
  /** Setter for the selected MCP tool id (StepEditor → MCPToolsModal). */
  setSelectedMcpToolId: (id: string) => void;
  /** Setter for the MCP tools modal visibility. */
  setIsMCPToolsModalVisible: (visible: boolean) => void;
}

export const TestCaseLayout: React.FC<TestCaseLayoutProps> = ({
  layoutResize,
  runMonitor,
  stepEditor,
  detail,
  testCaseId,
  selectTestCases,
  setSelectTestCases,
  accountList,
  isLockScriptMode,
  isRunLaunching,
  writeBackStatus,
  handleViewSwitch,
  handleJumpToStepScreenshot,
  onOpenDebugInfo,
  setExecTraceVisible,
  setSelectedMcpToolId,
  setIsMCPToolsModalVisible,
}) => {
  return (
    <div
      className={`case-layout ${layoutResize.isDragging ? 'dragging' : ''}`}
      ref={layoutResize.containerRef}
      style={{ display: 'flex', width: '100%', alignItems: 'flex-start' }}
    >
      <div
        style={{
          width: `${layoutResize.getDisplayLeftWidth()}%`,
          minWidth: layoutResize.isCollapsed ? '0px' : (window.innerWidth <= 1366 ? '240px' : '300px'),
          overflow: 'hidden',
          transition: 'width 0.3s ease',
        }}
      >
        <div
          ref={layoutResize.caseLeftRef}
          className="case-left"
          style={{ display: layoutResize.isCollapsed ? 'none' : 'block' }}
        >
          <RunMonitor
            currentView={runMonitor.currentView}
            isRunActionLocked={runMonitor.isRunActionLocked}
            isRunLoading={runMonitor.isRunLoading}
            hasRunData={runMonitor.hasRunData}
            aiAndUserMessage={runMonitor.aiAndUserMessage}
            mediaSource={runMonitor.mediaSource}
            totalSteps={runMonitor.totalSteps}
            currentStep={runMonitor.currentStep}
            completedSteps={runMonitor.completedSteps}
            stepScreenshots={runMonitor.stepScreenshots}
            currentCarouselIndex={runMonitor.currentCarouselIndex}
            mediaMode={runMonitor.mediaMode}
            screenshotScale={runMonitor.screenshotScale}
            videoLoading={runMonitor.videoLoading}
            currentVideoUrl={runMonitor.currentVideoUrl}
            environmentName={runMonitor.environmentName}
            previewImageUrl={runMonitor.previewImageUrl}
            isMediaFullscreen={runMonitor.isMediaFullscreen}
            stepLockStatus={runMonitor.stepLockStatus}
            autoStepLock={runMonitor.autoStepLock}
            detail={detail}
            selectTestCases={selectTestCases}
            displaySteps={runMonitor.displaySteps}
            isStepLocked={runMonitor.isStepLocked}
            setCurrentCarouselIndex={runMonitor.setCurrentCarouselIndex}
            setMediaMode={runMonitor.setMediaMode}
            setScreenshotScale={runMonitor.setScreenshotScale}
            setPreviewImageUrl={runMonitor.setPreviewImageUrl}
            setIsMediaFullscreen={runMonitor.setIsMediaFullscreen}
            setCurrentVideoUrl={runMonitor.setCurrentVideoUrl}
            handleForceCancelRun={runMonitor.handleForceCancelRun}
            downLoadScript={runMonitor.downLoadScript}
            stepRefs={runMonitor.stepRefs}
            videoRef={runMonitor.videoRef}
            carouselRef={runMonitor.carouselRef}
            setVideoLoading={runMonitor.setVideoLoading}
            SCREENSHOT_ZOOM_MIN={runMonitor.SCREENSHOT_ZOOM_MIN}
            SCREENSHOT_ZOOM_MAX={runMonitor.SCREENSHOT_ZOOM_MAX}
            SCREENSHOT_ZOOM_STEP={runMonitor.SCREENSHOT_ZOOM_STEP}
            runPhase={runMonitor.runPhase}
            runMode={runMonitor.runMode}
            isRunLaunching={isRunLaunching}
          />
        </div>
      </div>
      {!layoutResize.isCollapsed && (
        <div
          className={`resize-handle ${layoutResize.isDragging ? 'dragging' : ''}`}
          onMouseDown={layoutResize.handleResizeMouseDown}
          style={{
            width: '4px',
            cursor: 'col-resize',
            backgroundColor: layoutResize.isDragging ? '#1890ff' : '#d9d9d9',
            transition: layoutResize.isDragging ? 'none' : 'background-color 0.2s',
            flexShrink: 0,
            userSelect: 'none',
            alignSelf: 'stretch',
          }}
        />
      )}
      <div
        className="collapse-toggle"
        onClick={layoutResize.toggleCollapse}
        style={{
          width: '24px',
          alignSelf: 'stretch',
          backgroundColor: '#fff',
          border: '1px solid #d9d9d9',
          cursor: 'pointer',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          fontSize: '12px',
          color: '#666',
          userSelect: 'none',
          transition: 'background-color 0.2s',
        }}
        onMouseEnter={(e) => (e.target as HTMLElement).style.backgroundColor = '#f5f5f5'}
        onMouseLeave={(e) => (e.target as HTMLElement).style.backgroundColor = '#fff'}
      >
        {layoutResize.isCollapsed ? '▶' : '◀'}
      </div>
      <div
        className="case-right"
        style={{
          width: `${100 - layoutResize.getDisplayLeftWidth()}%`,
          minWidth: window.innerWidth <= 1366 ? '260px' : '300px',
          flex: 1,
          minHeight: 0,
          ...(layoutResize.matchedLeftHeight != null && !layoutResize.isCollapsed
            ? { height: layoutResize.matchedLeftHeight, overflow: 'hidden' }
            : {}),
        }}
      >
        <StepEditor
          selectTestCases={selectTestCases}
          detail={detail}
          testCaseId={testCaseId}
          currentView={runMonitor.currentView}
          draggedItem={stepEditor.draggedItem}
          editingStep={stepEditor.editingStep}
          editingValue={stepEditor.editingValue}
          addStepTarget={stepEditor.addStepTarget}
          newStepAction={stepEditor.newStepAction}
          newStepExpectation={stepEditor.newStepExpectation}
          stepValidationError={stepEditor.stepValidationError}
          isAddStepModalVisible={stepEditor.isAddStepModalVisible}
          isTestCaseModalVisible={stepEditor.isTestCaseModalVisible}
          maximizeStepModal={stepEditor.maximizeStepModal}
          maximizeStepValue={stepEditor.maximizeStepValue}
          selectedStepIndices={stepEditor.selectedStepIndices}
          intents={stepEditor.intents}
          currentIntentView={stepEditor.currentIntentView}
          isGroupModalVisible={stepEditor.isGroupModalVisible}
          isViewModalVisible={stepEditor.isViewModalVisible}
          isAddStepsModalVisible={stepEditor.isAddStepsModalVisible}
          groupInfo={stepEditor.groupInfo}
          intentName={stepEditor.intentName}
          selectedStepsArray={stepEditor.selectedStepsArray}
          currentIntentIdx={stepEditor.currentIntentIdx}
          stepsToAdd={stepEditor.stepsToAdd}
          selectedRole={stepEditor.selectedRole}
          isAddIntentModalVisible={stepEditor.isAddIntentModalVisible}
          savingIntentId={stepEditor.savingIntentId}
          caseList={stepEditor.caseList}
          selectTestCase={stepEditor.selectTestCase}
          isAddKnowledgeTagVisible={stepEditor.isAddKnowledgeTagVisible}
          accountList={accountList}
          isStepLocked={runMonitor.isStepLocked}
          handleUnlockStep={runMonitor.handleUnlockStep}
          setNewStepAction={stepEditor.setNewStepAction}
          setNewStepExpectation={stepEditor.setNewStepExpectation}
          setStepValidationError={stepEditor.setStepValidationError}
          setMaximizeStepValue={stepEditor.setMaximizeStepValue}
          setMaximizeStepModal={stepEditor.setMaximizeStepModal}
          setSelectedStepIndices={stepEditor.setSelectedStepIndices}
          setIntents={stepEditor.setIntents}
          setCurrentIntentView={stepEditor.setCurrentIntentView}
          setIsGroupModalVisible={stepEditor.setIsGroupModalVisible}
          setIsViewModalVisible={stepEditor.setIsViewModalVisible}
          setIsAddStepsModalVisible={stepEditor.setIsAddStepsModalVisible}
          setIntentName={stepEditor.setIntentName}
          setSelectedRole={stepEditor.setSelectedRole}
          setIsAddIntentModalVisible={stepEditor.setIsAddIntentModalVisible}
          setSelectTestCase={stepEditor.setSelectTestCase}
          setIsAddKnowledgeTagVisible={stepEditor.setIsAddKnowledgeTagVisible}
          setIsAddStepModalVisible={stepEditor.setIsAddStepModalVisible}
          handleDragStart={stepEditor.handleDragStart}
          handleDragOver={stepEditor.handleDragOver}
          handleDrop={stepEditor.handleDrop}
          deleteStep={stepEditor.deleteStep}
          handleStartEdit={stepEditor.handleStartEdit}
          handleSaveEdit={stepEditor.handleSaveEdit}
          handleCancelEdit={stepEditor.handleCancelEdit}
          handleEditInputChange={stepEditor.handleEditInputChange}
          handleEditKeyDown={stepEditor.handleEditKeyDown}
          handleAddStepClick={stepEditor.handleAddStepClick}
          handleAddStepModalClose={stepEditor.handleAddStepModalClose}
          handleAddStepConfirm={stepEditor.handleAddStepConfirm}
          handleCaseStepMoreClick={stepEditor.handleCaseStepMoreClick}
          handleTestCaseModalClose={stepEditor.handleTestCaseModalClose}
          getAllSteps={stepEditor.getAllSteps}
          isStepAlreadyAdded={stepEditor.isStepAlreadyAdded}
          groupSelectedSteps={stepEditor.groupSelectedSteps}
          handleCreateIntent={stepEditor.handleCreateIntent}
          openAddStepsModal={stepEditor.openAddStepsModal}
          handleStepSelect={stepEditor.handleStepSelect}
          handleAddSteps={stepEditor.handleAddSteps}
          addIntent={stepEditor.addIntent}
          deleteIntent={stepEditor.deleteIntent}
          removeStepFromIntent={stepEditor.removeStepFromIntent}
          updateIntentName={stepEditor.updateIntentName}
          saveIntentMeta={stepEditor.saveIntentMeta}
          previewIntent={stepEditor.previewIntent}
          convertToGroupCase={stepEditor.convertToGroupCase}
          tagChange={stepEditor.tagChange}
          selectCaseId={stepEditor.selectCaseId}
          tagCancel={stepEditor.tagCancel}
          tagConfirm={stepEditor.tagConfirm}
          assocaiteCase={stepEditor.assocaiteCase}
          handleConfirmAddIntent={stepEditor.handleConfirmAddIntent}
          handleAddIntentClick={stepEditor.handleAddIntentClick}
          setSelectTestCases={setSelectTestCases}
          setCurrentView={handleViewSwitch}
          onOpenDebugInfo={onOpenDebugInfo}
          onViewTrace={() => setExecTraceVisible(true)}
          stepLockStatus={runMonitor.stepLockStatus ?? undefined}
          isLockQuery={isLockScriptMode}
          autoStepLock={runMonitor.autoStepLock}
          isRunActionLocked={runMonitor.isRunActionLocked}
          hasRunData={runMonitor.hasRunData}
          aiAndUserMessage={runMonitor.aiAndUserMessage}
          totalSteps={runMonitor.totalSteps}
          currentStep={runMonitor.currentStep}
          completedSteps={runMonitor.completedSteps}
          stepRefs={runMonitor.stepRefs}
          setSelectedMcpToolId={setSelectedMcpToolId}
          setIsMCPToolsModalVisible={setIsMCPToolsModalVisible}
          downLoadScript={runMonitor.downLoadScript}
          setMediaMode={runMonitor.setMediaMode}
          setCurrentVideoUrl={runMonitor.setCurrentVideoUrl}
          mediaSource={runMonitor.mediaSource}
          runPhase={runMonitor.runPhase}
          runMode={runMonitor.runMode}
          preprocessInfo={runMonitor.preprocessInfo}
          testStepComplete={runMonitor.displaySteps}
          writeBackStatus={writeBackStatus}
          runSourceLabel={runMonitor.runSourceLabel}
          runSourceColor={runMonitor.runSourceColor}
          saveTestCaseSteps={runMonitor.saveTestCaseSteps}
          onStepClick={handleJumpToStepScreenshot}
          stepScreenshots={runMonitor.stepScreenshots}
          variableContracts={stepEditor.variableContracts}
          handleVariableParameterChange={stepEditor.handleVariableParameterChange}
          handleVariableContractTypeChange={stepEditor.handleVariableContractTypeChange}
        />
      </div>
    </div>
  );
};

export default TestCaseLayout;
