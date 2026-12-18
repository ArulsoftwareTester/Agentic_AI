/**
 * useRecordingPoller — Interactive Case Recorder 前端轮询 hook（v3.0，Phase 3 Task 8）
 *
 * Spec: interactive-case-recorder/spec.md §3.1 / §4 Frontend Polling + Batch Insert
 *
 * 职责：
 *   1. 60s 轮询 GET /api/recording/status/{runGuid}（用 setInterval，不用 SignalR）
 *   2. 检测 status == "Recording" → 弹窗（区分 Failure / Pause 两种文案）
 *   3. 检测 status == "RecordingInProgress" → 显示"完成录制"按钮
 *   4. 检测 status == "RecordingCompleted" → 拉取步骤 + 触发 onRecordingComplete 回调
 *   5. 检测 status == "Timeout" → 提示超时
 *   6. 多并发录制列表（module-level Map 跨 hook 实例共享，支持 N cases waiting for recording）
 *   7. 暴露 startRecording / stopRecording / pauseRecording / dismissModal 方法
 *
 * 关键约束：
 *   - 60s 轮询周期（spec §8 Performance Targets）
 *   - 录制步骤无 source 字段（v3.0 移除）
 *   - 必须支持主动暂停（不只失败时才录制）
 *   - 不破坏现有 Run From Start / Run Standard 流程
 */
import { useState, useEffect, useCallback, useRef, useReducer } from 'react';
import { message } from 'antd';
import {
  startRecording,
  stopRecording,
  pauseRecording,
  getRecordingStatus,
  getRecordedSteps,
  cancelRunTestcase,
} from '@/api/projectApi';
import type { TestStepItem } from './useStepEditor';

/** 后端 RecordingStatus 枚举值（RecordingCoordinator.cs） */
export const RECORDING_STATUS = {
  None: 'None',
  Recording: 'Recording',
  RecordingInProgress: 'RecordingInProgress',
  RecordingCompleted: 'RecordingCompleted',
  Timeout: 'Timeout',
} as const;

/** 后端 TriggerType：Failure / Pause（v3.0 区分弹窗文案） */
export const TRIGGER_TYPE = {
  Failure: 'Failure',
  Pause: 'Pause',
} as const;

// ============================================================================
// Wave 4 Task 12: RunPhase state machine (replaces recordingCompletingRef logic)
//
// Spec: arch-debt-paydown-from-phase4-audit Wave 4 Task 12
//
// Why a reducer (not a ref):
//   - `recordingCompletingRef` was mutated in 4+ scattered sites (view switch,
//     case change, new run, complete-click, API failure, no-steps path).
//     Each site had to remember to clear it, and missing one caused stale
//     "guard up" states where refreshPage() was suppressed forever.
//   - The reducer centralizes every transition: callers dispatch an intent
//     ("user switched view") and the reducer decides the resulting state.
//   - The B8 fix semantics are preserved: `recordingCompleting` stays `true`
//     from RECORDING_COMPLETE_CLICKED until USER_SWITCHED_VIEW / CASE_CHANGED
//     / NEW_RUN_STARTED / CASE_FINISHED — so runMonitor's justCompleted
//     handler won't call setCurrentView('run') while recorded steps are being
//     reviewed.
//
// Backward-compat bridge (Task 12 only, removed in Task 14):
//   - `recordingCompletingRef` prop is still accepted and synced FROM reducer
//     state via a one-way effect (reducer -> ref). External callers
//     (testCasePage.tsx, useRunMonitor.ts) continue to read/mutate the ref
//     directly. Task 14 replaces those direct mutations with dispatch calls.
// ============================================================================

/** Coarse-grained lifecycle phase for a single case run. */
export enum RunPhase {
  Idle = 'Idle',
  Launching = 'Launching',
  Running = 'Running',
  Recording = 'Recording',
  RecordingCompleting = 'RecordingCompleting',
  Finished = 'Finished',
}

