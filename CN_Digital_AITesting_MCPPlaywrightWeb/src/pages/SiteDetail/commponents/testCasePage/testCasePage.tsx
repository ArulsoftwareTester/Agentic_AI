import React, { useState, useEffect, useRef, useMemo, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { message } from 'antd';
import MCPToolsModal from '../MCPToolsModal/MCPToolsModal';
import ExecutionTracePanel from './ExecutionTracePanel';

import './index.less';
import type { suiteDetail, TestResult } from '@/types/suite';
import { GetSuiteTestCasePageListWithTestStep, GetPageListJsonAgentAccountSecret, GetWriteBackStatus, getTestCaseStepsJson } from '@/api/projectApi';
import CustomModal from '@/components/CustomModal/CustomModal';
import SettingDrawer from '@/pages/Library/components/Drawer';
import BatchActionModal from '@/components/CommonActionModal/ActionModal';
import DetailModal from '../ConfirmModal/ConfirmModal'
import ViewModal from '../ViewOriginalModal/ViewOriginalModal'
import WriteBackReviewModal from '../WriteBackReviewModal/WriteBackReviewModal'
import ElementAliasListPage from '../ElementAliasListPage';
import ElementDnaListPage from '../ElementDnaListPage';

import { useStepEditor } from './useStepEditor';
import { useRunMonitor, getStepScreenshotIndex } from './useRunMonitor';
import { useVariablePanel } from './useVariablePanel';
import { useRecordingPoller } from './useRecordingPoller';
import { useTestCaseActions } from './useTestCaseActions';
import { useLayoutResize } from './useLayoutResize';
import { useCaseInfoMeasurements } from './useCaseInfoMeasurements';
import { TestCaseLayout } from './TestCaseLayout';
import { TestCaseRecordingPanel } from './TestCaseRecordingPanel';
import { TestCaseToolbar } from './TestCaseToolbar';
import { TestCaseInfoSection } from './TestCaseInfoSection';
import { TestCaseHarnessBar } from './TestCaseHarnessBar';
import { StepDetailsModal } from './StepDetailsModal';
import AiSuggestionModal from '@/pages/Site/components/AiSuggestionModal';
import {
  buildCaseDetailUrl,
  getProjectIdFromUrlOrStorage,
} from '@/utils/routeContext';

interface DrawerFormValues {
  id: string;
  name: string;
  projectId: string;
  url: string;
  role: string;
  sitemap: string;
  accountName: string;
  password: string;
}

interface TestCaseItem {
  Id: string;
}

interface IProps {
  detail: suiteDetail;
  runDetail: TestResult;
  suiteOptions?: { value: string; label: string }[];
  refreshPage: () => void;
  routeTestCaseId?: string;
  propTestCaseId?: string;
  currentSuiteId?: string;
  currentEnvironmentId?: string;
  onOpenDebugInfo?: () => void;
  debugInfoUnreadCount?: number;
  onGhostHintChange?: (ghostHint: import('@/api/projectApi').GhostHint | null) => void;
}

export const TestCasePage: React.FC<IProps> = ({
  detail,
  runDetail,
  suiteOptions = [],
  refreshPage,
  routeTestCaseId: propTestCaseId,
  currentSuiteId,
  currentEnvironmentId,
  onOpenDebugInfo,
  debugInfoUnreadCount = 0,
  onGhostHintChange,
}) => {
  const navigate = useNavigate();
  const testCaseId = propTestCaseId;

  const [selectTestCases, setSelectTestCases] = useState<any[]>([{
    Id: "", Tag: "", TestStepComplete: []
  }]);
  const [formValues, setFormValues] = useState<suiteDetail>(detail);
  const [accountList, setAccountList] = useState<any[]>([]);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [settingsDrawerVisible, setSettingsDrawerVisible] = useState(false);
  const [execTraceVisible, setExecTraceVisible] = useState(false);
  const [aiSuggestionVisible, setAiSuggestionVisible] = useState(false);
  const [aliasListVisible, setAliasListVisible] = useState(false);
  const [dnaListVisible, setDnaListVisible] = useState(false);
  const [drawerInitialValues, setDrawerInitialValues] = useState<Partial<DrawerFormValues>>({
    id: '', name: '', projectId: '', url: '', role: '', sitemap: '', accountName: '', password: '',
  });
  const [isBatchModalVisible, setIsBatchModalVisible] = useState(false);
  const [confirmModalVisible, setConfirmModalVisible] = useState(false);
  const [originalTestCaseData, setOriginalTestCaseData] = useState<any>(null);
  const [needsRefresh, setNeedsRefresh] = useState(false);
  const [viewModalVisible, setViewModalVisible] = useState(false);
  const [writeBackModalVisible, setWriteBackModalVisible] = useState(false);
  const [writeBackStatus, setWriteBackStatus] = useState<{ IsWriteBackCompleted: boolean; HasArchive: boolean; ArchiveId: number } | null>(null);
  const [testCaseIdList, setTestCaseIdList] = useState<string[]>([]);
  const [currentIndexInSuite, setCurrentIndexInSuite] = useState<number>(-1);
  const [tableData, _setTableData] = useState<any[]>([]);
  const [isTableModalVisible, setIsTableModalVisible] = useState(false);
  const [isMCPToolsModalVisible, setIsMCPToolsModalVisible] = useState(false);
  const [selectedMcpToolId, setSelectedMcpToolId] = useState<string>('');
  // Run launch trigger — set the instant a Run button is clicked so the
  // left-side mask + progress bar appears before runPhase transitions out
  // of 'idle' (which happens async after runSteps/handleRunFromStart setState).
  const [isRunLaunching, setIsRunLaunching] = useState(false);

  const [isCaseInfoExpanded, setIsCaseInfoExpanded] = useState<boolean>(false);

  const [batchFormValues, setBatchFormValues] = useState({
    libraryIds: [] as string[]
  });

  // P-Fix-RecordingCompleteGuard: race condition guard.
  // When the user clicks "Complete" (stopRecording), the backend resumes
  // case execution. If the case finishes quickly, runMonitor polling detects
  // Finished and calls refreshPage() + setCurrentView('run') — which wipes
  // locally-inserted recorded steps (not yet persisted to DB) and overrides
  // the edit view. This ref is set to true when the user clicks Complete,
  // and stays true until handleRecordingComplete finishes inserting steps +
  // persisting to DB. During this window, refreshPage() and selectTestCases
  // overwrite are suppressed.
  const recordingCompletingRef = useRef(false);

  // Wave 4 Task 14: extracted layout resize + case info measurement hooks.
  const layoutResize = useLayoutResize();
  const caseInfoMeasurements = useCaseInfoMeasurements({
    isCaseInfoExpanded,
    formValues,
    detailTestId: detail?.TestId,
  });

  const getSelectedProject = () => {
    return detail.ProjectId || getProjectIdFromUrlOrStorage(window.location.search) || 0;
  };

  // Fix A/B glue: reload the editor steps from the DB (decoded
  // TestCase.TestStepComplete) and re-baseline the Fix B freshness guard.
  // Consumers: Fix A (harness success → TestCaseHarnessBar) and Fix B
  // (saveTestCaseSteps guard "Cancel & Reload" → useRunMonitor).
  // Defined via ref indirection because useRunMonitor needs the callback in
  // its options before this component scope has runMonitor available.
  const reloadStepsFromDbRef = useRef<(() => Promise<void>) | null>(null);
  const reloadStepsFromDb = useCallback(
    () => reloadStepsFromDbRef.current?.() ?? Promise.resolve(),
    [],
  );

  const runMonitor = useRunMonitor({
    detail, runDetail, testCaseId, currentSuiteId, currentEnvironmentId,
    selectTestCases, setSelectTestCases,
    formValues, setFormValues, refreshPage,
    recordingCompletingRef,
    reloadStepsFromDb,
  });

  // Fix A + Fix B: fetch the standardized steps JSON from the DB and swap it
  // into the editor state. Keeps the editor and DB in sync after an external
  // writer (harness re-standardization) updated the steps.
  const reloadEditorStepsFromDb = useCallback(async () => {
    if (!testCaseId) return;
    try {
      const res = await getTestCaseStepsJson({ TestCaseId: testCaseId });
      const raw = res?.data?.Data;
      if (typeof raw !== 'string' || !raw) {
        message.error('从数据库重载步骤失败 / Failed to reload steps from the database');
        return;
      }
      const parsed = JSON.parse(raw);
      const steps = Array.isArray(parsed?.steps) ? parsed.steps : [];
      // P-Fix-RecordingCompleteGuard: never wipe in-flight recorded steps.
      if (recordingCompletingRef.current) return;
      setSelectTestCases((prev) => {
        const next = [...prev];
        const first = next[0] ?? { Id: '', Tag: '', TestStepComplete: [] };
        next[0] = { ...first, TestStepComplete: steps };
        return next;
      });
      runMonitor.setEditorStepsBaseline(steps);
    } catch (e: any) {
      console.error('[reloadEditorStepsFromDb] failed:', e);
      message.error(e?.message || '从数据库重载步骤失败 / Failed to reload steps from the database');
    }
  }, [testCaseId, runMonitor.setEditorStepsBaseline]);

  useEffect(() => { reloadStepsFromDbRef.current = reloadEditorStepsFromDb; }, [reloadEditorStepsFromDb]);

  // Once runPhase transitions out of 'idle', the launching mask is driven by
  // runPhase itself; clear the instant flag so it doesn't linger after the run.
  useEffect(() => {
    if (runMonitor.runPhase !== 'idle') setIsRunLaunching(false);
  }, [runMonitor.runPhase]);

  // Sync ghost hint state to parent (Detail.tsx) so DebugInfoDrawer L4 tab can display it.
  // Without this lift, the ghost hint is trapped inside testCasePage and DebugInfoDrawer can't access it.
  useEffect(() => {
    if (onGhostHintChange) {
      onGhostHintChange(runMonitor.showGhostCard ? runMonitor.ghostHint : null);
    }
  }, [runMonitor.ghostHint, runMonitor.showGhostCard, onGhostHintChange]);

  const isLockScriptMode = useMemo(() => {
    const s = runMonitor.stepLockStatus as { IsLockQuery?: boolean; isLockQuery?: boolean } | null | undefined;
    return Boolean(s?.IsLockQuery || s?.isLockQuery) || Boolean(detail?.IsLockQuery);
  }, [runMonitor.stepLockStatus, detail?.IsLockQuery]);

  /** 仅「不可点」时用 disabled（锁、运行中排队等）；loading 单独处理，保持可点击态的绿色 */
  // P-Fix-RecordingGuard: disable Run buttons while recording modal is open.
  // Defined after recordingPoller (below) — see runFromStartDisabledWithGuard.


  const allStepsPassed = useMemo(() => {
    const stepsDetail = runMonitor.aiAndUserMessage?.StepsDetail;
    if (!stepsDetail || stepsDetail.length === 0) return false;
    const hasAtLeastOnePassed = stepsDetail.some((s: any) => s.IsSuccess === true);
    if (!hasAtLeastOnePassed) return false;
    return stepsDetail.every((s: any) => s.IsSuccess === true);
  }, [runMonitor.aiAndUserMessage]);

  useEffect(() => {
    if (detail?.Id) {
      GetWriteBackStatus({ testCaseId: detail.Id as any }).then(res => {
        if (res.data?.Tag === 1) setWriteBackStatus(res.data.Data);
      }).catch(() => {});
    }
  }, [detail?.Id]);

  const writeBackDisabled =
    !runMonitor.aiAndUserMessage?.Finished || !allStepsPassed ||
    writeBackStatus?.IsWriteBackCompleted || runMonitor.isRunActionLocked;

  const stepEditor = useStepEditor({
    testCaseId, detail, selectTestCases, setSelectTestCases,
    formValues, environmentId: runMonitor.environmentId,
    currentSuiteId, stepLockStatus: runMonitor.stepLockStatus,
    isStepLocked: runMonitor.isStepLocked,
    handleUnlockStep: runMonitor.handleUnlockStep,
    autoStepLock: runMonitor.autoStepLock,
    currentView: runMonitor.currentView,
    accountList, getSelectedProject,
  });

  // ========================================================================
  // Interactive Case Recorder（v3.0，Phase 3 Task 8）
  // 60s 轮询 GET /api/recording/status/{runGuid}，检测 Recording 状态弹窗。
  // 录制完成时调 handleAddRecordedSteps 批量插入到 TestStepComplete（Task 9）。
  // ========================================================================
  const [recordingEnabled, setRecordingEnabled] = useState<boolean>(false);
  // 竞态保护：用户点 "Run with Recording" 后，recordingEnabled 不应被旧 case 的 Finished 信号重置
  // React state 异步更新，setRecordingEnabled(true) 不会立即生效，需用 ref 同步保护
  const isStartingRecordingRunRef = useRef<boolean>(false);
  const recordingRunGuid = runMonitor.aiAndUserMessage?.RunGuid
    ?? detail.RunGuid
    ?? (detail.Id ? sessionStorage.getItem(`runGuid_${detail.Id}`) : null)
    ?? null;

  const handleRecordingComplete = useCallback((steps: any[], failedStepNo?: number) => {
    // P-Fix-RecordingCompleteGuard: insert recorded steps + persist to DB +
    // switch to edit view. The guard flag (recordingCompletingRef) was set
    // when the user clicked "Complete" and STAYS UP — it is NOT cleared here.
    //
    // Why not clear the guard here? The case may still be running (Orchestrator
    // executes more steps after recording completes). If we clear the guard
    // now, when the case finishes, runMonitor's justCompleted handler would
    // fire setCurrentView('run') and refreshPage() would overwrite
    // selectTestCases — wiping the recorded steps from the UI.
    //
    // The guard is cleared ONLY when:
    //   1. The user explicitly switches to Run view (handleViewSwitch)
    //   2. A new run starts (handleRunStandard / handleRunFromStart)
    //   3. The case changes (testCaseId useEffect)
    const insertStepsAndPersist = () => {
      stepEditor.handleAddRecordedSteps(steps, failedStepNo);
      runMonitor.setCurrentView('edit');
      // Persist to DB after a short delay to let selectTestCasesRef update
      // (saveTestCaseSteps reads from selectTestCasesRef.current which is
      // updated synchronously during render — setTimeout ensures the render
      // has flushed before we read the ref).
      window.setTimeout(() => {
        runMonitor.saveTestCaseSteps().catch((err: any) => {
          console.error('[RecordingComplete] saveTestCaseSteps failed:', err);
        });
      }, 300);
    };
    // Before inserting recorded steps, unlock all previously locked steps so
    // the new steps can be edited/saved. UnlockStep cascades (unlocks the given
    // step and all subsequent steps), so unlocking the first locked step is enough.
    const lockedSteps = runMonitor.stepLockStatus?.LockedSteps ?? [];
    if (lockedSteps.length > 0) {
      const firstLockedStepNo = Math.min(...lockedSteps.map(s => s.StepNo));
      runMonitor.handleUnlockStep(firstLockedStepNo).finally(() => {
        insertStepsAndPersist();
      });
    } else {
      insertStepsAndPersist();
    }
  }, [stepEditor, runMonitor]);

  // P-Fix-RecordingCompleteGuard: clear the guard when the user explicitly
  // switches views. This is the ONLY place the guard is cleared during normal
  // operation (besides new run / case change). After clearing, refreshPage()
  // runs once to sync run results from DB.
  const handleViewSwitch = useCallback((view: 'edit' | 'run') => {
    if (recordingCompletingRef.current) {
      recordingCompletingRef.current = false;
      // After clearing guard, refresh to get latest run results from DB.
      refreshPage();
    }
    runMonitor.setCurrentView(view);
  }, [runMonitor, refreshPage]);

  const recordingPoller = useRecordingPoller({
    runGuid: recordingRunGuid,
    enabled: recordingEnabled,
    testCaseId: detail.Id,
    testName: detail.TestName,
    environmentId: currentEnvironmentId,
    onRecordingComplete: handleRecordingComplete,
    recordingCompletingRef,
    onCaseAborted: useCallback(() => {
      // After abort API is called, close the recording panel.
      // P-Fix-RecordingGuard: when the guard is active (user already clicked
      // Complete and is reviewing recorded steps in edit view), do NOT clear
      // the guard or call refreshPage(). refreshPage() would overwrite
      // selectTestCases with DB data (without recorded steps), and clearing
      // the guard would let justCompleted switch to run view.
      // The guard is cleared by: user view switch, new run, or case change.
      setRecordingEnabled(false);
      if (!recordingCompletingRef.current) {
        refreshPage();
      }
    }, [refreshPage]),
  });

  // 运行结束 → 关闭录制轮询
  // B5 fix: 只在 case 真正结束（Cancelled=3 或 Finished=4）时才重置 recordingEnabled
  // Running(2) 和 Recording(5) 时不重置，防止 getTestcaseDetail 与 getTestCaseRunResult 竞态导致误重置
  // 竞态修复：新 run 启动中（isRunLoading=true 或 isStartingRecordingRunRef=true）时旧 case 的 Finished 信号不应重置 recordingEnabled

  // P-Fix-RecordingGuard: disable Run buttons while recording modal is open.
  // Root cause: when a new runGuid arrives (user clicks Run during Recording),
  // useRecordingPoller's runGuid-change effect force-closes the modal (setShowModal(false)),
  // abandoning the in-progress recording session. Forcing the user to dismiss the
  // recording modal first prevents this race.
  const runFromStartDisabled =
    runMonitor.isRunActionLocked || isLockScriptMode || recordingPoller.showModal;
  useEffect(() => {
    const finished = runMonitor.aiAndUserMessage?.Finished;
    const runStatus = detail.RunStatus;
    if (finished && (runStatus === 3 || runStatus === 4)) {
      if (runMonitor.isRunLoading || isStartingRecordingRunRef.current) {
        return;
      }
      setRecordingEnabled(false);
    }
  }, [runMonitor.aiAndUserMessage?.Finished, detail.RunStatus, runMonitor.isRunLoading]);

  // 切换 case → 重置录制状态
  useEffect(() => {
    setRecordingEnabled(false);
    recordingCompletingRef.current = false;
    recordingPoller.resetRecordingState();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [testCaseId]);

  // "Run From Start with Recording" — 启用录制模式 + 调用现有 handleRunFromStart
  // "Run with Recording" — separate function from Run Standard.
  // Uses runStepsWithRecording() (no params) to guarantee EnableRecording: true.
  const handleRunStandardWithRecording = useCallback(async () => {
    isStartingRecordingRunRef.current = true;  // Race guard: prevent old case Finished signal from resetting
    setRecordingEnabled(true);
    message.info({ content: 'Starting standard run with recording enabled...', duration: 3 });
    try {
      await runMonitor.runStepsWithRecording();
    } finally {
      isStartingRecordingRunRef.current = false;  // runSteps returns after aiAndUserMessage updated to new case
    }
  }, [runMonitor]);

  const variablePanel = useVariablePanel({ currentSuiteId });

  useEffect(() => {
    setSelectTestCases([{ Id: '', Tag: '', TestStepComplete: [] }]);
    stepEditor.resetStepEditorState();
    runMonitor.resetRunMonitorState();
  }, [testCaseId]);

  // Run From Start success: clear selectTestCases so edit view (StepEditor) gets
  // repopulated from the fresh runDetail returned by refreshPage().
  // Without this, the L269 early-return guard keeps showing stale step content.
  useEffect(() => {
    if (runMonitor.runMode === 'fromStart' && runMonitor.runPhase === 'waiting') {
      setSelectTestCases([{ Id: '', Tag: '', TestStepComplete: [] }]);
    }
  }, [runMonitor.runMode, runMonitor.runPhase]);

  useEffect(() => {
    if (!testCaseId || String(detail?.Id) !== String(testCaseId)) return;
    const steps = Array.isArray(runDetail?.Steps) ? runDetail.Steps : [];
    setSelectTestCases((prev) => {
      // P-Fix-RecordingCompleteGuard: when recording is completing (user
      // clicked Complete, steps are being fetched/inserted), DO NOT overwrite
      // selectTestCases with DB data — the recorded steps are only in local
      // state and haven't been persisted yet. Overwriting would wipe them.
      if (recordingCompletingRef.current) return prev;
      // P-Fix-RunViewEditViewSync: always refresh selectTestCases[0] when runDetail
      // provides fresh steps. The previous early-return guard prevented refresh
      // after Run Standard, leaving edit view stale (step_no / action out of sync
      // with DB), which caused step number mismatches between edit view and
      // run view / trace. Safe because Run Standard calls saveTestCaseSteps first,
      // so DB (and runDetail.Steps) already reflects user edits. We only skip
      // when steps is empty (no data to populate).
      if (!steps || steps.length === 0) return prev;
      const next = [...prev];
      const first = next[0] ?? { Id: '', Tag: '', TestStepComplete: [] };
      next[0] = { ...first, TestStepComplete: steps };
      return next;
    });
    // Fix B: the editor now displays what was just loaded (from the runDetail
    // fetch) — that IS the baseline the freshness guard compares against.
    if (!recordingCompletingRef.current) {
      runMonitor.setEditorStepsBaseline(steps);
    }
  }, [runDetail, testCaseId, detail?.Id]);

  useEffect(() => { setFormValues(detail); }, [detail]);

  useEffect(() => {
    if (detail) {
      setOriginalTestCaseData({
        Id: detail.Id, TestId: detail.TestId, TestName: detail.TestName,
        Module: detail.Module, Priority: detail.Priority, TestCaseDetail: detail.TestCaseDetail,
        ExpectedResult: detail.ExpectedResult, TestPhase: detail.TestPhase,
        Preconditions: detail.Preconditions, Role: detail.Role,
      });
    }
  }, [detail]);

  useEffect(() => {
    const fetchCaseList = async () => {
      const suiteId = currentSuiteId;
      const envId = runMonitor.environmentId;
      if (!suiteId || !envId || !testCaseId) return;
      try {
        const res = await GetSuiteTestCasePageListWithTestStep({
          pageSize: 100, pageIndex: 1, sort: "Id", sortType: "desc", totalCount: 0,
          testCaseIds: [], testId: "", projectId: getSelectedProject(), suiteId: suiteId,
          teststep: "", testCaseName: "", isAutomation: "", module: "", priority: "",
          status: "", testDateStart: "", testDateEnd: "", runResult: "", libraryId: "",
          environmentId: envId,
        });
        const data = res.data?.Data as TestCaseItem[] | undefined;
        if (res.data?.Tag === 1 && Array.isArray(data)) {
          const ids = data.map(item => item.Id);
          setTestCaseIdList(ids);
          setCurrentIndexInSuite(ids.indexOf(testCaseId));
        }
      } catch (err) { console.error('Failed to load test case list', err); message.error('Failed to load test case list'); }
    };
    fetchCaseList();
  }, [testCaseId, runMonitor.environmentId, currentSuiteId]);

  useEffect(() => {
    if (testCaseId && testCaseIdList.length > 0) {
      setCurrentIndexInSuite(testCaseIdList.indexOf(testCaseId));
    }
  }, [testCaseId, testCaseIdList]);

  useEffect(() => {
    const fetchAccountList = async () => {
      if (!runMonitor.environmentId) return;
      try {
        const projectId = getSelectedProject();
        const response = await GetPageListJsonAgentAccountSecret({ projectId, environmentId: runMonitor.environmentId, pageSize: 999, pageIndex: 1 });
        if (response?.data?.Data) { setAccountList(response.data.Data); }
        else { setAccountList([]); }
      } catch (error) { console.error('获取账号列表失败:', error); setAccountList([]); }
    };
    fetchAccountList();
  }, [runMonitor.environmentId]);

  useEffect(() => { stepEditor.fetchIntents(); }, [testCaseId]);

  useEffect(() => {
    if (needsRefresh) { refreshPage(); setNeedsRefresh(false); }
  }, [needsRefresh]);

  const goToPrevCase = (e: React.MouseEvent) => {
    e.stopPropagation();
    const suiteId = currentSuiteId;
    if (currentIndexInSuite > 0) {
      navigate(buildCaseDetailUrl({
        caseId: testCaseIdList[currentIndexInSuite - 1],
        projectId: getSelectedProject(),
        suiteId,
        environmentId: currentEnvironmentId || runMonitor.environmentId,
      }), { replace: true });
    } else { message.info('Already the first test case'); }
  };

  const goToNextCase = (e: React.MouseEvent) => {
    e.stopPropagation();
    const suiteId = currentSuiteId;
    if (currentIndexInSuite >= 0 && currentIndexInSuite < testCaseIdList.length - 1) {
      navigate(buildCaseDetailUrl({
        caseId: testCaseIdList[currentIndexInSuite + 1],
        projectId: getSelectedProject(),
        suiteId,
        environmentId: currentEnvironmentId || runMonitor.environmentId,
      }), { replace: true });
    } else { message.info('Already the last test case'); }
  };

  const toggleCaseInfoExpanded = () => { setIsCaseInfoExpanded((prev) => !prev); };

  // Reuses the left mediaSource.ScreenShortList Carousel (same logic as the
  // RunMonitor progress bar at RunMonitor.tsx L113-118). Clicking a step row in
  // RunResultsPanel jumps the Carousel to that step's first screenshot.
  const handleJumpToStepScreenshot = (stepNo: number) => {
    // Unified index lookup (spec step-driven-page-design): single function
    // for both run and edit views. Returns null when step has no screenshot.
    const idx = getStepScreenshotIndex(runMonitor.stepScreenshots, stepNo);
    if (idx !== null) {
      runMonitor.setCurrentCarouselIndex(idx);
      runMonitor.carouselRef.current?.goTo(idx);
    }
  };

  const {
    handleExportCaseInfoExcel,
    handleSettingsSave,
    handleBatchAddToSuite,
    getBatchFormFields,
    handleSaveData,
    handleDelete,
    goBackPage,
    handleConfirm,
    handleExportStandard,
    handleInputChange,
    handleConfirmModalClose,
    handleViewModalClose,
    handleTableModalClose,
    handleMCPToolsModalCancel,
  } = useTestCaseActions({
    formValues,
    setFormValues,
    detail,
    stepEditor,
    runMonitor,
    recordingEnabled,
    setRecordingEnabled,
    refreshPage,
    navigate,
    currentSuiteId,
    currentEnvironmentId,
    testCaseId,
    setIsModalOpen,
    setSettingsDrawerVisible,
    setIsBatchModalVisible,
    setConfirmModalVisible,
    setViewModalVisible,
    setWriteBackModalVisible,
    setIsTableModalVisible,
    setIsMCPToolsModalVisible,
    setDrawerInitialValues,
    setBatchFormValues,
    batchFormValues,
    setOriginalTestCaseData,
    setNeedsRefresh,
    suiteOptions,
    originalTestCaseData,
    getSelectedProject,
  });

  return (
    <div className="test-case-page">
      <TestCaseToolbar
        detail={detail}
        runDetail={runDetail}
        hasFailedStep={runMonitor.hasFailedStep}
        onBack={goBackPage}
        onPrev={goToPrevCase}
        onNext={goToNextCase}
        currentIndexInSuite={currentIndexInSuite}
        testCaseIdList={testCaseIdList}
        onConfirm={handleConfirm}
        onExport={handleExportCaseInfoExcel}
        isLockScriptMode={isLockScriptMode}
        onOpenTrace={() => setExecTraceVisible(true)}
        onOpenAlias={() => setAliasListVisible(true)}
        onOpenDna={() => setDnaListVisible(true)}
        onOpenDebugInfo={onOpenDebugInfo ?? (() => {})}
        debugInfoUnreadCount={debugInfoUnreadCount}
      />

      <TestCaseHarnessBar
        caseId={detail?.Id}
        suiteId={currentSuiteId}
        projectId={getSelectedProject()}
        hasFailedStep={runMonitor.hasFailedStep}
        totalStepsCount={runMonitor.displaySteps.length}
        onHarnessTriggered={refreshPage}
        onHarnessStepsReloaded={reloadEditorStepsFromDb}
      />

      <TestCaseInfoSection
        formValues={formValues}
        handleInputChange={handleInputChange}
        handleConfirm={handleConfirm}
        handleExportStandard={handleExportStandard}
        isCaseInfoExpanded={isCaseInfoExpanded}
        toggleCaseInfoExpanded={toggleCaseInfoExpanded}
        caseInfoLeftColRef={caseInfoMeasurements.caseInfoLeftColRef}
        caseInfoContentRef={caseInfoMeasurements.caseInfoContentRef}
        expectedTextareaHeightPx={caseInfoMeasurements.expectedTextareaHeightPx}
        expandedPairHeightPx={caseInfoMeasurements.expandedPairHeightPx}
        expandedTestStepHeightPx={caseInfoMeasurements.expandedTestStepHeightPx}
        expandedNameModuleInputHeightPx={caseInfoMeasurements.expandedNameModuleInputHeightPx}
        expandedPriorityRoleInputHeightPx={caseInfoMeasurements.expandedPriorityRoleInputHeightPx}
        isRunActionLocked={runMonitor.isRunActionLocked}
        isRunLoading={runMonitor.isRunLoading}
        isBatchRun={runMonitor.isBatchRun}
        isLockScriptMode={isLockScriptMode}
        runFromStartDisabled={runFromStartDisabled}
        autoStepLock={runMonitor.autoStepLock}
        handleAutoStepLockChange={runMonitor.handleAutoStepLockChange}
        handleForceCancelRun={runMonitor.handleForceCancelRun}
        displaySteps={runMonitor.displaySteps}
        writeBackDisabled={writeBackDisabled}
        writeBackStatus={writeBackStatus}
        allStepsPassed={allStepsPassed}
        isRunFinished={runMonitor.aiAndUserMessage?.Finished ?? false}
        recordingEnabled={recordingEnabled}
        setRecordingEnabled={setRecordingEnabled}
        recordingShowModal={recordingPoller.showModal}
        handleRunStandardWithRecording={handleRunStandardWithRecording}
        setIsRunLaunching={setIsRunLaunching}
        onRunFromStart={() => {
          setSelectTestCases([{ Id: '', Tag: '', TestStepComplete: [] }]);
          handleConfirm('Run');
        }}
        onRunStandard={() => { runMonitor.runSteps(); }}
        resetStepEditorState={stepEditor.resetStepEditorState}
        clearRecordingCompletingGuard={() => { recordingCompletingRef.current = false; }}
        isGlobalVariableModalVisible={variablePanel.isGlobalVariableModalVisible}
        openGlobalVariableModal={variablePanel.openGlobalVariableModal}
        closeGlobalVariableModal={variablePanel.closeGlobalVariableModal}
        variablePanelCurrentSuiteId={variablePanel.currentSuiteId}
        onOpenAiSuggestion={() => setAiSuggestionVisible(true)}
      />

      <TestCaseLayout
        layoutResize={layoutResize}
        runMonitor={runMonitor}
        stepEditor={stepEditor}
        detail={detail}
        testCaseId={testCaseId}
        selectTestCases={selectTestCases}
        setSelectTestCases={setSelectTestCases}
        accountList={accountList}
        isLockScriptMode={isLockScriptMode}
        isRunLaunching={isRunLaunching}
        writeBackStatus={writeBackStatus}
        handleViewSwitch={handleViewSwitch}
        handleJumpToStepScreenshot={handleJumpToStepScreenshot}
        onOpenDebugInfo={onOpenDebugInfo ?? (() => {})}
        setExecTraceVisible={setExecTraceVisible}
        setSelectedMcpToolId={setSelectedMcpToolId}
        setIsMCPToolsModalVisible={setIsMCPToolsModalVisible}
      />

      <StepDetailsModal visible={isTableModalVisible} tableData={tableData} onClose={handleTableModalClose} />

      <CustomModal visible={isModalOpen} title="Really Delete？" content="The project test case suites will be deleted" onCancel={() => setIsModalOpen(false)} onConfirm={handleDelete} />

      <SettingDrawer visible={settingsDrawerVisible} onClose={() => setSettingsDrawerVisible(false)} onSave={handleSettingsSave} shouldShowExtra={false} initialValues={drawerInitialValues as DrawerFormValues}
        onUpload={() => { message.success('File uploaded successfully'); }} onDownload={() => { message.success('File downloaded successfully'); }} />

      <BatchActionModal title="Associate Suite" visible={isBatchModalVisible} onOk={handleBatchAddToSuite} onCancel={() => { setIsBatchModalVisible(false); }} confirmText="Confirm" fields={getBatchFormFields()} values={batchFormValues} onChange={(values) => setBatchFormValues(values as any)} />

      <DetailModal visible={confirmModalVisible} onCancel={() => { handleConfirmModalClose(); if (needsRefresh) { refreshPage(); setNeedsRefresh(false); } }} caseTempId={detail.Id} pageSource="main" originalTestCaseData={originalTestCaseData}
        onSaveData={async (data) => { const success = await handleSaveData(data); if (success) { refreshPage(); } return success; }} />

      <ViewModal visible={viewModalVisible} onCancel={() => { handleViewModalClose(); }} caseTempId={detail.Id} pageSource="main" originalTestCaseData={originalTestCaseData}
        onSaveData={async (data) => { const success = await handleSaveData(data); if (success) { refreshPage(); } return success; }} />

      <WriteBackReviewModal visible={writeBackModalVisible} testCaseId={detail.Id || ''} suiteId={currentSuiteId} onCancel={() => setWriteBackModalVisible(false)} onSuccess={() => { refreshPage(); }} />

      <MCPToolsModal visible={isMCPToolsModalVisible} onCancel={handleMCPToolsModalCancel} defaultSelectedToolId={selectedMcpToolId} allMcptool={0} caseId={testCaseId || (detail?.Id != null ? String(detail.Id) : undefined)} />

      {(recordingEnabled || recordingPoller.showModal || recordingPoller.isRecordingInProgress) && (
        <TestCaseRecordingPanel
          recordingEnabled={recordingEnabled}
          showModal={recordingPoller.showModal}
          isRecordingInProgress={recordingPoller.isRecordingInProgress}
          triggerType={recordingPoller.triggerType}
          triggerStepNo={recordingPoller.triggerStepNo}
          modalContent={recordingPoller.modalContent}
          isPausing={recordingPoller.isPausing}
          isAborting={recordingPoller.isAborting}
          isStartingRecording={recordingPoller.isStartingRecording}
          isStoppingRecording={recordingPoller.isStoppingRecording}
          pauseRequested={recordingPoller.pauseRequested}
          otherActiveRecordings={recordingPoller.otherActiveRecordings}
          handlePause={recordingPoller.handlePause}
          handleAbortCase={recordingPoller.handleAbortCase}
          handleSkip={recordingPoller.handleSkip}
          handleStartRecording={recordingPoller.handleStartRecording}
          handleStopRecording={recordingPoller.handleStopRecording}
          handleCancelRecording={recordingPoller.handleCancelRecording}
        />
      )}

      <ExecutionTracePanel runGuid={runMonitor.aiAndUserMessage?.RunGuid ?? detail.RunGuid ?? null} runBatchGuid={runMonitor.aiAndUserMessage?.RunBatchGuid ?? null} visible={execTraceVisible} onClose={() => setExecTraceVisible(false)} testStepComplete={runMonitor.displaySteps} />

      <ElementAliasListPage projectId={String(getSelectedProject() || 0)} visible={aliasListVisible} onClose={() => setAliasListVisible(false)} />

      <ElementDnaListPage project="testing_coworker" visible={dnaListVisible} onClose={() => setDnaListVisible(false)} />

      <AiSuggestionModal
        visible={aiSuggestionVisible}
        onClose={() => setAiSuggestionVisible(false)}
        testCaseName={detail?.TestName || ''}
        testCaseId={detail?.Id || null}
        suiteId={currentSuiteId || null}
      />
    </div>
  );
};

export default TestCasePage;
