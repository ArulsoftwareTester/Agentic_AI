import React, { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import { message, Modal } from 'antd';
import type { suiteDetail, TestResult, StepLockStatusResult, StepLockInfo, PreprocessInfo, RunResultVO } from '@/types/suite';
import {
  cancelRunTestcase,
  createTestCaseMonitorRun,
  createTestCaseMonitorRunWithRecording,
  getTestCaseRunResult,
  getExecutionTraceByRunGuid,
  createTestCaseStandardRun,
  setAutoStepLock,
  unlockStep,
  getStepLockStatus,
  syncVariablesFromSteps,
  createOrUpdateTest,
  downLoadTestCaseQuery,
  fetchGhostHint,
  getTestCaseVariableContracts,
  getTestCaseStepsJson,
} from '@/api/projectApi';
import type { GhostHint, TestCaseVariableContract } from '@/api/projectApi';
import { getIntentHints } from '@/api/harnessService';
import { getStepVariableContractType } from './useStepEditor';
import { buildSaveStepWithoutVariables } from './tscVariableAdapter';
import { buildCopilotRunReport, selectCopilotProgressTraces } from '@/utils/copilotRunProgress';

const initialRunResult: TestResult = {
  Started: false,
  TestStepsOptimized: false,
  ScriptGenerated: false,
  VideoSaved: false,
  Finished: false,
  StepsDetail: [],
  ScreenShortList: [],
  Steps: [],
  VideoUrl: ""
};

const SCREENSHOT_ZOOM_MIN = 0.5;
const SCREENSHOT_ZOOM_MAX = 3;
const SCREENSHOT_ZOOM_STEP = 0.25;

/**
 * P1-2 平台提交映射：详情页路由平台（GetTestcase PlatformInt：0=Web/1=Android/2=iOS）
 * → CreateOrUpdateTestcase 的 platform（0-4 语义：0=Web/未指定=不修改，1/2=Android→"app"，3/4=iOS→"ios"）。
 * 关键：路由语义的 2（iOS）必须映射为输入 3（iOS），不可把 2 当输入传（2=Android）。
 */
const toInputPlatform = (routePlatform?: number): number => {
  if (routePlatform === 1) return 1;
  if (routePlatform === 2) return 3;
  return 0;
};

/**
 * Unified step → Carousel index lookup (spec step-driven-page-design §4).
 * Returns the index of the first screenshot for the given step number in the
 * flattened mediaSource.ScreenShortList, or null when the step has no
 * screenshots. All linkage points (progress blocks, step rows, jump handlers)
 * call this single function to avoid divergent index calculations.
 */
export function getStepScreenshotIndex(
  stepScreenshots: Array<{ stepNo: number; urls: string[] }>,
  stepNo: number,
): number | null {
  let index = 0;
  for (const s of stepScreenshots) {
    if (s.stepNo === stepNo) {
      return s.urls.length > 0 ? index : null;
    }
    index += s.urls.length;
  }
  return null; // stepNo not found or no screenshots
}

export type StepScreenshotEntry = { stepNo: number; urls: string[] };

/** Backend returns PascalCase ScreenShortUrls; accept camelCase for compat. */
export function getStepScreenShortUrls(
  step: { ScreenShortUrls?: string[]; screenShortUrls?: string[] } | undefined,
): string[] {
  const urls = step?.ScreenShortUrls ?? step?.screenShortUrls;
  return Array.isArray(urls) ? urls : [];
}

/** P-Fix-StepOffset: exported so RunResultsPanel can apply the same auxiliary-step
 * filtering as displaySteps. Without this, RunResultsPanel's render loop would
 * use contiguous step numbers (1,2,3...) that don't match displaySteps' original
 * step_no values when auxiliary steps are filtered. */
export function isAuxiliaryStepAction(action: string): boolean {
  if (!action) return false;
  const lower = action.toLowerCase().trim();
  if (lower.includes('workflow formatted prompt words')) return true;
  if (lower.startsWith('start')) return true;
  if (lower.includes('login')) return true;
  if (lower.startsWith('end')) return true;
  // P-Fix-StepOffset: sync with backend StepClassificationHelper.IsPageLoadWaitStep.
  // Backend filters "wait for page to load" steps from StepsDetail; if frontend
  // doesn't match, displaySteps and StepsDetail will have different lengths →
  // index misalignment → wrong pass/fail colors on the progress bar.
  const hasWait = lower.includes('wait');
  const hasPage = lower.includes('page');
  const hasLoad = lower.includes('load');
  const hasActionVerb = lower.includes('click') || lower.includes('select')
    || lower.includes('fill') || lower.includes('navigate') || lower.includes('verify');
  if (hasWait && hasPage && hasLoad && !hasActionVerb) return true;
  return false;
}

/**
 * Fix B (IntentHint-modal chain): canonical signature of a step list —
 * semantic fields only (step_no + action), joined with '|'. Field-shape
 * noise (extra properties, casing, variable fields) is deliberately ignored
 * so cosmetic differences do not trigger the save-freshness guard.
 * Exported as a pure function for unit tests.
 */
export function canonicalStepSignature(steps: unknown): string {
  if (!Array.isArray(steps)) return '';
  return steps
    .map((s: any) => `${(s?.step_no ?? '').toString()}:${(s?.action ?? '').toString()}`)
    .join('|');
}

/**
 * Fix B (IntentHint-modal chain): return marker for saveTestCaseSteps when the
 * user declined to overwrite externally-updated DB steps. Callers abort the
 * current flow (Run Standard / Save) instead of continuing with stale steps.
 */
export const STALE_STEPS_CANCELLED = '__staleStepsCancelled';

/**
 * Task 6.2: Build the save payload object for a single step.
 * Extracted as a pure function so the screenshotUrl persistence can be unit-tested
 * without mocking the entire useRunMonitor hook or its API dependencies.
 *
 * Phase B: variable contracts (parameter, contractType, originalValue) are no
 * longer serialized into the TSC save payload — they live in the
 * TestCaseVariable table and are synced via syncVariablesFromSteps /
 * TestCaseVariable APIs. This function delegates the variable-stripped
 * payload to buildSaveStepWithoutVariables, then re-attaches the
 * non-variable fields (LockedStepScript, McpToolCallName) that belong to
 * inline-input-type and must remain on the TSC JSON.
 *
 * The contractType parameter is retained in the signature for backward
 * compatibility with existing callers and unit tests, but is no longer
 * emitted into the payload.
 *
 * @param step   source step (may contain screenshotUrl for recorded steps)
 * @param globalStepNo  1-based global step number across all cases
 * @param _contractType  variable contract type (0/1/2) — unused in Phase B,
 *                       kept for signature compatibility
 * @returns serialized step object for the Steps base64 payload
 */
export function buildSaveStep(
  step: { action?: string; expectation?: string; parameter?: string; originalValue?: string; OriginalValue?: string; screenshotUrl?: string; record_intenthint?: string; LockedStepScript?: string; McpToolCallName?: string; mcpToolCallName?: string },
  globalStepNo: number,
  _contractType: number | string,
): {
  step_no: number;
  action: string;
  expectation: string;
  screenshotUrl: string;
  record_intenthint?: string;
  LockedStepScript?: string;
  McpToolCallName?: string;
} {
  // Phase B: exclude variable fields from TSC save payload.
  // Delegate the variable-stripped payload to buildSaveStepWithoutVariables
  // (step_no, action, expectation, screenshotUrl, record_intenthint), then
  // override with caller-managed globalStepNo + normalized empty strings and
  // re-attach the non-variable fields (LockedStepScript, McpToolCallName) that
  // belong to inline-input-type and must still be persisted on the TSC JSON.
  const base = buildSaveStepWithoutVariables(step as any);
  return {
    ...base,
    step_no: globalStepNo,
    action: step.action || '',
    expectation: step.expectation || '',
    // Task 6.2: persist screenshotUrl so recorded screenshots survive save → refresh.
    // Previously this field was missing, causing screenshots to be lost after save.
    screenshotUrl: step.screenshotUrl || '',
    // P-Fix-IntentHintLoss: persist recorder-captured record_intenthint (snake_case).
    // Without this, every Save clears this field from TestStepComplete → FastPath
    // merge has no recorded_locator to inject → FastPath falls back to cached
    // capability selectors (stale) → step fails. This was the root cause of
    // "Step 8 used to be smooth, now it times out".
    //
    // snake_case key matches OrchestratorStepParser's s["record_intenthint"]
    // lookup exactly — no Newtonsoft case-insensitive fallback needed.
    record_intenthint: step.record_intenthint || '',
    LockedStepScript: step.LockedStepScript || '',
    McpToolCallName: step.McpToolCallName || step.mcpToolCallName || '',
  };
}

interface UseRunMonitorParams {
  detail: suiteDetail;
  runDetail: TestResult;
  testCaseId: string | undefined;
  currentSuiteId: string | undefined;
  currentEnvironmentId: string | undefined;
  selectTestCases: any[];
  setSelectTestCases: React.Dispatch<React.SetStateAction<any[]>>;
  formValues: suiteDetail;
  setFormValues: React.Dispatch<React.SetStateAction<suiteDetail>>;
  refreshPage: () => void;
  /**
   * P-Fix-RecordingCompleteGuard: when true, suppress refreshPage() calls
   * and setCurrentView('run') transitions. Set by useRecordingPoller when
   * the user clicks "Complete"; cleared by handleRecordingComplete after
   * recorded steps are persisted to DB.
   */
  recordingCompletingRef?: React.MutableRefObject<boolean>;
  /**
   * Fix B (IntentHint-modal chain): reload the StepEditor steps from
   * TestCase.TestStepComplete. Invoked when the user declines the
   * save-freshness confirm (editor snapshot older than DB), so the editor
   * converges to the DB state instead of staying stale.
   */
  reloadStepsFromDb?: () => Promise<void> | void;
}

export function useRunMonitor({
  detail,
  runDetail,
  testCaseId,
  currentSuiteId,
  currentEnvironmentId,
  selectTestCases,
  setSelectTestCases: _setSelectTestCases,
  formValues,
  setFormValues: _setFormValues,
  refreshPage,
  recordingCompletingRef,
  reloadStepsFromDb,
}: UseRunMonitorParams) {
  const [hasRunData, setHasRunData] = useState<boolean>(false);
  const [aiAndUserMessage, setAiAndUserMessage] = useState<TestResult>(runDetail);
  const intervalRef = useRef<NodeJS.Timeout | null>(null);
  const isFetchingRef = useRef(false);
  const [currentVideoUrl, setCurrentVideoUrl] = useState<string>();
  const [currentCarouselIndex, setCurrentCarouselIndex] = useState(0);
  const [mediaMode, setMediaMode] = useState<'screenshot' | 'video'>('screenshot');
  const [screenshotScale, setScreenshotScale] = useState(1);
  const [videoLoading, setVideoLoading] = useState(false);
  const [isRunActionLocked, setIsRunActionLocked] = useState<boolean>(false);
  const [isRunLoading, setIsRunLoading] = useState<boolean>(false);
  const [currentView, setCurrentView] = useState<'edit' | 'run'>('edit');
  // Phase B: variable contracts (parameter, contractType, originalValue) now live
  // in the suite-specific TestCaseVariable table instead of TSC JSON. This state
  // holds the contracts fetched from GET /TestCaseVariable/GetContracts and is the
  // single source of truth for building VariableContracts payloads (saveTestCaseSteps
  // and runStepsInternal). Do NOT read variable fields from TSC step.parameter.
  const [testCaseVariableContracts, setTestCaseVariableContracts] = useState<TestCaseVariableContract[]>([]);
  const testCaseVariableContractsRef = useRef<TestCaseVariableContract[]>([]);
  useEffect(() => { testCaseVariableContractsRef.current = testCaseVariableContracts; }, [testCaseVariableContracts]);

  const screenName = detail.ScreenName ?? null;
  const isBatchRun = screenName === 4;
  const isSiteAwareRun = screenName === 2;
  const runSourceLabel = isBatchRun ? 'BatchRun' : isSiteAwareRun ? 'SiteAware' : 'Single Run';
  const runSourceColor = isBatchRun ? '#722ed1' : isSiteAwareRun ? '#fa8c16' : '#1890ff';
  const [runPhase, setRunPhase] = useState<'idle' | 'saving' | 'preprocessing' | 'submitting' | 'waiting'>('idle');
  const runPhaseRef = useRef(runPhase);
  runPhaseRef.current = runPhase;
  const aiAndUserMessageRef = useRef(aiAndUserMessage);
  aiAndUserMessageRef.current = aiAndUserMessage;

  // P-Fix-WaitingPhaseRecovery: reset waiting timer when entering 'waiting' phase.
  // This tracks how long the spinner has been spinning with RunGuid mismatch,
  // enabling a refreshPage() fallback after WAITING_PHASE_TIMEOUT_MS.
  useEffect(() => {
    if (runPhase === 'waiting') {
      waitingStartedAtRef.current = Date.now();
    } else {
      waitingStartedAtRef.current = null;
    }
  }, [runPhase]);

  // P-Fix-RunGuidLost: persist RunGuid to sessionStorage so the Trace button
  // and recording poller can still function if the backend returns null RunGuid
  // (e.g., environmentId mismatch on page reopen). The backend fallback in
  // GetEntity should handle most cases, but this is a defense-in-depth safeguard.
  useEffect(() => {
    const runGuid = aiAndUserMessage?.RunGuid;
    const tcId = detail?.Id;
    if (runGuid && tcId) {
      sessionStorage.setItem(`runGuid_${tcId}`, runGuid);
    }
  }, [aiAndUserMessage?.RunGuid, detail?.Id]);
  const [runMode, setRunMode] = useState<'standard' | 'fromStart' | null>(null);
  const [preprocessInfo, setPreprocessInfo] = useState<PreprocessInfo | null>(null);
  const [previewImageUrl, setPreviewImageUrl] = useState<string | null>(null);
  const [isMediaFullscreen, setIsMediaFullscreen] = useState(false);
  const [stepLockStatus, setStepLockStatusData] = useState<StepLockStatusResult | null>(null);
  const [autoStepLock, setAutoStepLockState] = useState<boolean>(true);
  const [environmentId, setEnvironmentId] = useState<string>(() => currentEnvironmentId || '');
  const [environmentName, setEnvironmentName] = useState<string>('');
  const [hasFailedStep, setHasFailedStep] = useState<boolean>(false);
  const stepRefs = useRef<(HTMLDivElement | null)[]>([]);
  const prevStepLockNosRef = useRef<Set<number>>(new Set());
  const prevRunDetailRef = useRef<TestResult>(runDetail);
  const videoRef = useRef<HTMLVideoElement>(null);
  const carouselRef = useRef<any>(null);
  const prevStartedRef = useRef<boolean>(false);
  const prevHadFailedStepRef = useRef<boolean>(false);
  const lastStepCountRef = useRef<number>(0);
  const prevScreenshotCountRef = useRef(0);
  const initialViewSetRef = useRef(false);
  // P-Fix-WaitingPhaseRecovery: track when 'waiting' phase started to detect
  // stuck spinner (RunGuid mismatch persists → API returns null RunGuid →
  // fetchData skips update → spinner forever). Root cause is fixed by
  // P-Fix-EnvBackfill + P-Fix-RunGuidSync, but this is a safety net for any
  // remaining edge cases. User feedback: "我手动刷新就出来了，这里之前一直好的".
  const waitingStartedAtRef = useRef<number | null>(null);
  const WAITING_PHASE_TIMEOUT_MS = 30000; // 30s: refreshPage fallback
  // Refs mirror state for async callbacks (fetchData polling) to read the latest
  // values without re-creating the callback on every state change.
  const isRunActionLockedRef = useRef(isRunActionLocked);
  useEffect(() => { isRunActionLockedRef.current = isRunActionLocked; }, [isRunActionLocked]);
  const currentCarouselIndexRef = useRef(currentCarouselIndex);
  useEffect(() => { currentCarouselIndexRef.current = currentCarouselIndex; }, [currentCarouselIndex]);

  const stopPolling = useCallback(() => {
    if (intervalRef.current) { clearInterval(intervalRef.current); intervalRef.current = null; }
  }, []);

  const playVideoWhenReady = useCallback(async (fromStart = false) => {
    const el = videoRef.current;
    if (!el) return;
    const tryPlay = async () => { try { await el.play(); } catch (err) { console.warn('Video play failed:', err); } };
    try {
      if (fromStart) { el.pause(); el.currentTime = 0; }
      if (el.readyState >= HTMLMediaElement.HAVE_FUTURE_DATA) { await tryPlay(); return; }
      await new Promise<void>((resolve, reject) => {
        const onCanPlay = () => { el.removeEventListener('canplay', onCanPlay); el.removeEventListener('error', onError); resolve(); };
        const onError = () => { el.removeEventListener('canplay', onCanPlay); el.removeEventListener('error', onError); reject(new Error('video load error')); };
        el.addEventListener('canplay', onCanPlay);
        el.addEventListener('error', onError, { once: true });
      });
      await tryPlay();
    } catch (err) { console.warn('Video play failed:', err); }
  }, []);

  const selectTestCasesRef = useRef(selectTestCases);
  selectTestCasesRef.current = selectTestCases;

  // Fix B (IntentHint-modal chain): canonical signature of the steps as they
  // were when the editor last KNEW the DB state (loaded from DB / after a
  // successful save). saveTestCaseSteps compares the CURRENT DB signature
  // against this baseline: when they differ, an external writer (e.g. harness
  // re-standardization) changed the steps after the snapshot, and a blind
  // save would silently overwrite the harness output with stale editor steps
  // (the 2026-09-21 Bug B root cause).
  const editorStepsBaselineRef = useRef<string>('');

  /**
   * Fix B: update the editor baseline snapshot. Called when steps are loaded
   * from DB (testCasePage runDetail effect), after Fix A's harness-success
   * reload, and after a successful save (editor state == DB state again).
   */
  const setEditorStepsBaseline = useCallback((steps: unknown) => {
    editorStepsBaselineRef.current = canonicalStepSignature(steps);
  }, []);

  const runStepsRef = useRef<(() => Promise<void>) | null>(null);
  const runStepsWithRecordingRef = useRef<(() => Promise<void>) | null>(null);
  // Tracks which run mode was last used, so handleStuckRun auto-retry preserves the mode
  const lastRunModeRef = useRef<'standard' | 'recording'>('standard');

  // Spec: deprecate-run-from-start-for-harness — guard against concurrent
  // Modal.confirm invocations. If user double-clicks Run while a check modal
  // is already open, the second click reuses the in-flight promise instead of
  // stacking a second modal.
  const intentHintCheckInFlightRef = useRef<Promise<boolean> | null>(null);

  /**
   * Spec: deprecate-run-from-start-for-harness — IntentHint missingness check.
   * Called before Run From Start / Run Standard. If any step lacks IntentHint,
   * shows a 3-option dialog: "继续运行" / "先去 Re-harness" / "编辑 IntentHint".
   * Returns true when the user chooses to proceed (or when no IntentHint is missing);
   * returns false when the user cancels (chooses Re-harness or Edit IntentHint).
   *
   * Failure to fetch IntentHints is non-blocking: returns true so run is not
   * stuck by an API error. The banner in TestCaseHarnessBar is the persistent
   * reminder; this dialog is a speed bump at the moment of clicking Run.
   *
   * Concurrency: guarded by intentHintCheckInFlightRef — rapid double-clicks
   * reuse the in-flight promise rather than stacking multiple modals.
   */
  const checkIntentHintBeforeRun = useCallback(async (): Promise<boolean> => {
    // Reuse in-flight check to prevent modal stacking on rapid double-clicks
    if (intentHintCheckInFlightRef.current) {
      return intentHintCheckInFlightRef.current;
    }

    const runCheck = async (): Promise<boolean> => {
      if (!testCaseId) return true;
      try {
        const intentHints = await getIntentHints(testCaseId);
        const allSteps = selectTestCasesRef.current.flatMap(tc => tc.TestStepComplete || []);
        const displayStepsCount = allSteps.filter(s => !isAuxiliaryStepAction(s.action || '')).length;
        if (displayStepsCount === 0) return true; // No steps to check
        const missingCount = displayStepsCount - (intentHints?.length ?? 0);
        if (missingCount <= 0) return true; // All steps have IntentHint

        return new Promise<boolean>((resolve) => {
          const close = Modal.confirm({
            title: 'IntentHint 缺失 / IntentHint Missing',
            content: `IntentHint 缺失（${missingCount} 个步骤），可能导致提前失败。建议先 Re-harness 标准化。\n\nIntentHint missing for ${missingCount} step(s). Run may fail early. Consider Re-harness first.`,
            width: 560,
            okText: '继续运行 Continue',
            cancelText: '取消 Cancel',
            // useRunMonitor.ts is a .ts file — JSX not allowed. Use
            // React.createElement to build the footer with 3 buttons.
            footer: React.createElement('div', { style: { display: 'flex', justifyContent: 'flex-end', gap: 8 } },
              React.createElement('button', {
                className: 'ant-btn ant-btn-default',
                onClick: () => {
                  close.destroy();
                  resolve(false);
                  message.info('请点击页面顶部 "Re-harness This Case" 按钮 / Please click "Re-harness This Case" at the top');
                },
              }, '先去 Re-harness'),
              React.createElement('button', {
                className: 'ant-btn ant-btn-default',
                onClick: () => {
                  close.destroy();
                  resolve(false);
                  message.info('请点击页面顶部 "Edit IntentHint" 按钮编辑 / Please click "Edit IntentHint" at the top');
                },
              }, '编辑 IntentHint'),
              React.createElement('button', {
                className: 'ant-btn ant-btn-primary',
                onClick: () => {
                  close.destroy();
                  resolve(true);
                },
              }, '继续运行 Continue'),
            ),
            onCancel: () => resolve(false),
          });
        });
      } catch (err) {
        // API failure: don't block run
        console.warn('[checkIntentHintBeforeRun] Failed to fetch IntentHints:', err);
        return true;
      }
    };

    const promise = runCheck().finally(() => {
      intentHintCheckInFlightRef.current = null;
    });
    intentHintCheckInFlightRef.current = promise;
    return promise;
  }, [testCaseId]);

  const syncStepLocksFromRunResult = useCallback((latestRunResult: TestResult) => {
    if (!autoStepLock || !latestRunResult?.StepsDetail?.length) return;

    /* P-Fix-AutoStepLockIncremental (R3): Only sync locks for IN-PROGRESS runs.
     * Previously this function batch-synced ALL successful steps from any run,
     * including finished historical runs. When the user toggled AutoStepLock ON
     * after a run had already passed, all successful steps would instantly
     * appear as locked — the "batch lock" behavior the user complained about.
     *
     * New behavior:
     *   - Run in progress (Started && !Finished) → sync newly-completed steps
     *     (per-step incremental, matching backend AutoLockSingleStepAsync)
     *   - Run finished → SKIP (locks should have been written during run by backend;
     *     front-end lock status will be refreshed from server via applyServerStepLockStatus)
     *   - Run not started → SKIP (no steps to sync) */
    if (latestRunResult.Finished || !latestRunResult.Started) {
      return;
    }

    const totalStepCount = selectTestCasesRef.current.reduce((acc, testCase) => acc + (testCase.TestStepComplete?.length || 0), 0);
    const successLockedSteps: StepLockInfo[] = latestRunResult.StepsDetail
      .map((step: any, index: number) => {
        if (!step?.IsSuccess) return null;
        const testStepsText = String(step?.TestSteps || '');
        // P-Fix-StepOffset: prefer backend StepNo field (parsed from "9. " prefix),
        // fall back to regex parsing, then to index+1.
        const resolvedStepNo = step.StepNo
          || (testStepsText.match(/^\s*(\d+)\s*[.:：]/) ? Number(testStepsText.match(/^\s*(\d+)\s*[.:：]/)![1]) : 0)
          || (index + 1);
        if (!Number.isFinite(resolvedStepNo) || resolvedStepNo < 1 || resolvedStepNo > totalStepCount) return null;
        return { StepNo: resolvedStepNo, TestSteps: testStepsText, TestScript: '' };
      })
      .filter((item): item is StepLockInfo => item !== null);
    if (!successLockedSteps.length) return;
    setStepLockStatusData((prev) => {
      const mergedByStepNo = new Map<number, StepLockInfo>();
      (prev?.LockedSteps || []).forEach((step) => { mergedByStepNo.set(step.StepNo, step); });
      successLockedSteps.forEach((step) => { mergedByStepNo.set(step.StepNo, step); });
      const mergedLockedSteps = Array.from(mergedByStepNo.values()).sort((a, b) => a.StepNo - b.StepNo);
      const base = prev ?? {
        AutoStepLock: true,
        IsLockQuery: false,
        LockedStepCount: 0,
        TotalStepCount: totalStepCount,
        LockedSteps: [] as StepLockInfo[],
      };
      return {
        ...base,
        LockedStepCount: mergedLockedSteps.length,
        TotalStepCount: Math.max(base.TotalStepCount || 0, totalStepCount, mergedLockedSteps.length),
        LockedSteps: mergedLockedSteps,
      };
    });
  }, [autoStepLock]);

  const applyServerStepLockStatus = useCallback((serverStatus: StepLockStatusResult, preserveLocalOnEmpty: boolean = false) => {
    setStepLockStatusData((prev) => {
      if (!preserveLocalOnEmpty) return serverStatus;
      const serverLockedSteps = serverStatus?.LockedSteps || [];
      const localLockedSteps = prev?.LockedSteps || [];
      if (serverLockedSteps.length === 0 && localLockedSteps.length > 0) {
        return { ...serverStatus, LockedStepCount: localLockedSteps.length, TotalStepCount: Math.max(serverStatus.TotalStepCount || 0, prev?.TotalStepCount || 0), LockedSteps: localLockedSteps };
      }
      return serverStatus;
    });
  }, []);

  const fetchData = useCallback(async () => {
    if (isFetchingRef.current) return;
    isFetchingRef.current = true;
    try {
      let res = await getTestCaseRunResult({ TestCaseId: detail.Id, environmentId: environmentId, suiteId: currentSuiteId });
      if (res.data.Data) {
        const latestRunResult = res.data.Data;

        // Copilot owns the full mobile case, so its MCP actions arrive as
        // ExecutionTrace rows while the session is active and remain useful
        // after completion. Keep them available for the final run view too.
        if (latestRunResult.RunGuid) {
          try {
            const traceResponse = await getExecutionTraceByRunGuid(latestRunResult.RunGuid);
            const traces = traceResponse.data?.Data;
            if (Array.isArray(traces)) {
              latestRunResult.ExecutionTraces = selectCopilotProgressTraces(traces);
            }
          } catch {
            // The run-result poll remains authoritative; activity polling is best effort.
          }
        }

        // When runPhase is in a transition stage (saving/submitting/preprocessing/waiting),
        // guard against stale fetchData overwriting the new run's initial state.
        // BUT: if currentRunGuid is empty (run just started, RunGuid not yet set from API),
        // allow the overwrite — the old state was already reset by runSteps/handleRunFromStart,
        // so accepting fresh data is correct and safe.
        const currentRunGuid = aiAndUserMessageRef.current?.RunGuid;
        const isRunGuidMatch = !currentRunGuid || (latestRunResult.RunGuid === currentRunGuid);
        const isNewRunInProgress = ['saving', 'preprocessing', 'waiting', 'submitting'].includes(runPhaseRef.current);
        if (isNewRunInProgress && !isRunGuidMatch) {
          // P-Fix-WaitingPhaseRecovery: two recovery paths for RunGuid mismatch
          // during 'waiting' phase (root cause: backend RunGuid overwrite bug,
          // fixed by P-Fix-RunGuidSync, but safety net for edge cases).
          //
          // Path 1 (immediate): If API returns actual step data (StepsDetail.length > 0)
          // or Started=true, the run has objectively started — our local RunGuid is stale.
          // Accept the new data and transition out of 'waiting' immediately.
          // User feedback: "我手动刷新就出来了" — this automates that recovery.
          //
          // Path 2 (timeout fallback): If no step data and RunGuid mismatch persists
          // for > WAITING_PHASE_TIMEOUT_MS (30s), trigger refreshPage() to reload
          // case detail (which re-fetches with correct RunGuid from backend).
          const hasStepData = (latestRunResult.StepsDetail?.length ?? 0) > 0;
          const isStarted = !!latestRunResult.Started;
          const waitingElapsed = waitingStartedAtRef.current
            ? Date.now() - waitingStartedAtRef.current
            : 0;
          const isWaitingTimeout = waitingElapsed > WAITING_PHASE_TIMEOUT_MS;

          const mobileCaseStillRunning = Number(detail.PlatformInt) === 1
            && isStarted
            && !latestRunResult.Finished;
          if (runPhaseRef.current === 'waiting' && (hasStepData || isStarted)) {
            // Path 1: run has started, accept the data despite RunGuid mismatch
            setAiAndUserMessage(latestRunResult);
            if (!mobileCaseStillRunning) {
              setRunPhase('idle');
              setRunMode(null);
            }
            waitingStartedAtRef.current = null;
          } else if (runPhaseRef.current === 'waiting' && isWaitingTimeout
            && !mobileCaseStillRunning) {
            // Path 2: stuck in waiting too long, refresh to recover
            refreshPage();
            waitingStartedAtRef.current = null;
            setRunPhase('idle');
            setRunMode(null);
          }
          // else: truly stale data, skip update
        } else {
          setAiAndUserMessage(latestRunResult);
        }

        syncStepLocksFromRunResult(latestRunResult);

        const hasFailedNow = latestRunResult.StepsDetail?.some((s: any) => s.IsSuccess === false) ?? false;
        if (hasFailedNow && !prevHadFailedStepRef.current) {
          prevHadFailedStepRef.current = true;
          setHasFailedStep(true);
          refreshPage();
        } else if (hasFailedNow) {
          setHasFailedStep(true);
        } else if (latestRunResult.Finished) {
          setHasFailedStep(false);
        }

        // 只有当 RunGuid 匹配时，才认为当前运行有步骤结果或失败，可以切换 runPhase
        const isMobileCaseStillRunning = Number(detail.PlatformInt) === 1
          && latestRunResult.Started
          && !latestRunResult.Finished;
        if (isNewRunInProgress && isRunGuidMatch && latestRunResult.StepsDetail
          && latestRunResult.StepsDetail.length > 0 && !isMobileCaseStillRunning) {
          setRunPhase('idle'); setRunMode(null);
        }
        if (isNewRunInProgress && isRunGuidMatch && latestRunResult.FailurePhase
          && latestRunResult.Finished) {
          setRunPhase('idle'); setRunMode(null);
        }
        if (!latestRunResult.Finished && latestRunResult.Started) {
          const currentStepCount = (latestRunResult.StepsDetail || []).length;
          if (!prevStartedRef.current) {
            prevStartedRef.current = true;
            lastStepCountRef.current = currentStepCount;
            refreshPage();
          } else if (currentStepCount > lastStepCountRef.current) {
            lastStepCountRef.current = currentStepCount;
            refreshPage();
          }
          const stepsDetail = latestRunResult.StepsDetail || [];
          let lastCompletedIdx = -1;
          for (let i = stepsDetail.length - 1; i >= 0; i--) {
            if (stepsDetail[i].ActualResult && stepsDetail[i].ActualResult.trim() !== '') { lastCompletedIdx = i; break; }
          }
          if (lastCompletedIdx >= 0) {
            const scrollIdx = lastCompletedIdx;
            setTimeout(() => { const stepEl = stepRefs.current[scrollIdx]; if (stepEl) { stepEl.scrollIntoView({ behavior: 'smooth', block: 'center' }); } }, 100);
            // Step-driven: jump the left Carousel to the newly completed step's
            // screenshot so the media area advances in sync with step execution.
            // Only auto-follow while a run is active (isRunActionLocked) to avoid
            // hijacking the user's manual browsing after the run finishes.
            if (isRunActionLockedRef.current) {
              const targetStepNo = lastCompletedIdx + 1;
              const carouselIdx = getStepScreenshotIndex(stepScreenshotsRef.current, targetStepNo);
              if (carouselIdx !== null && carouselIdx !== currentCarouselIndexRef.current) {
                currentCarouselIndexRef.current = carouselIdx;
                setCurrentCarouselIndex(carouselIdx);
                carouselRef.current?.goTo(carouselIdx);
              }
            }
          }
        }
        if (latestRunResult.Finished) {
          setIsRunActionLocked(false);
          setIsRunLoading(false);
          setRunPhase('idle'); setRunMode(null);
          stopPolling();
          // P-Fix-RecordingCompleteGuard: skip refreshPage() when recording
          // is completing — the recorded steps are only in local state and
          // haven't been persisted to DB yet. refreshPage() would overwrite
          // them with DB data (without recorded steps).
          if (!recordingCompletingRef?.current) {
            refreshPage();
          }
        }
      }
    } finally { isFetchingRef.current = false; }
  }, [detail.Id, environmentId, currentSuiteId, syncStepLocksFromRunResult, applyServerStepLockStatus, stopPolling, refreshPage]);

  const startPolling = useCallback(() => {
    if (intervalRef.current) { clearInterval(intervalRef.current); intervalRef.current = null; }
    void fetchData();
    intervalRef.current = setInterval(fetchData, 2000);
  }, [fetchData]);

  useEffect(() => { return () => { if (intervalRef.current) { clearInterval(intervalRef.current); } }; }, []);

  useEffect(() => {
    if (mediaMode !== 'video' || !currentVideoUrl) return undefined;
    const handle = window.setTimeout(() => { void playVideoWhenReady(true); }, 120);
    return () => clearTimeout(handle);
  }, [mediaMode, currentVideoUrl, playVideoWhenReady]);

  useEffect(() => { setScreenshotScale(1); }, [currentCarouselIndex]);
  useEffect(() => { if (mediaMode !== 'video') setVideoLoading(false); }, [mediaMode]);

  useEffect(() => { setAutoStepLockState(detail.AutoStepLock ?? true); }, [detail.AutoStepLock]);

  useEffect(() => {
    const effectiveId = detail.Id || testCaseId;
    if (effectiveId && currentSuiteId) {
      getStepLockStatus({ testCaseId: effectiveId, suiteId: currentSuiteId }).then(res => {
        if (res.data?.Tag === 1) { applyServerStepLockStatus(res.data.Data, true); }
      }).catch(err => { console.error('Failed to fetch step lock status:', err); });
    }
  }, [detail.Id, detail.IsLockQuery, testCaseId, currentSuiteId, applyServerStepLockStatus]);

  // Phase B: fetch TestCaseVariable contracts for the (testCaseId, suiteId) pair.
  // These replace variable fields (parameter, contractType, originalValue) that
  // were stripped from TSC JSON. Fetched on mount and whenever testCaseId or
  // suiteId changes; consumed by saveTestCaseSteps (B11) and runStepsInternal (B16).
  useEffect(() => {
    const effectiveId = detail.Id || testCaseId;
    if (!effectiveId || !currentSuiteId) {
      setTestCaseVariableContracts([]);
      return;
    }
    let cancelled = false;
    getTestCaseVariableContracts(effectiveId, currentSuiteId).then(res => {
      if (cancelled) return;
      const data = res.data?.Data;
      if (Array.isArray(data)) {
        setTestCaseVariableContracts(data);
      } else {
        setTestCaseVariableContracts([]);
      }
    }).catch(err => {
      if (!cancelled) {
        console.error('Failed to fetch TestCaseVariable contracts:', err);
        setTestCaseVariableContracts([]);
      }
    });
    return () => { cancelled = true; };
  }, [detail.Id, testCaseId, currentSuiteId]);

  const refreshStepLockStatus = useCallback(async () => {
    const effectiveId = detail.Id || testCaseId;
    if (!effectiveId || !currentSuiteId) return;
    try {
      const res = await getStepLockStatus({ testCaseId: effectiveId, suiteId: currentSuiteId });
      if (res.data?.Tag === 1) applyServerStepLockStatus(res.data.Data, true);
    } catch (e) { console.error('refreshStepLockStatus failed', e); }
  }, [detail.Id, testCaseId, currentSuiteId, applyServerStepLockStatus]);

  useEffect(() => {
    // B5 fix: Recording(5) is also considered "running", ensuring isRunActionLocked=true and recording panel shown
    const isEffectivelyRunning = (detail.RunStatus === 2 || detail.RunStatus === 5) && runDetail.Started && !runDetail.Finished;
    const isRunningAwaitingStart = detail.RunStatus === 2 && !runDetail.Started;
    const isQueued = detail.RunStatus === 1 || detail.RunStatus === 4;

    // When runPhase is in a transition stage, runDetail may be stale (fetchDetail race).
    // At that point aiAndUserMessage was already set with the correct RunGuid by runSteps,
    // so it should not be overwritten by stale data.
    // Guard: runDetail.RunGuid must match the current running RunGuid to allow overwrite.
    // BUT: if currentRunGuid is empty (run just started, RunGuid not yet set from API),
    // allow the overwrite — the old state was already reset, so accepting fresh data is safe.
    const currentRunGuid = aiAndUserMessageRef.current?.RunGuid;
    const runDetailMatchesCurrentRun = !currentRunGuid || (runDetail.RunGuid === currentRunGuid);
    const isNewRunInProgress = ['saving', 'preprocessing', 'waiting', 'submitting'].includes(runPhaseRef.current);

    if (isNewRunInProgress && !runDetailMatchesCurrentRun) {
      // Skip: stale runDetail would overwrite the new run's initial state.
      // Still update isRunActionLocked and currentView below.
    } else {
      setAiAndUserMessage(runDetail);
    }

    setHasRunData(runDetail.Started === true || runDetail.Finished === true || !!runDetail.FailurePhase);
    setIsRunActionLocked(Boolean(isEffectivelyRunning) || isQueued || isRunningAwaitingStart);
    const wasRunning = prevRunDetailRef.current?.Started && !prevRunDetailRef.current?.Finished;
    const justCompleted = wasRunning && runDetail.Finished;
    // P-Fix-RecordingCompleteGuard: when recording is completing, do NOT
    // switch to 'run' view — the user clicked "Complete" and expects to see
    // the edit view with their recorded steps. handleRecordingComplete will
    // call setCurrentView('edit') after inserting the steps.
    const skipViewSwitch = recordingCompletingRef?.current === true;
    if (justCompleted && !skipViewSwitch) { setCurrentView('run'); setIsRunActionLocked(false); }
    else if (justCompleted && skipViewSwitch) { setIsRunActionLocked(false); }
    else if (isEffectivelyRunning && !skipViewSwitch) { setCurrentView('run'); setIsRunActionLocked(true); }
    else if (isEffectivelyRunning && skipViewSwitch) { setIsRunActionLocked(true); }
    else if (isRunningAwaitingStart) { setCurrentView('run'); setIsRunActionLocked(true); }
    else if (isQueued) { setCurrentView('run'); setIsRunActionLocked(true); }
    else if (runDetail.FailurePhase) {
      // Q3 Fix: Don't switch from 'edit' to 'run' on stale FailurePhase.
      // FailurePhase persists across polls after a previous failed run. Switching
      // view on every poll would kick users out of edit view after they explicitly
      // opened it (e.g., after clicking Save button in edit view, refreshPage()
      // triggers runDetail update which fires this effect).
      // Only switch to 'run' on first load (when initialViewSetRef is false), so
      // users see run results when first opening the page. After that, preserve
      // the user's current view unless an active run transitions state.
      if (!initialViewSetRef.current) {
        setCurrentView('run');
        initialViewSetRef.current = true;
      }
      setIsRunActionLocked(false);
    }
    else {
    if (!initialViewSetRef.current) {
      setCurrentView(detail.RunResult !== 0 ? 'run' : 'edit');
      initialViewSetRef.current = true;
    }
    if (runPhaseRef.current === 'idle') {
      setIsRunActionLocked(false);
    }
  }
    prevRunDetailRef.current = runDetail;
  }, [runDetail]);

  useEffect(() => {
    // B5 fix: Recording(5) 也算"运行中"，确保轮询继续，录制面板显示
    const isEffectivelyRunning = (detail.RunStatus === 2 || detail.RunStatus === 5) && runDetail.Started && !runDetail.Finished;
    const isRunningAwaitingStart = detail.RunStatus === 2 && !runDetail.Started;
    if (isEffectivelyRunning || isRunningAwaitingStart) { startPolling(); }
  }, [runDetail, startPolling, detail.RunStatus]);

  useEffect(() => {
    if (isRunActionLocked && !intervalRef.current) {
      startPolling();
    }
  }, [isRunActionLocked, startPolling]);

  const saveTestCaseSteps = useCallback(async () => {
    const latestSelectTestCases = selectTestCasesRef.current;
    const suiteId = currentSuiteId || '';
    if (suiteId && testCaseId) {
      const rawSteps = latestSelectTestCases.flatMap(testCase => testCase.TestStepComplete || []);
      const steps = rawSteps
        .filter((s: any) => !isAuxiliaryStepAction(s.action || ''))
        .map((item: any, index: number) => {
          const contractType = getStepVariableContractType(item);
          return { ...item, step_no: index + 1, contractType, ContractType: contractType };
        });
      // Phase B: build variableContracts from TestCaseVariable API, not TSC step.parameter.
      // Variable contracts (parameter, contractType, originalValue) were stripped from
      // TSC JSON and now live in the suite-specific TestCaseVariable table. We read the
      // contracts fetched on mount via getTestCaseVariableContracts(testCaseId, suiteId)
      // (see testCaseVariableContractsRef). Do NOT read from step.parameter anymore.
      //
      // BUGFIX: Prefer PascalCase StepNo from TestCaseVariableContract.
      // Reading missing lowercase aliases caused undefined → null → 0 lookup keys.
      const variables = testCaseVariableContractsRef.current.map(vc => ({
        ContractType: vc.ContractType,
        UserVarName: vc.UserVarName,
        McpParamName: vc.McpParamName || '',
        OriginalValue: vc.OriginalValue || '',
        step_no: vc.StepNo,
        TestCaseNo: vc.TestCaseNo ?? undefined,
      }));
      const variableContracts = { Variables: variables };
      // Fix B (IntentHint-modal chain): DB-freshness guard. When the CURRENT
      // DB TestStepComplete no longer matches the editor's load-time baseline,
      // an external writer (e.g. harness re-standardization) updated the steps
      // after the editor snapshot was taken. Confirm before overwriting — the
      // silent overwrite is what reverted harness-standardized English steps
      // back to stale Chinese originals (2026-09-21 incident).
      // Fail-open: fetch/parse errors never block a normal save.
      try {
        const dbRes = await getTestCaseStepsJson({ TestCaseId: testCaseId });
        const dbRaw = dbRes?.data?.Data;
        let dbSig = '';
        if (typeof dbRaw === 'string' && dbRaw) {
          const parsed = JSON.parse(dbRaw);
          dbSig = canonicalStepSignature(parsed?.steps ?? []);
        }
        if (dbSig && editorStepsBaselineRef.current && dbSig !== editorStepsBaselineRef.current) {
          const proceed = await new Promise<boolean>((resolve) => {
            Modal.confirm({
              title: 'Steps changed outside the editor / 步骤已在编辑器外被修改',
              content:
                '数据库中的步骤在本编辑器加载后被外部更新（例如 Re-harness 重新标准化）。继续保存将用编辑器中的旧步骤覆盖它们。\n\n' +
                'The steps in the database were updated after this editor was loaded (for example by a re-harness). Saving now will overwrite them with the stale editor steps.',
              width: 560,
              okText: '覆盖数据库 Overwrite DB',
              cancelText: '取消并重载 Cancel & Reload',
              onOk: () => resolve(true),
              onCancel: () => resolve(false),
            });
          });
          if (!proceed) {
            message.info('已取消保存，正在从数据库重载步骤 / Save cancelled — reloading steps from the database');
            try { await reloadStepsFromDb?.(); } catch { /* non-blocking */ }
            return STALE_STEPS_CANCELLED as any;
          }
        }
      } catch (guardErr) {
        console.warn('[saveTestCaseSteps] freshness guard skipped (fetch failed):', guardErr);
      }
      // Run syncVariablesFromSteps and createOrUpdateTest in parallel to reduce latency.
      // They are independent: syncVariablesFromSteps updates TestCaseVariable table,
      // createOrUpdateTest saves steps to TestCase table.
      let globalStepNo = 0;
      const stepsObject = { steps: latestSelectTestCases.flatMap(testCase =>
        (testCase.TestStepComplete || [])
          .filter((step: any) => !isAuxiliaryStepAction(step.action || ''))
          .map((step: any) => buildSaveStep(step, ++globalStepNo, getStepVariableContractType(step)))
      ) };
      const stepsJson = JSON.stringify(stepsObject);
      const stepsBase64 = btoa(unescape(encodeURIComponent(stepsJson)));
      const saveData = {
        Id: formValues.Id || '', SuiteId: formValues.SuiteId || '',
        // P-Fix-TripleQuery: pass EnvironmentId so backend can locate the exact
        // RunHistory by (TestCaseId, EnvironmentId, SuiteId) triple identity.
        EnvironmentId: currentEnvironmentId || '',
        TestId: formValues.TestId || '',
        TestName: formValues.TestName || '', Module: formValues.Module || '', Priority: formValues.Priority || 0,
        Status: formValues.Status || '', ExpectedResult: formValues.ExpectedResult || '',
        ActualResult: formValues.ActualResult || '', PostResult: formValues.PostResult || '',
        TestCaseDetail: formValues.TestCaseDetail || '', Tag: formValues.Tag || '',
        TestPhase: formValues.TestPhase || '', Type: formValues.Type || '',
        Preconditions: formValues.Preconditions || '', Role: formValues.Role || '',
        LibraryId: formValues.LibraryId || '', BreakingId: formValues.BreakingId || '',
        Requestresolution: formValues.Requestresolution || '', IsAutomation: formValues.IsAutomation ?? 1,
        NewCreate: 1, ProjectId: formValues.ProjectId || 0, Steps: stepsBase64,
        // P1-2: 路由平台（formValues.PlatformInt）映射为输入平台，随既有字段一并提交；
        // 0（Web/未改动）在后端语义为"不修改平台"，既有旅程不受影响
        Platform: toInputPlatform(formValues.PlatformInt),
      };
      const [, saveRes] = await Promise.all([
        // P-Fix: skipCascadeUnlock=false so SyncVariablesFromSteps handles cascade unlock.
        // Root cause: CreateOrUpdateTestcase skips Q2 unlock logic when IsLockQuery=true
        // (set by AutoLock after a successful run). SyncVariablesFromSteps does NOT check
        // IsLockQuery and already updates TestStepComplete, so it's the right place to
        // run CascadeUnlockAsync. Previously skipCascadeUnlock=true caused both paths to
        // skip unlock, leaving Lock records stale after Save.
        syncVariablesFromSteps(testCaseId, suiteId, steps, variableContracts, false, currentEnvironmentId)
          .catch((syncErr: any) => {
            const errMsg = syncErr?.response?.data?.Message || syncErr?.message || 'Failed to sync variables from steps';
            message.error(errMsg);
            return null;
          }),
        createOrUpdateTest({ ...saveData }),
      ]);
      // Fix B invariant: after a successful save the editor state IS the DB
      // state — update the baseline so the next save's freshness guard
      // compares against this write, not the stale load-time snapshot.
      editorStepsBaselineRef.current = canonicalStepSignature(stepsObject.steps);
      return saveRes;
    }
    return null;
  }, [currentSuiteId, currentEnvironmentId, testCaseId, formValues, reloadStepsFromDb]);

  const handleStuckRun = useCallback((errorMsg: string) => {
    Modal.confirm({
      title: 'Test case is currently running',
      content: `"${errorMsg}". Do you want to force stop it and start a new run?`,
      okText: 'Force Stop & Re-run',
      cancelText: 'Dismiss',
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          const cancelRes = await cancelRunTestcase([{ TestCaseId: detail.Id, EnvironmentId: environmentId, SuiteId: currentSuiteId || '' }]);
          if (cancelRes.data && cancelRes.data.Tag === 1) {
            message.success('Previous run stopped. Starting new run...');
            stopPolling();
            setAiAndUserMessage(initialRunResult);
            setIsRunActionLocked(false); setIsRunLoading(false);
            setRunPhase('idle'); setRunMode(null); setHasFailedStep(false);
            setHasRunData(false);
            refreshPage();
            // Auto re-run after a short delay to let state settle.
            // Preserve the original run mode (standard vs recording) so retry doesn't cross modes.
            setTimeout(() => {
              if (lastRunModeRef.current === 'recording') {
                runStepsWithRecordingRef.current?.();
              } else {
                runStepsRef.current?.();
              }
            }, 500);
          } else {
            message.error(cancelRes.data?.Message || 'Force stop failed');
            setIsRunActionLocked(false); setIsRunLoading(false);
            setRunPhase('idle'); setRunMode(null);
          }
        } catch (_) {
          message.error('Force stop failed, please try again later.');
          setIsRunActionLocked(false); setIsRunLoading(false);
          setRunPhase('idle'); setRunMode(null);
        }
      },
      onCancel: () => {
        setIsRunActionLocked(false); setIsRunLoading(false);
        setRunPhase('idle'); setRunMode(null);
      },
    });
  }, [detail?.Id, environmentId, stopPolling, refreshPage]);

  // Internal helper — shared logic for Run Standard and Run with Recording.
  // NOT exposed; callers must use runSteps() or runStepsWithRecording() instead.
  const runStepsInternal = useCallback(async (enableRecording: boolean) => {
    // Spec: deprecate-run-from-start-for-harness — IntentHint missingness check.
    // Speed bump before Run Standard. Returns false if user cancels (chooses
    // Re-harness or Edit IntentHint). Must run BEFORE stopPolling/resetState
    // so cancellation leaves the UI in its prior state.
    const canProceed = await checkIntentHintBeforeRun();
    if (!canProceed) return;

    // Stop old polling immediately to prevent stale data from overwriting the new run state.
    stopPolling();
    // P-Fix-RecordingGuard: clear any stale guard from a previous recording
    // completion. Without this, if the guard was left active (e.g., user
    // started a new run without explicitly switching views), refreshPage()
    // would be skipped during the Finished phase, making the run view appear
    // stale (no spinning, looks like run ended).
    if (recordingCompletingRef?.current) {
      recordingCompletingRef.current = false;
    }
    const savedLockStatus = stepLockStatus;
    resetRunMonitorState();
    setStepLockStatusData(savedLockStatus);
    setIsRunActionLocked(true);
    setIsRunLoading(true);
    setCurrentView('run');
    setRunMode('standard');
    setRunPhase('saving');
    setHasRunData(false); setAiAndUserMessage(initialRunResult); setHasRunData(true);
    let saveRes: any;
    try { saveRes = await saveTestCaseSteps(); }
    catch (e) {
      setIsRunActionLocked(false); setIsRunLoading(false); setRunPhase('idle'); setRunMode(null);
      const err: any = e;
      const errorMsg = err?.response?.data?.Message || 'Failed to save steps before running';
      if (errorMsg.includes('conflicts with an existing variable') || errorMsg.includes('is duplicated')) { message.error(errorMsg, 5); }
      else { message.error(errorMsg); }
      return;
    }
    // Fix B: user chose "Cancel & Reload" on the stale-steps confirm — do not
    // run with the stale editor snapshot. reloadStepsFromDb already restored
    // the DB steps; just unwind the run UI quietly (no error toast).
    if (saveRes === STALE_STEPS_CANCELLED as any) {
      setIsRunActionLocked(false); setIsRunLoading(false); setRunPhase('idle'); setRunMode(null);
      return;
    }
    const latestSelectTestCases = selectTestCasesRef.current;
    const testStepComplete = latestSelectTestCases
      .flatMap(testCase => testCase.TestStepComplete || [])
      .filter((s: any) => !isAuxiliaryStepAction(s.action || ''))
      .map((item: any, index: number) => {
        const contractType = getStepVariableContractType(item);
        return { ...item, step_no: index + 1, contractType, ContractType: contractType };
      });
    if (testStepComplete.length === 0) {
      message.warning('No executable steps available. Steps containing login/start/end are excluded.');
      setIsRunActionLocked(false);
      setIsRunLoading(false);
      setRunPhase('idle'); setRunMode(null);
      return;
    }
    const referenceTestCaseIds = latestSelectTestCases.map(testCase => testCase.Id).filter((id: any) => id !== null && id !== undefined && id !== "");
    // Phase B: build variables from TestCaseVariable data, not TSC step.parameter.
    // Variable contracts (parameter, contractType, originalValue) were stripped from
    // TSC JSON and now live in the suite-specific TestCaseVariable table. We read the
    // contracts fetched on mount via getTestCaseVariableContracts(testCaseId, suiteId)
    // (see testCaseVariableContractsRef). Do NOT read from step.parameter anymore.
    const outVariables = new Set<string>();
    const duplicateOutVariables = new Set<string>();
    testCaseVariableContractsRef.current.forEach(vc => {
      if (vc.ContractType === 2) {
        if (outVariables.has(vc.UserVarName)) { duplicateOutVariables.add(vc.UserVarName); }
        outVariables.add(vc.UserVarName);
      }
    });
    // P-Fix-DuplicateOutVar: Skip duplicate Out variables instead of blocking run.
    // Same suite may have multiple cases defining the same Out variable name.
    // First occurrence wins — duplicates are silently filtered out below.
    const seenOutVarsInThisRun = new Set<string>();
    const variables = testCaseVariableContractsRef.current
      .filter(vc => vc.UserVarName && vc.UserVarName.trim() !== '')
      .filter(vc => {
        if (vc.ContractType === 2 && duplicateOutVariables.has(vc.UserVarName)) {
          // Skip duplicate Out variable — keep only first occurrence
          if (seenOutVarsInThisRun.has(vc.UserVarName)) return false;
          seenOutVarsInThisRun.add(vc.UserVarName);
          return true;
        }
        return true;
      })
      .map(vc => ({
        ContractType: vc.ContractType,
        UserVarName: vc.UserVarName,
        McpParamName: vc.McpParamName || '',
        OriginalValue: vc.OriginalValue || '',
        step_no: vc.StepNo,
        TestCaseNo: vc.TestCaseNo ?? undefined,
      }));
    const variableContracts = { Variables: variables };
    const suiteId = currentSuiteId || '';
    const params = {
      Id: testCaseId, TestStepComplete: testStepComplete, ReferenceTestCaseIds: referenceTestCaseIds,
      EnvironmentId: environmentId, SuiteId: suiteId,
      VariableContracts: JSON.stringify(variableContracts),
      EnableRecording: enableRecording === true
    };
    try {
      setRunPhase('submitting');
      let res = await createTestCaseStandardRun(params);
      if (res.data && res.data.Tag === 1) {
        const runResult: RunResultVO | null = res.data.Data;

        if (runResult?.PreprocessInfo) {
          setPreprocessInfo(runResult.PreprocessInfo);
          setRunPhase('preprocessing');
        }
        setHasRunData(false); setAiAndUserMessage({ ...initialRunResult, RunGuid: runResult?.RunGuid ?? undefined, RunBatchGuid: runResult?.RunBatchGuid ?? undefined }); setHasRunData(true); setRunPhase('waiting'); refreshPage(); startPolling();
      } else {
        const errorMsg = res.data?.Message || 'Creation failed';
        if (/already running|currently running/i.test(errorMsg)) {
          handleStuckRun(errorMsg);
        } else {
          setIsRunActionLocked(false); setIsRunLoading(false); setRunPhase('idle'); setRunMode(null);
          message.error(errorMsg);
        }
      }
    } catch (e: any) {
        const errorMsg = e?.response?.data?.Message || e?.message || 'Creation failed';
        if (/already running|currently running/i.test(errorMsg)) {
          handleStuckRun(errorMsg);
        } else {
          setIsRunActionLocked(false); setIsRunLoading(false); setRunPhase('idle'); setRunMode(null);
          message.error(errorMsg);
        }
      }
  }, [saveTestCaseSteps, testCaseId, environmentId, currentSuiteId, startPolling, checkIntentHintBeforeRun]);

  // Run Standard — no parameters, ALWAYS sends EnableRecording: false.
  // This is the ONLY correct way to start a standard run.
  const runSteps = useCallback(async () => {
    lastRunModeRef.current = 'standard';
    await runStepsInternal(false);
  }, [runStepsInternal]);

  // Run with Recording — no parameters, ALWAYS sends EnableRecording: true.
  // This is the ONLY correct way to start a recording-enabled run.
  const runStepsWithRecording = useCallback(async () => {
    lastRunModeRef.current = 'recording';
    await runStepsInternal(true);
  }, [runStepsInternal]);

  runStepsRef.current = runSteps;
  runStepsWithRecordingRef.current = runStepsWithRecording;

  const handleForceCancelRun = useCallback(async () => {
    if (!detail?.Id) { message.error('Test case ID is missing'); return; }
    if (!environmentId) { message.error('Environment ID is missing'); return; }
    // Immediately clear UI state (like Recording Stop's handleAbortCase) so user sees
    // instant feedback, without waiting for refreshPage's async chain.
    stopPolling();
    setAiAndUserMessage(initialRunResult);
    setIsRunActionLocked(false);
    setCurrentView('edit');
    setRunPhase('idle');
    setRunMode(null);
    setHasFailedStep(false);
    setHasRunData(false);
    try {
      const res = await cancelRunTestcase([{ testCaseId: detail.Id, environmentId: environmentId }]);
      if (res.data && res.data.Tag === 1) {
        message.success('Force cancel success');
      } else { message.error(res.data?.Message || 'Force cancel failed'); }
    } catch (error: any) { message.error(`Force cancel failed: ${error.message || 'Unknown error'}`); }
    // Refresh page data after state is already cleared (non-blocking)
    refreshPage();
  }, [detail?.Id, environmentId, stopPolling, refreshPage]);

  const handleRunFromStart = useCallback(async (enableRecording?: boolean) => {
    // Spec: deprecate-run-from-start-for-harness — IntentHint missingness check.
    // Speed bump before Run From Start. Returns false if user cancels.
    // Must run BEFORE stopPolling/resetRunMonitorState so cancellation leaves
    // the UI in its prior state.
    const canProceed = await checkIntentHintBeforeRun();
    if (!canProceed) return;

    stopPolling();
    resetRunMonitorState();
    setIsRunActionLocked(true); setIsRunLoading(true); setCurrentView('run'); setRunMode('fromStart'); setRunPhase('submitting');
    try {
      const suiteId = currentSuiteId || '';
      const runParams = { TestCaseId: testCaseId, environmentId: environmentId, suiteId: suiteId };
      let res = enableRecording
        ? await createTestCaseMonitorRunWithRecording(runParams)
        : await createTestCaseMonitorRun(runParams);
      if (res.data.Data) {
        const runResult: RunResultVO | null = res.data.Data;
        if (runResult?.PreprocessInfo) {
          setPreprocessInfo(runResult.PreprocessInfo);
          setRunPhase('preprocessing');
        }
        setHasRunData(false); message.success("Run successful");
        /* 保留 RunGuid/RunBatchGuid，确保 ExecutionTracePanel 立即可用 */
        setAiAndUserMessage({ ...initialRunResult, RunGuid: runResult?.RunGuid ?? undefined, RunBatchGuid: runResult?.RunBatchGuid ?? undefined });
        setHasRunData(true); setRunPhase('waiting'); refreshPage(); startPolling();
      } else { setIsRunActionLocked(false); setIsRunLoading(false); setRunPhase('idle'); setRunMode(null); message.error(res.data.Message); }
    } catch (e) { setIsRunActionLocked(false); setIsRunLoading(false); setRunPhase('idle'); setRunMode(null); message.error('Run failed'); }
  }, [testCaseId, environmentId, currentSuiteId, startPolling, checkIntentHintBeforeRun]);

  const handleForceRun = useCallback(async () => {
    let res = await createTestCaseMonitorRun({ TestCaseId: testCaseId, environmentId: environmentId, IsMandatoryExecution: true, suiteId: currentSuiteId || '' });
    if (res.data.Data) {
      const runResult: RunResultVO | null = res.data.Data;
      if (runResult?.PreprocessInfo) {
        setPreprocessInfo(runResult.PreprocessInfo);
      }
      setIsRunActionLocked(true); setHasRunData(false); message.success("Run successful");
      setAiAndUserMessage({ ...initialRunResult, RunGuid: runResult?.RunGuid ?? undefined, RunBatchGuid: runResult?.RunBatchGuid ?? undefined }); setHasRunData(true); refreshPage(); startPolling();
    } else { message.error(res.data.Message); }
  }, [testCaseId, environmentId, currentSuiteId, startPolling]);

  const displaySteps = useMemo(() => {
    const allSteps = selectTestCases.flatMap(tc => tc.TestStepComplete || []);
    return allSteps
      .filter(s => !isAuxiliaryStepAction(s.action || ''));
    // P-Fix-StepOffset: do NOT overwrite step_no with idx+1.
    // Keeping original step_no ensures RunMonitor shows the real step number
    // matching the backend's StepsDetail array (indexed by step_no - 1).
  }, [selectTestCases]);

  const copilotRunReport = useMemo(
    () => buildCopilotRunReport(
      aiAndUserMessage?.ExecutionTraces,
      aiAndUserMessage?.StepsDetail,
      !!aiAndUserMessage?.Finished,
    ),
    [aiAndUserMessage?.ExecutionTraces, aiAndUserMessage?.StepsDetail, aiAndUserMessage?.Finished],
  );

  const displayStepNoToServerStepNo = useMemo(() => {
    const map = new Map<number, number>();
    const allSteps = selectTestCases.flatMap(tc => tc.TestStepComplete || []);
    let displayIdx = 0;
    allSteps.forEach((s) => {
      if (!isAuxiliaryStepAction(s.action || '')) {
        displayIdx++;
        map.set(displayIdx, s.step_no || displayIdx);
      }
    });
    return map;
  }, [selectTestCases]);

  const isStepLocked = useCallback((stepNo: number): boolean => {
    if (!stepLockStatus?.LockedSteps) return false;
    const serverStepNo = displayStepNoToServerStepNo.get(stepNo) ?? stepNo;
    return stepLockStatus.LockedSteps.some(s => s.StepNo === serverStepNo);
  }, [stepLockStatus, displayStepNoToServerStepNo]);

  const handleUnlockStep = useCallback(async (stepNo: number) => {
    try {
      const serverStepNo = displayStepNoToServerStepNo.get(stepNo) ?? stepNo;
      // P-Perf-Unlock (2026-07-17): previously this handler串行调用了 4 个 API
      // (unlockStep → getStepLockStatus → getTestCaseRunResult → refreshPage),
      // each awaited one after another. Total latency = 4 × (network + DB) ≈ 4-8s.
      //
      // Root cause analysis:
      //   1. unlockStep() must complete first (mutates DB, returns success/fail)
      //   2. getStepLockStatus() + getTestCaseRunResult() are READ-ONLY and
      //      independent of each other → can run in PARALLEL via Promise.all
      //   3. refreshPage() (fetchDetail) reloads the ENTIRE case detail including
      //      TestStepComplete, RunResult, StepLock, etc — this is the heaviest
      //      call and is REDUNDANT: getStepLockStatus already returns lock state,
      //      getTestCaseRunResult already returns run results. refreshPage was
      //      only needed to refresh the step list itself, which doesn't change
      //      on unlock (steps are not added/removed, only lock flags toggle).
      //
      // Optimization:
      //   - Keep unlockStep() first (must succeed before refresh)
      //   - Parallelize the two read-only refresh calls (Promise.all)
      //   - Drop refreshPage() entirely — the two parallel reads already update
      //     the React state needed by the UI (lock status + run results)
      //
      // Expected speedup: 4-8s → 1-2s (unlockStep + max of 2 parallel reads)
      const res = await unlockStep({ TestCaseId: detail.Id, StepNo: serverStepNo });
      if (res.data?.Tag === 1) {
        message.success(`Step ${stepNo} and subsequent steps unlocked`);
        // Parallel refresh: lock status + run results (independent read-only calls)
        const refreshTasks: Promise<void>[] = [];
        if (detail.Id) {
          refreshTasks.push(
            getStepLockStatus({ testCaseId: detail.Id, suiteId: currentSuiteId }).then((statusRes) => {
              if (statusRes.data?.Tag === 1) { setStepLockStatusData(statusRes.data.Data); }
            }).catch(() => {/* swallow; non-fatal */})
          );
        }
        if (detail.Id && environmentId) {
          refreshTasks.push(
            getTestCaseRunResult({ TestCaseId: detail.Id, environmentId, suiteId: currentSuiteId }).then((runRes) => {
              if (runRes.data?.Data) { setAiAndUserMessage(runRes.data.Data); }
            }).catch(() => {/* swallow; non-fatal */})
          );
        }
        await Promise.all(refreshTasks);
      } else { message.error(res.data?.Message || 'Unlock failed'); }
    } catch (e) { message.error('Unlock failed'); }
  }, [detail.Id, environmentId, currentSuiteId, displayStepNoToServerStepNo]);

  const handleAutoStepLockChange = useCallback(async (checked: boolean) => {
    try {
      const res = await setAutoStepLock({ TestCaseId: detail.Id, AutoStepLock: checked });
      if (res.data?.Tag === 1) {
        setAutoStepLockState(checked);
        message.success(checked ? 'Auto Step Lock enabled' : 'Auto Step Lock disabled');
      } else { message.error(res.data?.Message || 'Operation failed'); }
    } catch { message.error('Operation failed'); }
  }, [detail.Id]);

  const downLoadScript = useCallback(async () => {
    let res = await downLoadTestCaseQuery({ testCaseId: detail.Id, environmentId });
    if (res.data && res.data.Tag === 1) {
      const base = import.meta.env.VITE_API_BASE_URL;
      const filePath = res.data.Data.replace(/^\\+/, '').replace(/\\/g, '/');
      const downloadUrl = `${base}/${filePath}`;
      const a = document.createElement('a');
      a.href = downloadUrl; document.body.appendChild(a); a.click(); document.body.removeChild(a);
    } else { message.error(res.data?.Message || 'Failed'); }
  }, [detail.Id, environmentId]);

  // ── Step-driven screenshot model (spec step-driven-page-design) ──
  // Merge execution screenshots (StepsDetail[i].ScreenShortUrls) + recording
  // screenshots (TestStepComplete[i].screenshotUrl) by step number into a
  // unified per-step mapping. Execution shots come first (real-run evidence),
  // recording shots appended. Steps with no screenshots get an empty array.
  const stepScreenshots = useMemo(() => {
    const stepsDetail = copilotRunReport.hasSnapshot
      ? copilotRunReport.stepsDetail
      : aiAndUserMessage?.StepsDetail ?? [];
    const testStepComplete = selectTestCases.flatMap(tc => tc.TestStepComplete || []);
    // P-Fix-StepOffset: build lookup maps by step number (not by array index),
    // because backend filters auxiliary steps from StepsDetail → index != stepNo - 1.
    const stepDetailByNo = new Map<number, any>();
    stepsDetail.forEach((s, idx) => {
      const sno = (s as any).StepNo || (idx + 1);
      if (sno > 0) stepDetailByNo.set(sno, s);
    });
    const testStepByNo = new Map<number, any>();
    testStepComplete.forEach((s, idx) => {
      const sno = s.step_no || (idx + 1);
      if (sno > 0) testStepByNo.set(sno, s);
    });
    const reportScreenshotByNo = new Map<number, string>();
    copilotRunReport.steps.forEach((step) => {
      if (step.screenshotUrl) reportScreenshotByNo.set(step.stepNo, step.screenshotUrl);
    });
    const stepNumbers = new Set<number>([
      ...stepsDetail.map((step, idx) => Number((step as any).StepNo) || idx + 1),
      ...testStepComplete.map((step, idx) => step.step_no || idx + 1),
      ...displaySteps.map((step, idx) => step.step_no || idx + 1),
      ...copilotRunReport.steps.map((step) => step.stepNo),
    ]);
    return Array.from(stepNumbers).filter((stepNo) => stepNo > 0).sort((a, b) => a - b).map((stepNo) => {
      const stepDetail = stepDetailByNo.get(stepNo);
      const execShots = getStepScreenShortUrls(stepDetail);
      const recShot = testStepByNo.get(stepNo)?.screenshotUrl;
      const copilotShot = reportScreenshotByNo.get(stepNo);
      const urls = Array.from(new Set([...execShots, ...(copilotShot ? [copilotShot] : []), ...(recShot ? [recShot] : [])]));
      return { stepNo, urls };
    });
  }, [aiAndUserMessage, selectTestCases, displaySteps, copilotRunReport]);

  // Ref mirror so async callbacks (fetchData polling) can read the latest
  // stepScreenshots without re-creating the callback on every state change.
  const stepScreenshotsRef = useRef(stepScreenshots);
  useEffect(() => { stepScreenshotsRef.current = stepScreenshots; }, [stepScreenshots]);

  const mediaSource = useMemo(() => {
    // Unified flat array of all screenshots in step order (merge replaces the
    // old binary-choice logic between execution and recording screenshots).
    const flatShots = stepScreenshots.flatMap(s => s.urls);
    // Fallback: auxiliary steps (start/end/login) only populate top-level ScreenShortList.
    const fallbackShots = aiAndUserMessage?.ScreenShortList ?? runDetail?.ScreenShortList ?? [];
    const aiVid = (aiAndUserMessage?.VideoUrl ?? '').trim();
    const runVid = (runDetail?.VideoUrl ?? '').trim();
    // Video URL logic unchanged: prefer aiAndUserMessage, fall back to runDetail.
    const videoUrl = aiVid || runVid;
    return { ScreenShortList: flatShots.length > 0 ? flatShots : fallbackShots, VideoUrl: videoUrl };
  }, [stepScreenshots, aiAndUserMessage, runDetail]);

  const totalSteps = useMemo(
    () => copilotRunReport.hasSnapshot ? copilotRunReport.steps.length : displaySteps.length,
    [copilotRunReport, displaySteps],
  );

  const currentStep = useMemo(() => {
    if (aiAndUserMessage?.Finished) return totalSteps + 1;
    if (copilotRunReport.hasSnapshot) {
      if (copilotRunReport.activeStepNo != null) return copilotRunReport.activeStepNo;
      const firstIncomplete = copilotRunReport.steps.find((step) =>
        !['passed', 'failed', 'blocked'].includes(step.status),
      );
      return firstIncomplete?.stepNo ?? totalSteps + 1;
    }
    if (aiAndUserMessage?.Started) {
      const stepsDetail = aiAndUserMessage.StepsDetail || [];
      // P-Fix-StepOffset: currentStep must return the ORIGINAL step_no (not index+1),
      // because RunMonitor compares stepNum === currentStep where stepNum = step.step_no.
      // StepsDetail and displaySteps both filter auxiliary steps, so their indices
      // are aligned. Find the first incomplete step in displaySteps and return its
      // original step_no.
      const firstIncompleteIdx = stepsDetail.findIndex(s => !s.ActualResult || s.ActualResult.trim() === '');
      if (firstIncompleteIdx >= 0) {
        // P-Fix-StepOffset: return original step_no from displaySteps, not index+1
        return displaySteps[firstIncompleteIdx]?.step_no ?? firstIncompleteIdx + 1;
      }
      // P-Fix-SpinnerMissing: all StepsDetail entries have ActualResult (firstIncompleteIdx=-1),
      // but case is not yet Finished. This means the next step is currently executing
      // (its RunResult hasn't been written yet). currentStep must point to the NEXT
      // step to execute = displaySteps[stepsDetail.length].step_no.
      // OLD BUG: returned displaySteps[last].step_no + 1 (out of range) → no step
      // matched isCurrent → spinner never rendered.
      if (stepsDetail.length < displaySteps.length) {
        return displaySteps[stepsDetail.length]?.step_no ?? stepsDetail.length + 1;
      }
      // All displaySteps have RunResult records but case not yet Finished —
      // likely waiting for 'end' marker or L1 verify finalization.
      return displaySteps[displaySteps.length - 1]?.step_no ?? 0 + 1;
    }
    return null;
  }, [aiAndUserMessage, totalSteps, displaySteps, copilotRunReport]);

  const completedSteps = useMemo(() => {
    if (copilotRunReport.hasSnapshot) return copilotRunReport.completedCount;
    if (!aiAndUserMessage?.StepsDetail) return 0;
    return aiAndUserMessage.StepsDetail.filter((s) => s.ActualResult && s.ActualResult.trim() !== '').length;
  }, [aiAndUserMessage?.StepsDetail, copilotRunReport]);

  useEffect(() => {
    if (!isRunActionLocked || currentStep === null || currentStep <= 0) return;
    const stepEl = stepRefs.current[currentStep - 1];
    if (stepEl) { stepEl.scrollIntoView({ behavior: 'smooth', block: 'center' }); }
  }, [currentStep, isRunActionLocked]);

  useEffect(() => {
    if (!stepLockStatus?.LockedSteps) return;
    const currentLockNos = new Set(stepLockStatus.LockedSteps.map((s) => s.StepNo));
    const prevLockNos = prevStepLockNosRef.current;
    if (autoStepLock && prevLockNos.size > 0) {
      currentLockNos.forEach((stepNo) => { if (!prevLockNos.has(stepNo)) { message.success({ content: `Step ${stepNo} auto-locked`, duration: 3 }); } });
    }
    prevStepLockNosRef.current = currentLockNos;
  }, [stepLockStatus, autoStepLock]);

  useEffect(() => {
    const screenshots = mediaSource.ScreenShortList ?? [];
    const videoUrlStr = mediaSource.VideoUrl;
    const hasScreenshots = screenshots.length > 0;
    const hasVideos = Boolean(videoUrlStr?.trim());
    if (hasScreenshots) { setMediaMode('screenshot'); }
    else if (hasVideos) {
      setMediaMode('video');
      const firstVideo = videoUrlStr.split(',').map(v => v.trim()).filter(v => v.length > 0)[0];
      if (firstVideo) { setCurrentVideoUrl(firstVideo); }
    } else { setMediaMode('screenshot'); }
  }, [mediaSource]);

  useEffect(() => {
    const screenshots = mediaSource.ScreenShortList ?? [];
    if (screenshots.length === 0) {
      prevScreenshotCountRef.current = 0;
      return;
    }
    const prevCount = prevScreenshotCountRef.current;
    const newCount = screenshots.length;
    if (newCount > prevCount) {
      const targetIndex = newCount - 1;
      setCurrentCarouselIndex(targetIndex);
      carouselRef.current?.goTo(targetIndex);
    }
    prevScreenshotCountRef.current = newCount;
  }, [mediaSource.ScreenShortList]);

  useEffect(() => {
    const nextEnvironmentId = currentEnvironmentId || '';
    setEnvironmentId((prev) => prev === nextEnvironmentId ? prev : nextEnvironmentId);
  }, [currentEnvironmentId]);

  useEffect(() => {
    if (!environmentId) {
      setEnvironmentName('');
      return;
    }
    setEnvironmentName(sessionStorage.getItem('selectedEnvironmentName') || environmentId);
  }, [environmentId]);

  const resetRunMonitorState = useCallback(() => {
    setStepLockStatusData(null);
    setPreprocessInfo(null);
    setAiAndUserMessage(initialRunResult);
    setHasRunData(false);
    setCurrentView('run');
    setRunPhase('idle');
    setRunMode(null);
    setCurrentVideoUrl(undefined);
    setCurrentCarouselIndex(0);
    setScreenshotScale(1);
    setPreviewImageUrl(null);
    setIsMediaFullscreen(false);
    setHasFailedStep(false);
    prevStartedRef.current = false;
    prevHadFailedStepRef.current = false;
    lastStepCountRef.current = 0;
    prevScreenshotCountRef.current = 0;
  }, []);

  // ========================================================================
  // Ghost Intent Hint (ghost-intent-hint-and-smart-tips Phase 3)
  // When a run finishes with at least one failed step, query the backend
  // ghost API once per (testCaseId, RunGuid) to surface an intent hint card
  // below the failed step. Failures are silent (no toast, no UI block).
  // ========================================================================
  const [ghostHint, setGhostHint] = useState<GhostHint | null>(null);
  const [ghostDismissed, setGhostDismissed] = useState<boolean>(false);
  const lastGhostQueryKeyRef = useRef<string>('');

  const allStepsPassed = useMemo(() => {
    const stepsDetail = aiAndUserMessage?.StepsDetail;
    if (!stepsDetail || stepsDetail.length === 0) return false;
    const hasAtLeastOnePassed = stepsDetail.some((s: any) => s.IsSuccess === true);
    if (!hasAtLeastOnePassed) return false;
    return stepsDetail.every((s: any) => s.IsSuccess === true);
  }, [aiAndUserMessage?.StepsDetail]);

  useEffect(() => {
    const finished = aiAndUserMessage?.Finished === true;
    const runGuid = aiAndUserMessage?.RunGuid;
    const testCaseIdVal = detail?.Id;
    // Only query when the run finished with failures and we have the ids.
    if (!finished || allStepsPassed || !runGuid || !testCaseIdVal || !environmentId) {
      return;
    }
    const queryKey = `${testCaseIdVal}-${runGuid}`;
    // Memoize by (testCaseId, RunGuid) to avoid duplicate queries on re-renders.
    if (lastGhostQueryKeyRef.current === queryKey) {
      return;
    }
    lastGhostQueryKeyRef.current = queryKey;
    // Reset dismissed state and clear stale hint for the new run.
    setGhostDismissed(false);
    setGhostHint(null);
    let cancelled = false;
    (async () => {
      try {
        const res = await fetchGhostHint(testCaseIdVal, environmentId);
        if (cancelled) return;
        const data = res.data?.Data;
        if (data && typeof data.ShowGhost === 'boolean') {
          setGhostHint(data);
        } else {
          setGhostHint(null);
        }
      } catch (err) {
        console.warn('[GhostHint] API error:', err);
        // Silent: query errors do not block the UI or surface a toast.
        if (!cancelled) setGhostHint(null);
      }
    })();
    return () => { cancelled = true; };
  }, [aiAndUserMessage?.Finished, aiAndUserMessage?.RunGuid, allStepsPassed, detail?.Id, environmentId]);

  const dismissGhost = useCallback(() => { setGhostDismissed(true); }, []);
  const showGhostCard = ghostHint?.ShowGhost === true && !ghostDismissed;

  return {
    hasRunData, aiAndUserMessage, setAiAndUserMessage,
    currentVideoUrl, setCurrentVideoUrl,
    currentCarouselIndex, setCurrentCarouselIndex,
    mediaMode, setMediaMode,
    screenshotScale, setScreenshotScale,
    videoLoading, setVideoLoading,
    isRunActionLocked, setIsRunActionLocked,
    isRunLoading, setIsRunLoading,
    screenName, isBatchRun, isSiteAwareRun, runSourceLabel, runSourceColor,
    currentView, setCurrentView,
    runPhase, runMode,
    preprocessInfo,
    previewImageUrl, setPreviewImageUrl,
    isMediaFullscreen, setIsMediaFullscreen,
    stepLockStatus, setStepLockStatusData,
    autoStepLock, setAutoStepLockState,
    environmentId, setEnvironmentId,
    environmentName,
    stepRefs, videoRef, carouselRef,
    initialRunResult,
    SCREENSHOT_ZOOM_MIN, SCREENSHOT_ZOOM_MAX, SCREENSHOT_ZOOM_STEP,
    mediaSource, displaySteps, totalSteps, currentStep, completedSteps,
    stepScreenshots,
    isStepLocked, handleUnlockStep, handleAutoStepLockChange,
    runSteps, runStepsWithRecording, handleForceCancelRun, handleRunFromStart, handleForceRun,
    startPolling, stopPolling, fetchData,
    saveTestCaseSteps, downLoadScript,
    // Fix B: lets the page layer re-baseline the editor steps snapshot
    // (initial load, Fix A harness reload, runDetail load).
    setEditorStepsBaseline,
    playVideoWhenReady,
    syncStepLocksFromRunResult, applyServerStepLockStatus,
    resetRunMonitorState,
    refreshStepLockStatus,
    hasFailedStep,
    ghostHint, showGhostCard, dismissGhost, allStepsPassed,
  };
}