/** Reducer state: current phase + the B8 recordingCompleting guard flag. */
export interface RunPhaseState {
  phase: RunPhase;
  /**
   * True between RECORDING_COMPLETE_CLICKED and the next clear event
   * (USER_SWITCHED_VIEW / CASE_CHANGED / NEW_RUN_STARTED / CASE_FINISHED).
   * While true, runMonitor suppresses refreshPage() and setCurrentView('run').
   */
  recordingCompleting: boolean;
}

/** Discriminated union of all state-machine intents. */
export type RunPhaseAction =
  | { type: 'LAUNCH' }
  | { type: 'RUN_STARTED' }
  | { type: 'RECORDING_DETECTED' }
  | { type: 'RECORDING_COMPLETE_CLICKED' }   // user clicked Complete
  | { type: 'RECORDING_STEPS_INSERTED' }     // steps inserted + persisted
  | { type: 'CASE_FINISHED' }
  | { type: 'USER_SWITCHED_VIEW' }
  | { type: 'CASE_CHANGED' }
  | { type: 'NEW_RUN_STARTED' };

/**
 * Pure state-machine reducer. Exported so unit tests can verify transitions
 * without rendering the hook (vitest uses node env, no jsdom).
 */
export function runPhaseReducer(state: RunPhaseState, action: RunPhaseAction): RunPhaseState {
  switch (action.type) {
    case 'LAUNCH':
      return { phase: RunPhase.Launching, recordingCompleting: false };
    case 'RUN_STARTED':
      return { phase: RunPhase.Running, recordingCompleting: false };
    case 'RECORDING_DETECTED':
      // Preserve recordingCompleting — could be transitioning from Idle or
      // from a prior RecordingCompleting (rare, but defensive).
      return { phase: RunPhase.Recording, recordingCompleting: state.recordingCompleting };
    case 'RECORDING_COMPLETE_CLICKED':
      return { phase: RunPhase.RecordingCompleting, recordingCompleting: true };
    case 'RECORDING_STEPS_INSERTED':
      // B8 fix: keep recordingCompleting=true until case finishes or user
      // explicitly switches view / changes case / starts new run. The case
      // may still be executing downstream steps; if we clear now, runMonitor's
      // justCompleted would fire refreshPage() + setCurrentView('run') and
      // wipe the locally-inserted recorded steps.
      return { phase: RunPhase.RecordingCompleting, recordingCompleting: true };
    case 'CASE_FINISHED':
      return { phase: RunPhase.Finished, recordingCompleting: false };
    case 'USER_SWITCHED_VIEW':
    case 'CASE_CHANGED':
    case 'NEW_RUN_STARTED':
      return { phase: RunPhase.Idle, recordingCompleting: false };
    default:
      return state;
  }
}

/** Initial reducer state. */
const INITIAL_RUN_PHASE_STATE: RunPhaseState = {
  phase: RunPhase.Idle,
  recordingCompleting: false,
};

/** 轮询周期（ms）— spec §8 规定 60s */
const POLL_INTERVAL_MS = 60_000; // 60s per spec (was 3s — caused B8 race condition symptoms)

/** 多并发录制信息（module-level，跨 hook 实例共享） */
export interface RecordingEntry {
  runGuid: string;
  testCaseId?: string | number;
  testName?: string;
  stepNo: number;
  triggerType: string;
  reason: string;
  /** 进入 Recording 状态的时间戳（用于列表排序） */
  enteredAt: number;
}

/**
 * module-level 共享状态：记录所有正在等待录制的 runGuid。
 * 支持多并发：3 个 case 同时进入 Recording 状态时，前端能显示列表供用户切换。
 * 用 Map 而非数组，避免 runGuid 重复。
 */
const activeRecordingsMap = new Map<string, RecordingEntry>();

/** 简易订阅机制：让所有 hook 实例感知 activeRecordingsMap 变化 */
const listeners = new Set<() => void>();
function notifyActiveRecordingsChanged() {
  listeners.forEach((fn) => {
    try { fn(); } catch (e) { console.error('[useRecordingPoller] listener error:', e); }
  });
}
function subscribeActiveRecordings(fn: () => void): () => void {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}

