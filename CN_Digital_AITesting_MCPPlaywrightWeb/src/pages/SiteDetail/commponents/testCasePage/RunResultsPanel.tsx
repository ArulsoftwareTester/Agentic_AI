import React, { useEffect, useState } from 'react';
import { Button, Collapse, Modal, Progress, Spin, Tag, Tooltip, message } from 'antd';
import {
  PlayCircleOutlined, LoadingOutlined, LockOutlined,
  CaretRightOutlined, BugOutlined,
  WarningOutlined, DownOutlined, UpOutlined,
  CheckCircleOutlined, RestOutlined, EyeOutlined,
  ExclamationCircleOutlined, ThunderboltOutlined, ClockCircleOutlined,
  InfoCircleOutlined,
} from '@ant-design/icons';
import type { TestResult, PreprocessInfo } from '@/types/suite';
import { decodeActualResult, formatL1Verify } from '@/utils/decodeActualResult';
import { normalizeCopilotCaseResults } from '@/utils/copilotCaseResults';
import { buildCopilotRunReport, selectCopilotProgressTraces } from '@/utils/copilotRunProgress';
import { getStepScreenshotIndex } from './useRunMonitor';
import { UndoWriteBackCompleted, GetOriginalSteps } from '@/api/projectApi';
import CapabilityGapDrawer from '@/components/CapabilityGapDrawer';

const STRIP_STEP_NO_RE = /^\d+[.:：)]\s*/;

function stripStepNumber(text: string | undefined): string {
  if (!text) return '';
  return text.replace(STRIP_STEP_NO_RE, '');
}