function addActiveRecording(entry: RecordingEntry) {
  activeRecordingsMap.set(entry.runGuid, entry);
  notifyActiveRecordingsChanged();
}

function removeActiveRecording(runGuid: string) {
  if (activeRecordingsMap.delete(runGuid)) {
    notifyActiveRecordingsChanged();
  }
}

function getActiveRecordings(): RecordingEntry[] {
  return Array.from(activeRecordingsMap.values()).sort((a, b) => a.enteredAt - b.enteredAt);
}

export interface UseRecordingPollerParams {
  /** 当前 case 的 runGuid（来自 runMonitor.aiAndUserMessage.RunGuid） */
  runGuid: string | null | undefined;
  /** 是否启用录制轮询（点 "Run From Start with Recording" 后才为 true） */
  enabled: boolean;
  /** 当前 testCaseId（用于多并发列表点击跳转 + 终止 case） */
  testCaseId?: string | number;
  /** 当前 testName（用于多并发列表显示） */
  testName?: string;
  /** 当前 environmentId（用于终止 case 调 cancelRunTestcase） */
  environmentId?: string;
  /** 录制完成回调：拉取步骤后调用，由 testCasePage 调 handleAddRecordedSteps 插入 */
  onRecordingComplete?: (steps: TestStepItem[], failedStepNo?: number) => void;
  /** 录制跳过/标记 Failed 后回调（释放 Orchestrator） */
  onRecordingDismissed?: (action: 'skip' | 'markFailed') => void;
  /** Case 被终止后回调（清理前端状态） */
  onCaseAborted?: () => void;
  /**
   * P-Fix-RecordingCompleteGuard: shared ref to suppress refreshPage() and
   * selectTestCases overwrite during the recording-completion window.
   * Set to true when the user clicks "Complete" (handleStopRecording);
   * cleared by handleRecordingComplete after steps are persisted to DB.
   */
  recordingCompletingRef?: React.MutableRefObject<boolean>;
}