function resolveCopilotScreenshotUrl(value: unknown): string | null {
  if (typeof value !== 'string' || !value.trim()) return null;
  const path = value.trim();
  if (/^https?:\/\//i.test(path)) return path;
  const apiBase = String(import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '');
  return `${apiBase}/${path.replace(/^\/+/, '')}`;
}

// ── P1-Precheck advisory flag + repair-queue evidence rows ─────────────────
// Spec: repair-cases-only-pipeline-drop-gates (subtask 5.3 — HUMAN consumer).
// Read-only display rows mounted inside the EXISTING verification-results
// card: the advisory precheck flag (PrecheckResult / PrecheckFailedStep /
// PrecheckFailedReason, stamped by the case importer) plus the flagged
// case's repair_queue.json evidence entries (attached to the detail JSON by
// the backend GetTestcase API via RepairQueueEvidenceService). No actions,
// no new page — purely informational. Entry fields are snake_case (they
// mirror the Python repair_queue.json artifact verbatim); all fields are
// rendered defensively since entries may be legacy {case_id, reason} rows.
interface PrecheckRepairEntry {
  stage?: string;
  step_no?: number;
  root_cause?: string;
  evidence?: {
    type?: string;
    file?: string;
    lines?: number[];
    excerpt?: string;
    probe?: string;
    target?: string;
    expected?: string;
    actual?: string;
    timestamp?: string;
    screenshot?: string;
  };
  suggested_fix?: string;
  fixable?: string;
  last_verified?: string;
}

const PRECHECK_VERDICT_COLOR: Record<string, string> = {
  passed: 'success',
  failed: 'error',
  skipped: 'warning',
};

/** Static evidence location as "file:start-end" (defensive — fields may be absent). */
function formatStaticLocation(file?: string, lines?: number[]): string {
  if (!file) return '';
  if (Array.isArray(lines) && lines.length > 0) {
    const start = lines[0];
    const end = lines[lines.length - 1];
    return start === end ? `${file}:${start}` : `${file}:${start}-${end}`;
  }
  return file;
}

const PrecheckFlagRows: React.FC<{ detail: any }> = ({ detail }) => {
  const verdict = typeof detail?.PrecheckResult === 'string' ? detail.PrecheckResult : 'not_run';
  const entries: PrecheckRepairEntry[] = Array.isArray(detail?.PrecheckRepairEntries)
    ? detail.PrecheckRepairEntries
    : [];
  // Only flagged cases render rows — no noise for clean / untouched cases.
  if (verdict !== 'failed' && entries.length === 0) return null;
  return (
    <div style={{ margin: '8px 16px 0', padding: '10px 16px', background: '#fffbe6', borderRadius: 8, border: '1px solid #ffe58f' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <WarningOutlined style={{ color: '#faad14', flexShrink: 0 }} />
        <span style={{ fontWeight: 600, fontSize: 13, color: '#d48806' }}>Precheck Result</span>
        <Tag color={PRECHECK_VERDICT_COLOR[verdict] || 'default'} style={{ fontSize: 11, lineHeight: '16px', padding: '0 6px' }}>
          {verdict}
        </Tag>
        {verdict === 'failed' && detail?.PrecheckFailedStep != null && (
          <span style={{ fontSize: 12, color: '#8c8c8c' }}>Failed step {detail.PrecheckFailedStep}</span>
        )}
      </div>
      {verdict === 'failed' && detail?.PrecheckFailedReason && (
        <div style={{ marginTop: 4, fontSize: 12, color: '#595959', wordBreak: 'break-word' }}>
          {detail.PrecheckFailedReason}
        </div>
      )}
      {entries.map((entry, idx) => {
        const ev = entry?.evidence;
        const staticLocation = ev?.type === 'static' ? formatStaticLocation(ev.file, ev.lines) : '';
        return (
          <div key={idx} style={{ marginTop: 8, paddingTop: 8, borderTop: '1px dashed #ffe58f' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
              <Tag style={{ fontSize: 11, lineHeight: '16px', padding: '0 6px', color: '#595959', background: '#fafafa', borderColor: '#d9d9d9' }}>
                {entry.stage || 'repair_queue'}
              </Tag>
              {entry.root_cause && (
                <span style={{ fontSize: 12, color: '#595959', wordBreak: 'break-word' }}>{entry.root_cause}</span>
              )}
              {entry.fixable && (
                <Tag color={entry.fixable === 'cases_only' ? 'blue' : 'purple'} style={{ fontSize: 11, lineHeight: '16px', padding: '0 6px' }}>
                  {entry.fixable === 'cases_only' ? 'cases only' : 'source-driven'}
                </Tag>
              )}
            </div>
            {staticLocation && (
              <div style={{ marginTop: 4, fontSize: 11, fontFamily: 'monospace', color: '#1890ff', wordBreak: 'break-all' }}>
                {staticLocation}
              </div>
            )}
            {ev?.type === 'static' && ev.excerpt && (
              <pre style={{
                margin: '4px 0 0', padding: 8, background: '#fff', border: '1px solid #f0f0f0',
                borderRadius: 4, fontSize: 11, lineHeight: '16px', maxHeight: 160, overflow: 'auto',
                color: '#595959', whiteSpace: 'pre-wrap', wordBreak: 'break-word',
              }}>
                {ev.excerpt}
              </pre>
            )}
            {ev?.type === 'probe' && (
              <div style={{ marginTop: 4, fontSize: 11, lineHeight: '16px' }}>
                {(ev.probe || ev.target) && (
                  <div style={{ color: '#8c8c8c', wordBreak: 'break-all' }}>
                    {ev.probe}{ev.probe && ev.target ? ' → ' : ''}{ev.target}
                  </div>
                )}
                {ev.expected != null && (
                  <div style={{ color: '#389e0d', wordBreak: 'break-word' }}>Expected: {ev.expected}</div>
                )}
                {ev.actual != null && (
                  <div style={{ color: '#f5222d', wordBreak: 'break-word' }}>Actual: {ev.actual}</div>
                )}
                {(ev.timestamp || ev.screenshot) && (
                  <div style={{ color: '#8c8c8c', wordBreak: 'break-all' }}>
                    {ev.timestamp}{ev.timestamp && ev.screenshot ? ' · ' : ''}{ev.screenshot}
                  </div>
                )}
              </div>
            )}
            {entry.suggested_fix && (
              <div style={{ marginTop: 4, fontSize: 12, color: '#595959', wordBreak: 'break-word' }}>
                <span style={{ color: '#d48806' }}>Suggested fix:</span> {entry.suggested_fix}
              </div>
            )}
            {entry.last_verified && (
              <div style={{ marginTop: 2, fontSize: 11, color: '#bfbfbf' }}>Last verified: {entry.last_verified}</div>
            )}
          </div>
        );
      })}
    </div>
  );
};

interface WriteBackStatus {
  IsWriteBackCompleted: boolean;
  HasArchive: boolean;
  ArchiveId: number;
}

interface RunResultsPanelProps {
  currentView: 'edit' | 'run';
  isRunActionLocked: boolean;
  hasRunData: boolean;
  aiAndUserMessage: TestResult;
  totalSteps: number;
  currentStep: number | null;
  completedSteps: number;
  isStepLocked: (stepNo: number) => boolean;
  stepRefs: React.MutableRefObject<(HTMLDivElement | null)[]>;
  detail: any;
  autoStepLock: boolean;
  setSelectedMcpToolId: (v: string) => void;
  setIsMCPToolsModalVisible: (v: boolean) => void;
  downLoadScript: () => void;
  setMediaMode: (v: 'screenshot' | 'video') => void;
  setCurrentVideoUrl: (v: string) => void;
  mediaSource: { ScreenShortList: string[]; VideoUrl: string };
  onOpenDebugInfo?: () => void;
  onViewTrace?: () => void;
  stepLockStatus?: { LockedStepCount: number; TotalStepCount: number };
  isLockQuery: boolean;
  runPhase: 'idle' | 'saving' | 'preprocessing' | 'submitting' | 'waiting';
  runMode: 'standard' | 'fromStart' | null;
  preprocessInfo: PreprocessInfo | null;
  onRefresh?: () => void;
  testStepComplete?: { action: string; expectation: string; step_no: number; parameter?: string; screenshotUrl?: string }[];
  writeBackStatus: WriteBackStatus | null;
  runSourceLabel?: string | null;
  runSourceColor?: string;
  /**
   * Unified per-step screenshot mapping (spec step-driven-page-design).
   * Used to determine if a step has screenshots via getStepScreenshotIndex.
   */
  stepScreenshots?: Array<{ stepNo: number; urls: string[] }>;
  /**
   * Click a step row in run results → jump the left Carousel to that step's screenshot.
   * Reuses the existing mediaSource.ScreenShortList Carousel (no separate screenshot panel).
   * Parent (testCasePage) implements this using runMonitor.carouselRef.
   */
  onStepClick?: (stepNo: number) => void;
}

export const RunResultsPanel: React.FC<RunResultsPanelProps> = ({
  currentView, isRunActionLocked, hasRunData, aiAndUserMessage,
  totalSteps, currentStep, completedSteps, isStepLocked, stepRefs,
  detail, autoStepLock, setSelectedMcpToolId,
  setIsMCPToolsModalVisible, downLoadScript, setMediaMode,
  setCurrentVideoUrl, mediaSource: _mediaSource,
  onOpenDebugInfo, onViewTrace,
  stepLockStatus, isLockQuery, runPhase, runMode, preprocessInfo,
  onRefresh,
  testStepComplete,
  writeBackStatus,
  runSourceLabel,
  runSourceColor,
  stepScreenshots,
  onStepClick,
}) => {
  const [expandedTracebacks, setExpandedTracebacks] = useState<Record<string, boolean>>({});
  const [undoWriteBackLoading, setUndoWriteBackLoading] = useState(false);
  const [gapDrawerOpen, setGapDrawerOpen] = useState(false);
  const [originalStepsVisible, setOriginalStepsVisible] = useState(false);
  const [originalStepsData, setOriginalStepsData] = useState<any>(null);
  const [originalStepsLoading, setOriginalStepsLoading] = useState(false);

  // Full-case Copilot execution returns authoritative per-instruction rows in
  // StepsDetail. The legacy runner's TestStepComplete can be stale (for example,
  // 11 script rows for a 13-instruction Copilot run), so prefer the case results.
  const runStepsDetail = aiAndUserMessage?.StepsDetail || [];
  const copilotRunReport = React.useMemo(
    () => buildCopilotRunReport(
      aiAndUserMessage?.ExecutionTraces,
      runStepsDetail,
      !!aiAndUserMessage?.Finished,
    ),
    [aiAndUserMessage?.ExecutionTraces, runStepsDetail, aiAndUserMessage?.Finished],
  );
  const {
    isCopilotCaseResult: hasPersistedCopilotResult,
    steps: persistedRunStepsDetail,
  } = normalizeCopilotCaseResults(runStepsDetail);
  const isCopilotCaseResult = copilotRunReport.hasSnapshot || hasPersistedCopilotResult;
  const displayRunStepsDetail = copilotRunReport.hasSnapshot
    ? copilotRunReport.stepsDetail : persistedRunStepsDetail;
  const displayTotalSteps = copilotRunReport.hasSnapshot
    ? copilotRunReport.steps.length
    : hasPersistedCopilotResult ? displayRunStepsDetail.length : totalSteps;
  const displayCurrentStep = copilotRunReport.hasSnapshot
    ? (copilotRunReport.activeStepNo ?? currentStep) : currentStep;
  const displayCompletedSteps = copilotRunReport.hasSnapshot
    ? copilotRunReport.completedCount
    : hasPersistedCopilotResult
    ? displayRunStepsDetail.filter((step) => !!step.ActualResult?.trim()).length
    : completedSteps;
  const hasVisibleRunData = hasRunData || copilotRunReport.hasSnapshot;
  const copilotActivityRows = selectCopilotProgressTraces(aiAndUserMessage?.ExecutionTraces)
    .reverse()
    .map((trace) => {
      try {
        return { trace, detail: JSON.parse(trace.OutputSnapshot || '{}') };
      } catch {
        return { trace, detail: {} as any };
      }
    });
  const copilotActivityView = copilotActivityRows.length > 0 ? (
    <div style={{ margin: '10px 16px', border: '1px solid #d6eaff', borderRadius: 6, overflow: 'hidden' }}>
      <div style={{ background: '#f0f8ff', padding: '7px 10px', fontWeight: 600, fontSize: 12, color: '#1677ff' }}>
        Copilot activity{aiAndUserMessage?.Finished ? ' — complete' : ' — working'}
      </div>
      {copilotActivityRows.map(({ detail }, index) => {
        const screenshotUrl = resolveCopilotScreenshotUrl(detail.screenshot_url);
        return (
          <div key={`${detail.step_no ?? 'case'}-${detail.event ?? index}-${index}`} style={{ padding: '6px 10px', borderTop: '1px solid #f0f0f0', fontSize: 12, color: '#595959', display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 }}>
            <div>
              {detail.step_no ? `Step ${detail.step_no}` : 'Case'}
              {detail.tool ? ` · ${detail.tool}` : ''}
              {detail.action ? ` · ${detail.action}` : ''}
              {detail.step_status ? ` · ${detail.step_status}` : detail.event ? ` · ${detail.event}` : ''}
            </div>
            {screenshotUrl && (
              <a href={screenshotUrl} target="_blank" rel="noreferrer" title="Open Copilot action screenshot">
                <img
                  src={screenshotUrl}
                  alt={`Copilot screenshot for step ${detail.step_no ?? 'case'}`}
                  loading="lazy"
                  style={{ width: 96, maxHeight: 150, objectFit: 'contain', border: '1px solid #d9d9d9', borderRadius: 4, display: 'block' }}
                />
              </a>
            )}
          </div>
        );
      })}
    </div>
  ) : null;

  const handleUndoWriteBack = async () => {
    if (!detail?.Id) return;

    setUndoWriteBackLoading(true);
    try {
      const response = await UndoWriteBackCompleted({ testCaseId: Number(detail.Id) });
      if (response.data?.Tag === 1) {
        message.success('WriteBack completed status cleared. You can now run from start.');
        onRefresh?.();
      } else {
        message.error(response.data?.Message || 'Failed to undo writeback');
      }
    } catch (error: any) {
      message.error('Failed to undo writeback: ' + (error.message || 'Unknown error'));
    } finally {
      setUndoWriteBackLoading(false);
    }
  };

  // 查看原始步骤
  const handleViewOriginalSteps = async () => {
    if (!detail?.Id) return;

    setOriginalStepsLoading(true);
    setOriginalStepsVisible(true);
    try {
      const response = await GetOriginalSteps({ testCaseId: detail.Id as any });
      if (response.data?.Tag === 1) {
        setOriginalStepsData(response.data.Data);
      } else {
        message.error(response.data?.Message || 'Failed to load original steps');
      }
    } catch (error: any) {
      message.error('Failed to load original steps: ' + (error.message || 'Unknown error'));
    } finally {
      setOriginalStepsLoading(false);
    }
  };

  useEffect(() => {
    if (!aiAndUserMessage?.Finished || !aiAndUserMessage?.StepsDetail) return;
    // P-Fix-StepOffset: use StepNo from backend (not index+1) for the scroll target,
    // because auxiliary-step filtering means index != stepNo - 1.
    const firstFailed = aiAndUserMessage.StepsDetail.find((s) => !s.IsSuccess);
    if (!firstFailed) return;
    const stepNo = (firstFailed as any).StepNo
      || (aiAndUserMessage.StepsDetail.indexOf(firstFailed) + 1);
    const el = document.getElementById(`run-result-step-${stepNo}`);
    if (el) {
      setTimeout(() => {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }, 300);
    }
  }, [aiAndUserMessage?.Finished, aiAndUserMessage?.StepsDetail]);

  const toggleTraceback = (stepIndex: number | string) => {
    setExpandedTracebacks((prev) => ({ ...prev, [stepIndex]: !prev[stepIndex] }));
  };

  return (
    <>
      {/* P1-Precheck advisory flag + repair-queue evidence (read-only, always
          on top of the verification-results card so it is visible in every
          panel state: idle / queued / running / finished / no data). */}
      <PrecheckFlagRows detail={detail} />
      {isRunActionLocked && displayTotalSteps > 0 && (
        <div style={{ padding: '8px 16px', borderBottom: '1px solid #f0f0f0' }}>
          <Progress percent={displayTotalSteps > 0 ? Math.round((displayCompletedSteps / displayTotalSteps) * 100) : 0} size="small"
            status={aiAndUserMessage?.Finished && (copilotRunReport.hasSnapshot
              ? copilotRunReport.steps.some((step) => step.status === 'failed' || step.status === 'blocked')
              : aiAndUserMessage.StepsDetail?.some((s) => !s.IsSuccess)) ? 'exception' : 'active'}
            format={() => `${displayCompletedSteps}/${displayTotalSteps} steps`} />
        </div>
      )}
      {isRunActionLocked && Number(detail?.PlatformInt) === 1
        && (detail?.RunStatus === 2 || detail?.RunStatus === 5) && (
        <div style={{ padding: '8px 16px', color: '#666', fontSize: 12, lineHeight: '18px' }}>
          Copilot owns the full Android case and is using the enabled mobile tools. The runner is waiting for its step outcomes; only returned, verified outcomes are marked passed.
        </div>
      )}
      {isRunActionLocked && runSourceLabel && runPhase === 'idle' && (
        <div style={{ background: (runSourceColor || '#1890ff') + '10', borderLeft: `3px solid ${runSourceColor || '#1890ff'}`, padding: '10px 16px', margin: '0 16px 8px', borderRadius: 4, display: 'flex', alignItems: 'center', gap: 8 }}>
          {detail.RunStatus === 1 || detail.RunStatus === 4
            ? <ClockCircleOutlined style={{ color: runSourceColor || '#1890ff', fontSize: 16 }} />
            : <ThunderboltOutlined style={{ color: runSourceColor || '#1890ff', fontSize: 16 }} />
          }
          <span style={{ fontWeight: 600, color: runSourceColor || '#1890ff', fontSize: 13 }}>
            {detail.RunStatus === 4 ? 'Waiting for upstream' : detail.RunStatus === 1 ? 'Queued' : 'Running'} in {runSourceLabel}
          </span>
          <span style={{ color: '#666', fontSize: 12, marginLeft: 4 }}>
            <InfoCircleOutlined style={{ marginRight: 4 }} />
            Run button is disabled. Please wait or force stop.
          </span>
        </div>
      )}
      {runPhase !== 'idle' ? (
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: '40px 20px', gap: 0 }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16, width: '100%', maxWidth: 320 }}>
            {(() => {
              const phases = runMode === 'fromStart'
                ? [
                    { key: 'submitting', label: 'Submitting to AI agent' },
                    { key: 'waiting', label: 'Waiting for execution' },
                  ]
                : [
                    { key: 'saving', label: 'Saving steps' },
                    { key: 'preprocessing', label: 'Preprocessing variables' },
                    { key: 'submitting', label: 'Submitting to AI agent' },
                    { key: 'waiting', label: 'Waiting for execution' },
                  ];
              const phaseOrder = runMode === 'fromStart'
                ? ['submitting', 'waiting'] as const
                : ['saving', 'preprocessing', 'submitting', 'waiting'] as const;
              const currentIdx = phaseOrder.indexOf(runPhase as any);
              return phases.map((phase) => {
                const idx = phaseOrder.indexOf(phase.key as any);
                const status: 'done' | 'current' | 'future' = idx < currentIdx ? 'done' : idx === currentIdx ? 'current' : 'future';
                return (
                  <div key={phase.key} style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    {status === 'done' && (
                      <div style={{ width: 22, height: 22, borderRadius: '50%', background: '#52c41a', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                        <span style={{ color: '#fff', fontSize: 12, lineHeight: 1 }}>✓</span>
                      </div>
                    )}
                    {status === 'current' && (
                      <div style={{ width: 22, height: 22, borderRadius: '50%', background: '#1890ff', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                        <LoadingOutlined style={{ color: '#fff', fontSize: 12 }} />
                      </div>
                    )}
                    {status === 'future' && (
                      <div style={{ width: 22, height: 22, borderRadius: '50%', background: '#f0f0f0', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                        <span style={{ color: '#bfbfbf', fontSize: 12, lineHeight: 1 }}>○</span>
                      </div>
                    )}
                    <span style={{
                      fontSize: 14,
                      fontWeight: status === 'current' ? 600 : 400,
                      color: status === 'current' ? '#1890ff' : status === 'done' ? '#52c41a' : '#bfbfbf',
                    }}>
                      {phase.label}
                    </span>
                  </div>
                );
              });
            })()}
            {runPhase === 'preprocessing' && preprocessInfo && (
              <div style={{ marginTop: 12, padding: '8px 12px', background: '#f6ffed', borderRadius: 6, fontSize: 12, color: '#52c41a', border: '1px solid #b7eb8f' }}>
                <div style={{ fontWeight: 600, marginBottom: 4 }}>Preprocess Result</div>
                {preprocessInfo.OutVariables.length > 0 && (
                  <div style={{ marginBottom: 4 }}>
                    <span style={{ color: '#1890ff' }}>Out:</span> {preprocessInfo.OutVariables.map(v => `${v.UserVarName}=${v.ResolvedValue || v.OriginalValue}`).join(', ')}
                  </div>
                )}
                {preprocessInfo.InVariables.length > 0 && (
                  <div style={{ marginBottom: 4 }}>
                    <span style={{ color: '#722ed1' }}>In:</span> {preprocessInfo.InVariables.map(v => `${v.UserVarName}${v.ResolvedValue ? '=' + v.ResolvedValue : '(unresolved)'}`).join(', ')}
                  </div>
                )}
                {preprocessInfo.CascadeCases.length > 0 && (
                  <div>
                    <span style={{ color: '#fa8c16' }}>Cascade:</span> {preprocessInfo.CascadeCases.map(c => `#${c.TestCaseId}→[${c.ProvidedVariables.join(',')}]`).join('; ')}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      ) : !hasVisibleRunData && aiAndUserMessage?.FailurePhase ? (
        <div style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '12px 16px', background: '#fff2f0', borderRadius: 8, border: '1px solid #ffccc7' }}>
            <ExclamationCircleOutlined style={{ fontSize: 20, color: '#f5222d', flexShrink: 0 }} />
            <div style={{ flex: 1 }}>
              <div style={{ fontWeight: 600, fontSize: 14, color: '#f5222d', marginBottom: 4 }}>
                Execution Failed — {aiAndUserMessage.FailurePhase}
              </div>
              <div style={{ fontSize: 13, color: '#595959', lineHeight: '20px' }}>
                {aiAndUserMessage.FailureMessage}
              </div>
            </div>
          </div>
          {aiAndUserMessage.FailureSuggestion && (
            <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8, padding: '12px 16px', background: '#fffbe6', borderRadius: 8, border: '1px solid #ffe58f' }}>
              <WarningOutlined style={{ fontSize: 16, color: '#faad14', marginTop: 2, flexShrink: 0 }} />
              <div style={{ flex: 1 }}>
                <div style={{ fontWeight: 600, fontSize: 13, color: '#d48806', marginBottom: 4 }}>Suggestion</div>
                <div style={{ fontSize: 13, color: '#595959', lineHeight: '20px' }}>{aiAndUserMessage.FailureSuggestion}</div>
              </div>
            </div>
          )}
          {aiAndUserMessage.ExecutionTraces && aiAndUserMessage.ExecutionTraces.length > 0 && (
            <div style={{ border: '1px solid #f0f0f0', borderRadius: 8, overflow: 'hidden' }}>
              <div style={{ background: '#fafafa', padding: '8px 16px', fontWeight: 600, fontSize: 13, borderBottom: '1px solid #f0f0f0', display: 'flex', alignItems: 'center', gap: 6 }}>
                <BugOutlined /> Execution Trace
              </div>
              {aiAndUserMessage.ExecutionTraces.map((trace, idx) => (
                <div key={idx} style={{ padding: '8px 16px', borderBottom: idx < aiAndUserMessage.ExecutionTraces!.length - 1 ? '1px solid #f5f5f5' : 'none', display: 'flex', alignItems: 'flex-start', gap: 8 }}>
                  <span style={{ fontSize: 13 }}>{trace.Status === 'Success' ? '✅' : trace.Status === 'Failed' ? '❌' : '⏳'}</span>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                      <span style={{ fontWeight: 500, fontSize: 13 }}>{trace.Phase}</span>
                      <Tag color={trace.Status === 'Success' ? 'success' : trace.Status === 'Failed' ? 'error' : 'processing'} style={{ fontSize: 11, lineHeight: '16px', padding: '0 4px' }}>
                        {trace.Status}
                      </Tag>
                      {trace.DurationMs != null && (
                        <span style={{ fontSize: 11, color: '#999' }}>{trace.DurationMs < 1000 ? `${trace.DurationMs}ms` : `${(trace.DurationMs / 1000).toFixed(1)}s`}</span>
                      )}
                    </div>
                    {trace.ErrorMessage && (
                      <div style={{ fontSize: 12, color: '#f5222d', marginTop: 2, wordBreak: 'break-word' }}>{trace.ErrorMessage}</div>
                    )}
                    {trace.Suggestion && (
                      <div style={{ fontSize: 12, color: '#faad14', marginTop: 2 }}>💡 {trace.Suggestion}</div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
          <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
            {onViewTrace && (
              <Button size="small" icon={<BugOutlined />} onClick={onViewTrace}>Full Trace</Button>
            )}
            {onOpenDebugInfo && (
              <Button size="small" icon={<BugOutlined />} onClick={onOpenDebugInfo}>Debug Info</Button>
            )}
            <Button size="small" icon={<ThunderboltOutlined />} onClick={() => setGapDrawerOpen(true)}>Action Gap Detector</Button>
          </div>
        </div>
      ) : !hasVisibleRunData ? (
        <div>
          {copilotActivityView}
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: '80px 20px', color: '#8D9299', textAlign: 'center' }}>
            <div style={{ width: 64, height: 64, borderRadius: '50%', background: '#F7F9FA', display: 'flex', alignItems: 'center', justifyContent: 'center', marginBottom: 16 }}>
              <PlayCircleOutlined style={{ fontSize: 28, color: '#BFBFBF' }} />
            </div>
            <div style={{ fontSize: 16, fontWeight: 500, color: '#595959', marginBottom: 8 }}>No Execution Data Yet</div>
            <div style={{ fontSize: 14, color: '#8D9299', maxWidth: 320, lineHeight: '22px' }}>Click "Run From Start" to begin execution, or edit test steps in the left panel first.</div>
          </div>
        </div>
      ) : (
        <>
          {currentView === 'run' && (
            <div style={{ background: '#e6f7ff', padding: '8px 16px', borderBottom: '1px solid #91d5ff', fontWeight: 600, fontSize: '14px', color: '#1890ff', display: 'flex', alignItems: 'center', gap: '8px' }}>
              <CaretRightOutlined /> Run Results — Step {aiAndUserMessage?.Finished ? displayTotalSteps : (displayCurrentStep ?? 0)}/{displayTotalSteps}
              <div style={{ flex: 1 }} />
              {stepLockStatus && stepLockStatus.LockedStepCount > 0 && (
                <Tooltip title={`${stepLockStatus.LockedStepCount}/${stepLockStatus.TotalStepCount} steps locked`}>
                  <span style={{ fontSize: '12px', color: '#faad14', display: 'inline-flex', alignItems: 'center', gap: '2px', marginLeft: '8px' }}>
                    <LockOutlined /> {stepLockStatus.LockedStepCount}/{stepLockStatus.TotalStepCount}
                  </span>
                </Tooltip>
              )}

            </div>
          )}
          {copilotActivityView}
          {(detail.RunStatus === 1 || detail.RunStatus === 4) && runPhase === 'idle' && !runSourceLabel && (
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: '60px 20px', color: '#999' }}>
              <Spin size="large" />
              <div style={{ marginTop: 16, fontSize: 16 }}>{detail.RunStatus === 4 ? 'Waiting for upstream case to finish...' : 'Queued, waiting to run...'}</div>
              <div style={{ marginTop: 8, fontSize: 13, color: '#bbb' }}>{detail.RunStatus === 4 ? 'This test case depends on another case and will start automatically once upstream completes' : 'This test case is in the queue and will start automatically'}</div>
            </div>
          )}
          {currentView === 'run' && (
            <div className="run-results-table" style={{ padding: '0 16px' }}>
              <div style={{ display: 'flex', background: '#fafafa', borderBottom: '2px solid #f0f0f0', fontWeight: 600, padding: '10px 0', fontSize: '14px', color: '#666' }}>
                <div style={{ flex: '0 0 50px', textAlign: 'center' }}>#</div>
                <div style={{ flex: 3, paddingLeft: '8px' }}>Test Step</div>
                <div style={{ flex: 3, paddingLeft: '8px' }}>Actual Result</div>
                <div style={{ flex: '0 0 60px', paddingLeft: '8px' }}>MCP</div>
                <div style={{ flex: '0 0 80px', textAlign: 'center' }}>Result</div>
                <div style={{ flex: 2, paddingLeft: '8px' }}>Expected</div>
              </div>
              {(() => {
                const stepsDetail = displayRunStepsDetail;
                // P-Fix-StepConsistency: build step number → detail map for O(1) lookup.
                // Backend includes StepNo in StepsDetail entries (parsed from "26. " prefix).
                // CRITICAL: do NOT fall back to idx+1 when StepNo is 0/missing.
                // The old fallback caused silent step-number misalignment: a RunResult
                // with missing/0 StepNo would borrow the index position and overwrite
                // the correct step's result in the map → run view showed wrong action/
                // status vs edit view & trace. Now: StepNo must be a positive number
                // to enter the map; unmatched steps render as skipped/pending (safe).
                const stepDetailByNo = new Map<number, typeof stepsDetail[number]>();
                stepsDetail.forEach((s) => {
                  const sno = (s as any).StepNo;
                  if (typeof sno === 'number' && sno > 0) {
                    stepDetailByNo.set(sno, s);
                  } else if (typeof sno === 'string' && /^\d+$/.test(sno)) {
                    const parsed = parseInt(sno, 10);
                    if (parsed > 0) stepDetailByNo.set(parsed, s);
                  }
                  // else: StepNo missing/0 → skip (do NOT fallback to idx+1)
                });

                // P-Fix-RunViewEditViewSync: testStepComplete is already filtered
                // (it comes from runMonitor.displaySteps which filters auxiliary steps).
                // Do NOT filter again — double filtering is harmless but misleading.
                const filteredSteps = !isCopilotCaseResult && testStepComplete && testStepComplete.length > 0
                  ? testStepComplete
                  : null;

                const renderCount = isCopilotCaseResult
                  ? stepsDetail.length
                  : filteredSteps
                  ? filteredSteps.length
                  : Math.max(stepsDetail.length, totalSteps);
                const isFinished = aiAndUserMessage?.Finished === true;
                return Array.from({ length: renderCount }, (_, i) => {
                const stepNum = isCopilotCaseResult
                  ? (Number((stepsDetail[i] as any)?.StepNo) || i + 1)
                  : filteredSteps ? filteredSteps[i].step_no : (i + 1);
                // P-Fix-DuplicateRow: REMOVED `?? stepsDetail[i]` index fallback.
                // When stepDetailByNo.get(stepNum) returns undefined, it means this
                // step (from TestStepComplete) has no matching RunResult — either
                // not yet executed, or TestStepComplete was edited after the run.
                // The old fallback borrowed ANOTHER step's result by index, causing
                // two rows to display the same RunResult content (duplicate rows).
                // Now: undefined stepDetail → hasResult=false → renders as skipped/pending.
                const stepDetail = stepDetailByNo.get(stepNum);
                const isCurrent = displayCurrentStep !== null && displayCurrentStep !== undefined
                  && stepNum === displayCurrentStep && !isFinished;
                // P-Fix: a step "has a result" only when ActualResult is non-empty.
                // A StepsDetail entry without ActualResult is the in-progress step — it must
                // NOT render as ✅/❌ (would be misleading). Previously the `isCompleted`
                // heuristic was used; we now check ActualResult directly which is more precise.
                const hasResult = !!stepDetail?.ActualResult && stepDetail.ActualResult.trim() !== '';

                // Branch 1: step has actual result → render completed/failed row (✅/❌)
                if (hasResult) {
                  // Keep Copilot's blocked instructions distinct from executed failures.
                  const decoded = decodeActualResult(stepDetail.ActualResult);
                  const isSkippedResult = ['skipped', 'blocked', 'not_attempted']
                    .includes((decoded?.status || '').toLowerCase());
                  const stepStatusIcon = isSkippedResult ? '⏭️' : stepDetail.IsSuccess ? '✅' : '❌';
                  const lockIcon = isStepLocked(stepNum) && stepDetail.IsSuccess && autoStepLock ? '🔒' : '';
                  // P-Fix-RunViewEditViewSync: use TestStepComplete action text (same as
                  // edit view), not RunResult TestSteps text (which may differ if case
                  // was edited after the run — e.g., recording insertion, step reorder).
                  const stepAction = filteredSteps
                    ? (filteredSteps[i].action || '')
                    : stripStepNumber(stepDetail.TestSteps);
                  const l1Label = stepDetail.IsSuccess
                    ? formatL1Verify(decoded?.l1Verify ?? null, decoded?.l1RootCause ?? null, stepAction, decoded)
                    : null;
                  // Step-driven linkage (spec step-driven-page-design):
                  // unified canJump check via getStepScreenshotIndex — works
                  // for both execution and recording screenshots.
                  const canJumpScreenshot = !!onStepClick && stepScreenshots
                    ? getStepScreenshotIndex(stepScreenshots, stepNum) !== null
                    : false;
                  return (
                    <React.Fragment key={i}>
                    <div id={`run-result-step-${stepNum}`} ref={(el) => { stepRefs.current[i] = el; }}
                      onClick={() => { if (canJumpScreenshot) onStepClick!(stepNum); }}
                      style={{
                        display: 'flex', padding: '10px 0', borderBottom: '1px solid #f0f0f0',
                        alignItems: 'flex-start', fontSize: '14px',
                        background: isSkippedResult ? '#fafafa' : (!stepDetail.IsSuccess ? '#fff1f0' : (i % 2 === 0 ? '#fff' : '#fafafa')),
                        cursor: canJumpScreenshot ? 'pointer' : 'default',
                        transition: 'background 0.15s ease',
                      }}>
                      <div style={{ flex: '0 0 50px', textAlign: 'center', color: '#999', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: '2px', paddingTop: '2px' }}>
                        {stepStatusIcon}{lockIcon} {stepNum}
                        {isStepLocked(stepNum) && !lockIcon && <LockOutlined style={{ fontSize: '14px', color: '#faad14' }} />}
                      </div>
                      <div style={{ flex: 3, paddingLeft: '8px', wordBreak: 'break-word', paddingTop: '2px' }}>
                        {/* P-Fix-RunViewEditViewSync: show TestStepComplete action text
                            (same as edit view), not RunResult TestSteps text. */}
                        {filteredSteps ? (filteredSteps[i].action || '') : stripStepNumber(stepDetail.TestSteps)}
                      </div>
                      <div style={{ flex: 3, paddingLeft: '8px', wordBreak: 'break-word', paddingTop: '2px' }}>
                        {isSkippedResult ? (
                          <span style={{ color: '#999', fontSize: 13, lineHeight: '20px' }}>
                            {decoded?.errorMessage || 'Step was not attempted'}
                          </span>
                        ) : stepDetail.IsSuccess ? (
                          <>
                            {/* Pass 时显示"做了什么验证通过了"的简单事实描述。
                                有 l1RootCause 时显示红色问题码标签；
                                否则显示绿色事实描述（URL/DOM 变化等）。
                                status:pass 已由 ✅ 图标表示，不重复显示原始 JSON。 */}
                            {l1Label && decoded?.l1RootCause ? (
                              <div style={{ display: 'flex', alignItems: 'flex-start', gap: 4 }}>
                                <InfoCircleOutlined style={{ color: '#f5222d', fontSize: 12, marginTop: 2, flexShrink: 0 }} />
                                <span style={{
                                  color: '#f5222d',
                                  fontSize: 12,
                                  lineHeight: '18px',
                                  fontFamily: 'monospace',
                                  background: '#fff1f0',
                                  padding: '1px 6px',
                                  borderRadius: 3,
                                  border: '1px solid #ffccc7',
                                }}>
                                  {l1Label}
                                </span>
                              </div>
                            ) : (
                              <span style={{
                                color: decoded?.warning ? '#faad14' : '#52c41a',
                                fontSize: 13,
                                lineHeight: '20px',
                              }}>
                                {l1Label || decoded?.warning || 'action completed'}
                              </span>
                            )}
                            {/* P-VerifiedValuesDisplay: surface expected values as verified results.
                             * Shows when expectedValues is present (verify steps with CrossStepAutoLink).
                             * Renders each value with a check (matched) or cross (not matched) icon. */}
                            {decoded?.expectedValues && decoded.expectedValues.length > 0 && (
                              <div style={{ marginTop: 4, fontSize: 11, lineHeight: '16px' }}>
                                <span style={{ color: '#1890ff' }}>Verified values:</span>
                                <div style={{ marginTop: 2, display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                                  {decoded.expectedValues.map((ev, idx) => {
                                    const vvi = decoded.verifiedValues?.find(v => v.value === ev);
                                    const matched = vvi?.matched ?? false;
                                    return (
                                      <span key={idx} style={{
                                        display: 'inline-flex', alignItems: 'center', gap: 2,
                                        padding: '1px 6px', borderRadius: 3, fontSize: 11,
                                        fontFamily: 'monospace',
                                        background: matched ? '#f6ffed' : '#fff1f0',
                                        color: matched ? '#389e0d' : '#f5222d',
                                        border: `1px solid ${matched ? '#b7eb8f' : '#ffccc7'}`,
                                      }}>
                                        {matched ? '✓' : '✗'} {ev}
                                      </span>
                                    );
                                  })}
                                </div>
                                {decoded.verifiedRow && (
                                  <div style={{ marginTop: 2, color: '#595959', fontFamily: 'monospace', fontSize: 10 }}>
                                    row: {decoded.verifiedRow.length > 80 ? decoded.verifiedRow.substring(0, 80) + '...' : decoded.verifiedRow}
                                  </div>
                                )}
                              </div>
                            )}
                          </>
                        ) : (
                          <>
                            {/* Fail 时显示错误信息（从 actualResult 解码），不显示原始 JSON */}
                            {decoded?.errorMessage ? (
                              <div style={{ display: 'flex', alignItems: 'flex-start', gap: 4 }}>
                                <WarningOutlined style={{ color: '#f5222d', fontSize: 12, marginTop: 3, flexShrink: 0 }} />
                                <span style={{ color: '#f5222d', fontSize: 13, lineHeight: '20px' }}>{decoded.errorMessage}</span>
                              </div>
                            ) : (
                              <span style={{ color: '#999' }}>—</span>
                            )}
                            {/* P-Fix-ActualResultRich: 失败步骤展示 intent_hint + root_cause + execution_source + page_url，
                             * 让用户判断是 LLM 误判（如 dropdown 误判为 input）还是 MCP 执行问题。
                             * 用户反馈："每一个失败的步骤，都要把 intenthint 展示在 actual result 里面" */}
                            {decoded?.l1RootCause && (
                              <div style={{ marginTop: 4, display: 'flex', alignItems: 'flex-start', gap: 4 }}>
                                <span style={{
                                  color: '#f5222d', fontSize: 11, fontFamily: 'monospace',
                                  background: '#fff1f0', padding: '1px 6px', borderRadius: 3,
                                  border: '1px solid #ffccc7',
                                }}>
                                  L1:{decoded.l1RootCause}
                                </span>
                              </div>
                            )}
                            {decoded?.intent_hint && (
                              <div style={{ marginTop: 4, fontSize: 11, color: '#595959', lineHeight: '16px' }}>
                                <span style={{ color: '#1890ff' }}>Intent:</span>{' '}
                                {typeof decoded.intent_hint === 'object' ? (
                                  <>
                                    {decoded.intent_hint.action && <span>action={decoded.intent_hint.action}; </span>}
                                    {decoded.intent_hint.target_type && <span>target_type={decoded.intent_hint.target_type}; </span>}
                                    {decoded.intent_hint.label && <span>label=&quot;{decoded.intent_hint.label}&quot;; </span>}
                                    {decoded.intent_hint.context && <span>context={decoded.intent_hint.context}; </span>}
                                    {decoded.intent_hint.container_anchor && (
                                      <span>
                                        container_anchor={'{'}heading:{decoded.intent_hint.container_anchor.heading}
                                        {decoded.intent_hint.container_anchor.container_type ? `, type:${decoded.intent_hint.container_anchor.container_type}` : ''}{'}'}
                                      </span>
                                    )}
                                  </>
                                ) : (
                                  <span>{String(decoded.intent_hint)}</span>
                                )}
                              </div>
                            )}
                            {decoded?.capability_gap && (
                              <div style={{ marginTop: 4, fontSize: 11, lineHeight: '16px' }}>
                                <Tag color="orange" style={{ fontSize: 11, marginRight: 4 }}>
                                  Capability Gap
                                </Tag>
                                <span style={{ color: '#595959' }}>
                                  {decoded.capability_gap.context && <span>ctx={decoded.capability_gap.context}; </span>}
                                  {decoded.capability_gap.action && <span>action={decoded.capability_gap.action}; </span>}
                                  {decoded.capability_gap.target_type && <span>target={decoded.capability_gap.target_type}; </span>}
                                  {decoded.capability_gap.error_pattern && <span>error=&quot;{decoded.capability_gap.error_pattern}&quot;</span>}
                                  {decoded.capability_gap.root_cause_code && <span>; code={decoded.capability_gap.root_cause_code}</span>}
                                </span>
                              </div>
                            )}
                            {(decoded?.execution_source || decoded?.page_url) && (
                              <div style={{ marginTop: 2, fontSize: 11, color: '#8c8c8c' }}>
                                {decoded.execution_source && <span>via {decoded.execution_source}</span>}
                                {decoded.execution_source && decoded.page_url && <span>; </span>}
                                {decoded.page_url && <span>url: {decoded.page_url.length > 60 ? decoded.page_url.substring(0, 60) + '...' : decoded.page_url}</span>}
                              </div>
                            )}
                            {/* P-VerifiedValuesDisplay: surface expected values even on failure
                             * (FILTER_MISMATCH path emits expected_values + verified_values with
                             * matched=false for all). Shows what was searched and that none matched. */}
                            {decoded?.expectedValues && decoded.expectedValues.length > 0 && (
                              <div style={{ marginTop: 4, fontSize: 11, lineHeight: '16px' }}>
                                <span style={{ color: '#1890ff' }}>Expected values:</span>
                                <div style={{ marginTop: 2, display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                                  {decoded.expectedValues.map((ev, idx) => {
                                    const vvi = decoded.verifiedValues?.find(v => v.value === ev);
                                    const matched = vvi?.matched ?? false;
                                    return (
                                      <span key={idx} style={{
                                        display: 'inline-flex', alignItems: 'center', gap: 2,
                                        padding: '1px 6px', borderRadius: 3, fontSize: 11,
                                        fontFamily: 'monospace',
                                        background: matched ? '#f6ffed' : '#fff1f0',
                                        color: matched ? '#389e0d' : '#f5222d',
                                        border: `1px solid ${matched ? '#b7eb8f' : '#ffccc7'}`,
                                      }}>
                                        {matched ? '✓' : '✗'} {ev}
                                      </span>
                                    );
                                  })}
                                </div>
                              </div>
                            )}
                            {decoded?.failed_script && (
                              <div style={{ marginTop: 4 }}>
                                <span
                                  onClick={() => toggleTraceback(`script-${i}`)}
                                  style={{ fontSize: 12, color: '#1890ff', cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: 4 }}
                                >
                                  {expandedTracebacks[`script-${i}`] ? <UpOutlined style={{ fontSize: 10 }} /> : <DownOutlined style={{ fontSize: 10 }} />}
                                  {expandedTracebacks[`script-${i}`] ? 'Hide Script' : 'Show Script'}
                                </span>
                                {expandedTracebacks[`script-${i}`] && (
                                  <pre style={{
                                    marginTop: 4, padding: 8, background: '#f5f5f5', borderRadius: 4,
                                    fontSize: 11, lineHeight: '16px', maxHeight: 200, overflow: 'auto',
                                    color: '#595959', whiteSpace: 'pre-wrap', wordBreak: 'break-all',
                                  }}>
                                    {decoded.failed_script}
                                  </pre>
                                )}
                              </div>
                            )}
                            {decoded?.traceback && (
                              <div style={{ marginTop: 4 }}>
                                <span
                                  onClick={() => toggleTraceback(i)}
                                  style={{ fontSize: 12, color: '#1890ff', cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: 4 }}
                                >
                                  {expandedTracebacks[i] ? <UpOutlined style={{ fontSize: 10 }} /> : <DownOutlined style={{ fontSize: 10 }} />}
                                  {expandedTracebacks[i] ? 'Hide Traceback' : 'Show Traceback'}
                                </span>
                                {expandedTracebacks[i] && (
                                  <pre style={{
                                    marginTop: 4, padding: 8, background: '#f5f5f5', borderRadius: 4,
                                    fontSize: 11, lineHeight: '16px', maxHeight: 200, overflow: 'auto',
                                    color: '#595959', whiteSpace: 'pre-wrap', wordBreak: 'break-all',
                                  }}>
                                    {decoded.traceback}
                                  </pre>
                                )}
                              </div>
                            )}
                          </>
                        )}
                        {(stepDetail.ScreenShortUrls || stepDetail.screenShortUrls || []).map((path, screenshotIndex) => {
                          const screenshotUrl = resolveCopilotScreenshotUrl(path);
                          if (!screenshotUrl) return null;
                          return (
                            <a
                              key={`${stepNum}-copilot-shot-${screenshotIndex}`}
                              href={screenshotUrl}
                              target="_blank"
                              rel="noreferrer"
                              title={`Open screenshot for step ${stepNum}`}
                              onClick={(event) => event.stopPropagation()}
                              style={{ display: 'inline-block', marginTop: 6 }}
                            >
                              <img
                                src={screenshotUrl}
                                alt={`Copilot screenshot for step ${stepNum}`}
                                loading="lazy"
                                style={{ maxWidth: 180, maxHeight: 120, objectFit: 'contain', border: '1px solid #d9d9d9', borderRadius: 4, display: 'block' }}
                              />
                            </a>
                          );
                        })}
                      </div>
                      <div style={{ flex: '0 0 60px', paddingLeft: '8px' }}>
                        {stepDetail.IsMCPTool || stepDetail.isMCPTool ? (
                          <Tag color="blue" style={{ cursor: 'pointer', fontSize: '11px' }}
                            onClick={(e) => {
                              e.stopPropagation();
                              const toolId = stepDetail.MCPToolId || stepDetail.mcpToolId;
                              if (toolId) { setSelectedMcpToolId(String(toolId)); setIsMCPToolsModalVisible(true); }
                            }}
                          >MCP</Tag>
                        ) : '—'}
                      </div>
                      <div style={{ flex: '0 0 80px', textAlign: 'center' }}>
                        <span style={{ display: 'inline-block', padding: '2px 8px', borderRadius: '10px', fontSize: '12px', background: isSkippedResult ? '#f0f0f0' : stepDetail.IsSuccess ? '#52c41a' : '#f5222d', color: isSkippedResult ? '#999' : '#fff' }}>
                          {isSkippedResult ? 'Skipped' : stepDetail.IsSuccess ? 'Pass' : 'Fail'}
                        </span>
                      </div>
                      <div style={{ flex: 2, paddingLeft: '8px', wordBreak: 'break-word', color: '#666' }}>{filteredSteps ? (filteredSteps[i].expectation || stepDetail.ExpectResult || '') : (stepDetail.ExpectResult || stripStepNumber(stepDetail.TestSteps))}</div>
                    </div>
                    </React.Fragment>
                  );
                }

                // Branch 2: run finished but no result for this step → skipped (not pending)
                // P-Fix: previously these rows showed "⏸️ pending" even though the run had ended.
                const copilotInstruction = copilotRunReport.hasSnapshot
                  ? copilotRunReport.steps.find((step) => step.stepNo === stepNum)
                  : undefined;
                const pendingStep = copilotInstruction
                  ? { action: copilotInstruction.stepText, expectation: copilotInstruction.expectation }
                  : testStepComplete?.find(s => s.step_no === stepNum);
                if (isFinished) {
                  return (
                    <div key={i} id={`run-result-step-${stepNum}`} ref={(el) => { stepRefs.current[i] = el; }}
                      style={{ display: 'flex', padding: '10px 0', borderBottom: '1px solid #f0f0f0', alignItems: 'center', fontSize: '14px', color: '#bfbfbf', background: '#fafafa' }}>
                      <div style={{ flex: '0 0 50px', textAlign: 'center', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: '2px' }}>⏭️ {stepNum}</div>
                      <div style={{ flex: 3, paddingLeft: '8px' }}>{pendingStep?.action || '(skipped)'}</div>
                      <div style={{ flex: 3, paddingLeft: '8px' }}>—</div>
                      <div style={{ flex: '0 0 60px', paddingLeft: '8px' }}>—</div>
                      <div style={{ flex: '0 0 80px', textAlign: 'center' }}>
                        <span style={{ display: 'inline-block', padding: '2px 8px', borderRadius: '10px', fontSize: '12px', background: '#f0f0f0', color: '#999' }}>Skipped</span>
                      </div>
                      <div style={{ flex: 2, paddingLeft: '8px', color: '#bfbfbf' }}>{pendingStep?.expectation || '—'}</div>
                    </div>
                  );
                }

                // Branch 3: currently executing step → running row (⏳)
                if (isCurrent) {
                  return (
                    <div key={i} id={`run-result-step-${stepNum}`} ref={(el) => { stepRefs.current[i] = el; }} className="step-running-highlight"
                      style={{ display: 'flex', padding: '10px 0', borderBottom: '1px solid #f0f0f0', alignItems: 'center', fontSize: '14px', background: '#e6f7ff' }}>
                      <div style={{ flex: '0 0 50px', textAlign: 'center', color: '#1890ff', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: '2px' }}>⏳ {stepNum}</div>
                      <div style={{ flex: 3, paddingLeft: '8px', color: '#1890ff', display: 'flex', alignItems: 'center', gap: '6px' }}><LoadingOutlined /> {pendingStep?.action || 'Running...'}</div>
                      <div style={{ flex: 3, paddingLeft: '8px' }}>—</div>
                      <div style={{ flex: '0 0 60px', paddingLeft: '8px' }}>—</div>
                      <div style={{ flex: '0 0 80px', textAlign: 'center' }}>—</div>
                      <div style={{ flex: 2, paddingLeft: '8px', color: '#999' }}>{pendingStep?.expectation || '—'}</div>
                    </div>
                  );
                }

                // Branch 4: not yet started → pending row (⏸️)
                return (
                  <div key={i} id={`run-result-step-${stepNum}`} ref={(el) => { stepRefs.current[i] = el; }}
                    style={{ display: 'flex', padding: '10px 0', borderBottom: '1px solid #f0f0f0', alignItems: 'center', fontSize: '14px', color: '#d9d9d9', background: '#fff' }}>
                    <div style={{ flex: '0 0 50px', textAlign: 'center', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: '2px' }}>⏸️ {stepNum}</div>
                    <div style={{ flex: 3, paddingLeft: '8px' }}>{pendingStep?.action || '(pending)'}</div>
                    <div style={{ flex: 3, paddingLeft: '8px' }}>—</div>
                    <div style={{ flex: '0 0 60px', paddingLeft: '8px' }}>—</div>
                    <div style={{ flex: '0 0 80px', textAlign: 'center' }}>—</div>
                    <div style={{ flex: 2, paddingLeft: '8px', color: '#999' }}>{pendingStep?.expectation || '—'}</div>
                  </div>
                );
              });
            })()}
            </div>
          )}
          {currentView === 'run' && (aiAndUserMessage?.TestStepsOptimized ?
            <Collapse className={`${(aiAndUserMessage?.ScriptGenerated || aiAndUserMessage?.Finished) ? (aiAndUserMessage?.Finished && aiAndUserMessage.StepsDetail?.some((s) => !s.IsSuccess) ? 'step-collapse-failure' : 'step-contain-success') : (!hasVisibleRunData ? 'step-collapse-idle' : 'step-collapse-run')}`} expandIconPosition="end" defaultActiveKey={['1']}
              items={[{ key: '1', label: (<div className='step-layout'>Generate Script</div>), children: <div><div className='step-item'><div className='step-content'>{aiAndUserMessage?.StepsDetail?.map(step => { return <div key={step.TestSteps}>{step.TestSteps} -- {step.IsSuccess.toString()}</div>; })}</div></div><div className="creatScript"><div className='scriptTitle'>Want to see running process in local？</div><div className="btn" onClick={downLoadScript}>Download Script</div></div></div> }]} />
            : '')}
          {currentView === 'run' && (aiAndUserMessage?.ScriptGenerated ?
            <Collapse className={`${(aiAndUserMessage?.VideoSaved || aiAndUserMessage?.Finished) ? (aiAndUserMessage?.Finished && aiAndUserMessage.StepsDetail?.some((s) => !s.IsSuccess) ? 'step-collapse-failure' : 'step-contain-success') : (!hasVisibleRunData ? 'step-collapse-idle' : 'step-collapse-run')}`} expandIconPosition="end" defaultActiveKey={['1']}
              items={[{ key: '1', label: (<div className='step-layout'>Save Video</div>), children: <div><div className=''>{aiAndUserMessage?.VideoSaved ? aiAndUserMessage?.VideoUrl?.split(',').map((url, index) => (<div key={index} className='step-content step-video' onClick={() => { setMediaMode('video'); setCurrentVideoUrl(url); }}><Button type="primary" size="large" icon={<PlayCircleOutlined />}>Watch video {index + 1}</Button></div>)) : <></>}</div></div> }]} />
            : '')}
          {currentView === 'run' && (aiAndUserMessage?.VideoSaved ?
            <Collapse className={`${aiAndUserMessage?.Finished ? (aiAndUserMessage.StepsDetail?.some((s) => !s.IsSuccess) ? 'step-collapse-failure' : 'step-contain-success') : (!hasVisibleRunData ? 'step-collapse-idle' : 'step-collapse-run')}`} expandIconPosition="end" defaultActiveKey={['1']}
              items={[{ key: '1', label: (<div className='step-layout'>Generate video of the running process</div>), children: <div><div className='step-item'><div className='step-content'></div></div></div> }]} />
            : '')}
          {currentView === 'run' && hasVisibleRunData && (
            <div style={{ padding: '12px 16px', borderTop: '1px solid #f0f0f0', display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
              {/* WriteBack Completed 状态标签 */}
              {writeBackStatus?.IsWriteBackCompleted && (
                <Tag color="green" style={{ display: 'flex', alignItems: 'center', gap: '4px', height: '28px', padding: '0 12px' }}>
                  <CheckCircleOutlined /> WriteBack Completed
                </Tag>
              )}
              
              {/* WriteBack 按钮 - 已移至 WriteBackReviewModal（标准步骤写回） */}

              {/* Undo WriteBack Completed 按钮 */}
              {writeBackStatus?.IsWriteBackCompleted && (
                <Button 
                  type="link" 
                  size="small" 
                  icon={<RestOutlined />} 
                  style={{ color: '#1890ff' }} 
                  disabled={isRunActionLocked || isLockQuery}
                  loading={undoWriteBackLoading}
                  onClick={handleUndoWriteBack}
                >
                  Undo WriteBack Completed
                </Button>
              )}

              {/* View Original Steps 按钮 */}
              {writeBackStatus?.IsWriteBackCompleted && writeBackStatus?.HasArchive && (
                <Button 
                  type="link" 
                  size="small" 
                  icon={<EyeOutlined />} 
                  style={{ color: '#8c8c8c' }}
                  onClick={handleViewOriginalSteps}
                >
                  View Original Steps
                </Button>
              )}
            </div>
          )}
          {currentView === 'run' && hasVisibleRunData && (
            <Modal
              title="Original Steps (Before WriteBack)"
              open={originalStepsVisible}
              onCancel={() => setOriginalStepsVisible(false)}
              footer={null}
              width={720}
            >
              {originalStepsLoading ? (
                <div style={{ textAlign: 'center', padding: '40px 0' }}>
                  <Spin />
                </div>
              ) : originalStepsData?.CaseArchive ? (
                <div>
                  <div style={{ marginBottom: 12, color: '#8c8c8c', fontSize: 13 }}>
                    These are the original steps before WriteBack. The current steps have been synced from the execution result.
                  </div>
                  <div style={{ display: 'flex', gap: 16 }}>
                    <div style={{ flex: 1 }}>
                      <div style={{ fontWeight: 600, marginBottom: 8, color: '#595959' }}>Original TestCaseDetail</div>
                      <div style={{ background: '#fafafa', padding: 12, borderRadius: 6, whiteSpace: 'pre-wrap', fontSize: 13, lineHeight: '20px', maxHeight: 400, overflow: 'auto', border: '1px solid #f0f0f0' }}>
                        {originalStepsData.CaseArchive.TestCaseDetail || '(empty)'}
                      </div>
                    </div>
                    <div style={{ flex: 1 }}>
                      <div style={{ fontWeight: 600, marginBottom: 8, color: '#595959' }}>Current TestCaseDetail</div>
                      <div style={{ background: '#f6ffed', padding: 12, borderRadius: 6, whiteSpace: 'pre-wrap', fontSize: 13, lineHeight: '20px', maxHeight: 400, overflow: 'auto', border: '1px solid #b7eb8f' }}>
                        {originalStepsData.TestCase?.TestCaseDetail || '(empty)'}
                      </div>
                    </div>
                  </div>
                </div>
              ) : (
                <div style={{ textAlign: 'center', padding: '40px 0', color: '#8c8c8c' }}>
                  No archive data found. Original steps may not have been saved.
                </div>
              )}
            </Modal>
          )}
        </>
      )}
      <CapabilityGapDrawer open={gapDrawerOpen} onClose={() => setGapDrawerOpen(false)} />
    </>
  );
};

export default RunResultsPanel;