export function useRecordingPoller({
  runGuid,
  enabled,
  testCaseId,
  testName,
  environmentId,
  onRecordingComplete,
  onRecordingDismissed,
  onCaseAborted,
  recordingCompletingRef,
}: UseRecordingPollerParams) {
  const [status, setStatus] = useState<string>(RECORDING_STATUS.None);
  const [triggerType, setTriggerType] = useState<string>('');
  const [triggerStepNo, setTriggerStepNo] = useState<number>(0);
  const [triggerReason, setTriggerReason] = useState<string>('');
  const [showModal, setShowModal] = useState<boolean>(false);
  const [isRecordingInProgress, setIsRecordingInProgress] = useState<boolean>(false);
  const [isStartingRecording, setIsStartingRecording] = useState<boolean>(false);
  const [isStoppingRecording, setIsStoppingRecording] = useState<boolean>(false);
  const [isPausing, setIsPausing] = useState<boolean>(false);
  const [pauseRequested, setPauseRequested] = useState<boolean>(false);
  const [isAborting, setIsAborting] = useState<boolean>(false);
  const [activeRecordings, setActiveRecordings] = useState<RecordingEntry[]>([]);

  const intervalRef = useRef<NodeJS.Timeout | null>(null);
  const isFetchingRef = useRef<boolean>(false);
  /** 标记是否已为当前 Recording 周期处理过（避免重复弹窗/重复插入） */
  const handledRef = useRef<boolean>(false);
  /** 记录当前正在处理的 runGuid（runGuid 切换时重置 handledRef） */
  const lastRunGuidRef = useRef<string | null>(null);

  // Wave 4 Task 12: RunPhase state machine (replaces recordingCompletingRef logic).
  // The reducer is the source of truth for `recordingCompleting` INSIDE this hook.
  // A one-way sync effect (below) pushes reducer state → recordingCompletingRef
  // so external readers (useRunMonitor, testCasePage) continue to work without
  // changes. Task 14 will replace external ref mutations with dispatch calls.
  const [runPhaseState, dispatchRunPhase] = useReducer(
    runPhaseReducer,
    INITIAL_RUN_PHASE_STATE,
  );

  // 保持回调最新引用，避免 useEffect 频繁重建
  const onRecordingCompleteRef = useRef(onRecordingComplete);
  onRecordingCompleteRef.current = onRecordingComplete;
  const onRecordingDismissedRef = useRef(onRecordingDismissed);
  onRecordingDismissedRef.current = onRecordingDismissed;
  const onCaseAbortedRef = useRef(onCaseAborted);
  onCaseAbortedRef.current = onCaseAborted;
  const testCaseIdRef = useRef(testCaseId);
  testCaseIdRef.current = testCaseId;
  const testNameRef = useRef(testName);
  testNameRef.current = testName;

  // 跟踪 showModal 最新值，避免 handleStartRecording 闭包捕获旧值
  const showModalRef = useRef(false);
  useEffect(() => { showModalRef.current = showModal; }, [showModal]);

  // Wave 4 Task 12: one-way sync reducer state -> recordingCompletingRef.
  // External readers (useRunMonitor.ts L469/L545/L720, testCasePage.tsx
  // L279/L303/L380) still read recordingCompletingRef.current, so we push
  // the reducer's recordingCompleting flag into the ref whenever it changes.
  // External callers may also write the ref directly (view switch / case
  // change / new run) — those writes are NOT reflected back into the reducer
  // in Task 12; Task 14 replaces them with dispatch calls so the reducer
  // becomes the single source of truth.
  useEffect(() => {
    if (recordingCompletingRef) {
      recordingCompletingRef.current = runPhaseState.recordingCompleting;
    }
  }, [runPhaseState.recordingCompleting, recordingCompletingRef]);

  // 订阅 module-level 多并发列表变化
  useEffect(() => {
    const update = () => setActiveRecordings(getActiveRecordings());
    update();
    return subscribeActiveRecordings(update);
  }, []);

  const stopPolling = useCallback(() => {
    if (intervalRef.current) {
      clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
  }, []);

  /** 拉取录制步骤（status == RecordingCompleted 时调用） */
  const fetchRecordedSteps = useCallback(async (guid: string): Promise<TestStepItem[]> => {
    try {
      const res = await getRecordedSteps(guid);
      const data = res.data?.Data;
      if (!Array.isArray(data)) return [];
      // 后端 RecordedStepItem PascalCase → 前端 TestStepItem（无 source 字段，v3.0）
      // Include ScreenshotUrl so the StepEditor + RunResultsPanel can render
      // the recording thumbnail (spec recording-human-in-the-loop/spec.md §2.1 改动 2).
      // Include record_intenthint (snake_case, recorder-captured) so recorded_locator
      // + container_anchor survive the insertRecordedStepsIntoCases → buildSaveStep
      // → DB round-trip. OrchestratorStepParser reads s["record_intenthint"]
      // (snake_case) → TestStep.RecordIntentHint → FastPath merge injects the
      // recorder selectors into cached IntentHintJson on re-runs.
      //
      // Note: PascalCase API field "RecordIntentHint" → snake_case frontend
      // field "record_intenthint" so the persisted DB JSON key matches what
      // OrchestratorStepParser expects (no Newtonsoft case-insensitive fallback).
      return data.map((item: any) => ({
        step_no: Number(item.StepNo) || 0,
        action: String(item.Action || ''),
        expectation: String(item.Expectation || ''),
        parameter: String(item.Parameter || ''),
        screenshotUrl: String(item.ScreenshotUrl || ''),
        record_intenthint: String(item.RecordIntentHint || ''),
      }));
    } catch (err) {
      console.error('[useRecordingPoller] fetchRecordedSteps failed:', err);
      message.error('Failed to fetch recorded steps');
      return [];
    }
  }, []);

  /** 单次轮询逻辑 */
  const pollOnce = useCallback(async (guid: string) => {
    if (isFetchingRef.current) return;
    isFetchingRef.current = true;
    try {
      const res = await getRecordingStatus(guid);
      const data = res.data?.Data;
      if (!data) { return; }
      const nextStatus = String(data.Status || RECORDING_STATUS.None);
      const nextTriggerType = String(data.TriggerType || '');
      const nextStepNo = Number(data.TriggerStepNo) || 0;
      const nextReason = String(data.TriggerReason || '');

      setStatus(nextStatus);
      setTriggerType(nextTriggerType);
      setTriggerStepNo(nextStepNo);
      setTriggerReason(nextReason);

      // 已处理过本次 Recording 周期，不重复触发
      if (handledRef.current) {
        // 状态回到 None 表示录制周期彻底结束，重置 handledRef 以备下次
        if (nextStatus === RECORDING_STATUS.None || nextStatus === RECORDING_STATUS.Timeout) {
          handledRef.current = false;
          setIsRecordingInProgress(false);
          removeActiveRecording(guid);
        }
        return;
      }

      if (nextStatus === RECORDING_STATUS.Recording) {
        // 进入 Recording 状态 → 弹窗 + 加入多并发列表
        setShowModal(true);
        // pauseRequested 信号已被后端消费（进入 Recording），重置让用户可以再次点 Pause
        setPauseRequested(false);
        addActiveRecording({
          runGuid: guid,
          testCaseId: testCaseIdRef.current,
          testName: testNameRef.current,
          stepNo: nextStepNo,
          triggerType: nextTriggerType,
          reason: nextReason,
          enteredAt: Date.now(),
        });
        // Wave 4 Task 12: transition to Recording phase.
        dispatchRunPhase({ type: 'RECORDING_DETECTED' });
      } else if (nextStatus === RECORDING_STATUS.RecordingInProgress) {
        // 录制进行中（用户已点"开始录制"）→ 显示"完成录制"按钮
        setIsRecordingInProgress(true);
        setShowModal(true);
      } else if (nextStatus === RECORDING_STATUS.RecordingCompleted) {
        // 录制完成 → 拉取步骤 + 插入 + 保持弹窗显示（用户手动关闭）
        // 注意：后端 OrchestratorStepExecutor 在 WaitAsync 返回后才调 McpStopRecording + SetRecordedSteps，
        // 所以前端检测到 RecordingCompleted 时步骤可能还没准备好，需轮询等待
        // P-Fix-RecordingPanelPersist: 不自动关闭弹窗 — 用户点 Complete 后面板应保持显示，
        // 让用户确认步骤已插入，手动点关闭。之前自动 setShowModal(false) 导致面板立即消失。
        handledRef.current = true;
        setIsRecordingInProgress(false);
        removeActiveRecording(guid);
        let steps: TestStepItem[] = [];
        const maxWait = 30_000;
        const start = Date.now();
        while (steps.length === 0 && Date.now() - start < maxWait) {
          steps = await fetchRecordedSteps(guid);
          if (steps.length > 0) break;
          await new Promise(r => setTimeout(r, 1500));
        }
        if (steps.length > 0) {
          // 传入 failedStepNo（= triggerStepNo），让 handleAddRecordedSteps 知道插入位置
          onRecordingCompleteRef.current?.(steps, nextStepNo || undefined);
          message.success(`${steps.length} recorded step(s) inserted. Close the panel when ready.`);
          // Wave 4 Task 12: steps inserted — transition to RecordingCompleting.
          // B8 fix: recordingCompleting STAYS true (dispatched in handleStopRecording
          // via RECORDING_COMPLETE_CLICKED) so runMonitor won't switch to run view
          // while the user reviews the inserted steps. Cleared only by
          // USER_SWITCHED_VIEW / CASE_CHANGED / NEW_RUN_STARTED / CASE_FINISHED.
          dispatchRunPhase({ type: 'RECORDING_STEPS_INSERTED' });
        } else {
          message.info('Recording completed but no steps captured');
          // P-Fix-RecordingCompleteGuard: no steps to insert — clear guard.
          // Wave 4 Task 12: dispatch CASE_FINISHED so the reducer clears
          // recordingCompleting (no steps to protect → no need to suppress
          // refreshPage / view switch).
          dispatchRunPhase({ type: 'CASE_FINISHED' });
        }
        // Do NOT auto-close: user closes the panel manually
      } else if (nextStatus === RECORDING_STATUS.Timeout) {
        // 录制超时（30min 未完成）→ 提示 + 关闭弹窗
        handledRef.current = true;
        setIsRecordingInProgress(false);
        setShowModal(false);
        removeActiveRecording(guid);
        message.warning('Recording timed out (30min). Case marked as failed.');
      }
    } catch (err) {
      console.error('[useRecordingPoller] pollOnce failed:', err);
    } finally {
      isFetchingRef.current = false;
    }
  }, [fetchRecordedSteps]);

  /** 启动 60s 轮询 */
  const startPolling = useCallback((guid: string) => {
    if (intervalRef.current) {
      clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
    // 立即拉一次，再按 60s 周期轮询
    void pollOnce(guid);
    intervalRef.current = setInterval(() => { void pollOnce(guid); }, POLL_INTERVAL_MS);
  }, [pollOnce]);

  // runGuid 切换时重置状态
  useEffect(() => {
    if (lastRunGuidRef.current !== runGuid) {
      lastRunGuidRef.current = runGuid ?? null;
      handledRef.current = false;
      setStatus(RECORDING_STATUS.None);
      setTriggerType('');
      setTriggerStepNo(0);
      setTriggerReason('');
      setShowModal(false);
      setIsRecordingInProgress(false);
      setPauseRequested(false);
      // Wave 4 Task 12: runGuid change means a new run started — reset the
      // reducer to Idle so recordingCompleting clears (B8 fix: the guard
      // from the previous run must not leak into the new run).
      dispatchRunPhase({ type: 'NEW_RUN_STARTED' });
    }
  }, [runGuid]);

  // enabled / runGuid 变化时启停轮询
  useEffect(() => {
    if (!enabled || !runGuid) {
      stopPolling();
      return;
    }
    startPolling(runGuid);
    return () => { stopPolling(); };
  }, [enabled, runGuid, startPolling, stopPolling]);

  // 组件卸载时清理
  useEffect(() => {
    return () => { stopPolling(); };
  }, [stopPolling]);

  /** 点"开始录制" → POST /api/recording/start（后端未进入 Recording 状态时轮询等待，最多 60s） */
  const handleStartRecording = useCallback(async () => {
    if (!runGuid) { message.error('RunGuid is missing'); return; }
    setIsStartingRecording(true);
    try {
      // 点 Pause 后后端需等到下一个 step 边界才进入 Recording 状态。
      // 此时 showModal 还是 false，直接调 startRecording API 会失败。
      // 策略：轮询等待后端进入 Recording 状态后再调 API。
      if (!showModalRef.current) {
        message.info('Waiting for case to enter Recording state...');
        const maxWait = 60_000;
        const start = Date.now();
        while (!showModalRef.current && Date.now() - start < maxWait) {
          await pollOnce(runGuid);
          if (showModalRef.current) break;
          await new Promise(r => setTimeout(r, 1000));
        }
        if (!showModalRef.current) {
          message.error('Timeout waiting for Recording state (60s). Please try again.');
          return;
        }
      }
      const res = await startRecording(runGuid);
      if (res.data?.Tag === 1) {
        message.success('Recording started — operate in the browser');
        setIsRecordingInProgress(true);
        // 立即轮询一次刷新状态
        void pollOnce(runGuid);
      } else {
        message.error(res.data?.Message || 'Failed to start recording');
      }
    } catch (err: any) {
      message.error(err?.message || 'Failed to start recording');
    } finally {
      setIsStartingRecording(false);
    }
  }, [runGuid, pollOnce]);

  /** 点"完成录制" → POST /api/recording/stop（steps 留空，由后端 MCP 填充） */
  const handleStopRecording = useCallback(async () => {
    if (!runGuid) { message.error('RunGuid is missing'); return; }
    setIsStoppingRecording(true);
    // P-Fix-RecordingCompleteGuard: set guard flag BEFORE calling stopRecording.
    // The backend resumes case execution after stopRecording. If the case
    // finishes quickly, runMonitor polling will detect Finished and call
    // refreshPage() + setCurrentView('run') — which would wipe locally-
    // inserted recorded steps. The guard flag prevents this until
    // handleRecordingComplete persists the steps to DB.
    // Wave 4 Task 12: dispatch RECORDING_COMPLETE_CLICKED — the reducer sets
    // recordingCompleting=true and transitions to RecordingCompleting phase.
    // The one-way sync effect pushes this into recordingCompletingRef for
    // external readers (useRunMonitor, testCasePage).
    dispatchRunPhase({ type: 'RECORDING_COMPLETE_CLICKED' });
    try {
      const res = await stopRecording(runGuid);
      if (res.data?.Tag === 1) {
        message.success('Recording completed, resuming case execution');
        // 轮询会检测到 RecordingCompleted 并自动拉取步骤
        void pollOnce(runGuid);
      } else {
        message.error(res.data?.Message || 'Failed to stop recording');
        // Clear guard on failure — no steps will be inserted.
        // Wave 4 Task 12: dispatch CASE_FINISHED to clear recordingCompleting
        // (no steps will arrive → no need to suppress refreshPage / view switch).
        dispatchRunPhase({ type: 'CASE_FINISHED' });
      }
    } catch (err: any) {
      message.error(err?.message || 'Failed to stop recording');
      // Clear guard on error — no steps will be inserted.
      // Wave 4 Task 12: same as failure branch above.
      dispatchRunPhase({ type: 'CASE_FINISHED' });
    } finally {
      setIsStoppingRecording(false);
    }
  }, [runGuid, pollOnce]);

  /** 点"暂停" → POST /api/recording/pause（v3.0 新增） */
  const handlePause = useCallback(async () => {
    if (!runGuid) { message.error('RunGuid is missing'); return; }
    setIsPausing(true);
    try {
      const res = await pauseRecording(runGuid);
      if (res.data?.Tag === 1) {
        message.success('Pause requested — case will enter Recording at next step boundary');
        setPauseRequested(true);
        // 立即轮询一次（后端可能很快进入 Recording）
        void pollOnce(runGuid);
      } else {
        message.error(res.data?.Message || 'Failed to pause');
      }
    } catch (err: any) {
      console.error('[RecordingPoller] handlePause error:', err);
      message.error(err?.message || 'Failed to pause');
    } finally {
      setIsPausing(false);
    }
  }, [runGuid, pollOnce]);

  /**
   * 点"跳过" → POST /api/recording/stop（空 steps）释放 Orchestrator，case 继续执行
   * 不录制补丁，失败步骤保持失败。
   */
  const handleSkip = useCallback(async () => {
    if (!runGuid) { setShowModal(false); setPauseRequested(false); return; }
    try {
      const res = await stopRecording(runGuid);
      if (res.data?.Tag === 1) {
        message.info('Recording skipped — case resumes without patch');
      }
      handledRef.current = true;
      setShowModal(false);
      setIsRecordingInProgress(false);
      setPauseRequested(false);
      removeActiveRecording(runGuid);
      onRecordingDismissedRef.current?.('skip');
    } catch (err: any) {
      message.error(err?.message || 'Failed to skip');
      // 即使 API 失败也关闭弹窗，避免卡死
      setShowModal(false);
      setPauseRequested(false);
    }
  }, [runGuid]);

  /**
   * 终止整个 case（事务性停止）。
   * 调 cancelRunTestcase → 后端 RunCancellationRegistry.Cancel + RecordingCoordinator.Clear + DB RunStatus=Finished+Cancelled
   * 适用于：状态1 "Stop"、状态2 "Abort Case"。
   */
  const handleAbortCase = useCallback(async () => {
    const tcId = testCaseIdRef.current ? String(testCaseIdRef.current) : '';
    const envId = environmentId || '';
    if (!tcId || !envId) {
      message.error('Missing testCaseId or environmentId, cannot abort');
      return;
    }
    setIsAborting(true);
    try {
      const res = await cancelRunTestcase([{ testCaseId: tcId, environmentId: envId }]);
      if (res.data?.Tag === 1) {
        message.warning('Case aborted');
      } else {
        message.error(res.data?.Message || 'Failed to abort case');
      }
      handledRef.current = true;
      setShowModal(false);
      setIsRecordingInProgress(false);
      setPauseRequested(false);
      if (runGuid) removeActiveRecording(runGuid);
      onCaseAbortedRef.current?.();
    } catch (err: any) {
      message.error(err?.message || 'Failed to abort case');
      setShowModal(false);
    } finally {
      setIsAborting(false);
    }
  }, [environmentId, runGuid]);

  /**
   * 录制中取消录制（退出录制，case 继续执行）。
   * 语义同 Skip：调 stopRecording 释放 Orchestrator，不插入步骤。
   * 适用于：状态3 "Cancel"。
   */
  const handleCancelRecording = useCallback(async () => {
    if (!runGuid) { setShowModal(false); return; }
    try {
      const res = await stopRecording(runGuid);
      if (res.data?.Tag === 1) {
        message.info('Recording cancelled — case resumes without patch');
      }
      handledRef.current = true;
      setShowModal(false);
      setIsRecordingInProgress(false);
      removeActiveRecording(runGuid);
      onRecordingDismissedRef.current?.('skip');
    } catch (err: any) {
      message.error(err?.message || 'Failed to cancel recording');
      setShowModal(false);
    }
  }, [runGuid]);

  /** 关闭弹窗（不调 API，仅 UI 隐藏） */
  const handleDismissModal = useCallback(() => {
    setShowModal(false);
  }, []);

  /** 重置整个 hook 状态（切换 case 时调用） */
  const resetRecordingState = useCallback(() => {
    stopPolling();
    handledRef.current = false;
    lastRunGuidRef.current = null;
    setStatus(RECORDING_STATUS.None);
    setTriggerType('');
    setTriggerStepNo(0);
    setTriggerReason('');
    setShowModal(false);
    setIsRecordingInProgress(false);
    setIsStartingRecording(false);
    setIsStoppingRecording(false);
    setIsPausing(false);
    setPauseRequested(false);
    setIsAborting(false);
    // Wave 4 Task 12: case changed — reset the reducer to Idle so
    // recordingCompleting clears (B8 fix: the guard from the previous case
    // must not leak into the new case). testCasePage.tsx also clears
    // recordingCompletingRef.current directly; both paths converge on the
    // same result.
    dispatchRunPhase({ type: 'CASE_CHANGED' });
  }, [stopPolling]);

  // 弹窗文案：失败触发 vs 主动暂停（v3.0 区分）
  const modalContent = triggerType === TRIGGER_TYPE.Pause
    ? 'Case paused. Do you want to record patch steps?'
    : `Step ${triggerStepNo} failed${triggerReason ? `: ${triggerReason}` : ''}. Do you want to record patch steps?`;

  // 多并发列表中"其他 case"（排除当前 runGuid）
  const otherActiveRecordings = activeRecordings.filter((r) => r.runGuid !== runGuid);

  return {
    // 状态
    status,
    triggerType,
    triggerStepNo,
    triggerReason,
    showModal,
    isRecordingInProgress,
    isStartingRecording,
    isStoppingRecording,
    isPausing,
    pauseRequested,
    isAborting,
    modalContent,
    activeRecordings,
    otherActiveRecordings,
    // Wave 4 Task 12: RunPhase state machine.
    // `phase` is the current lifecycle phase; `dispatchRunPhase` lets callers
    // (testCasePage.tsx in Task 14) dispatch USER_SWITCHED_VIEW / CASE_CHANGED
    // / NEW_RUN_STARTED / LAUNCH / RUN_STARTED / CASE_FINISHED intents.
    phase: runPhaseState.phase,
    recordingCompleting: runPhaseState.recordingCompleting,
    dispatchRunPhase,
    // 方法
    handleStartRecording,
    handleStopRecording,
    handlePause,
    handleSkip,
    handleAbortCase,
    handleCancelRecording,
    handleDismissModal,
    resetRecordingState,
    stopPolling,
  };
}
