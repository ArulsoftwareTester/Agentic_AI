import React from 'react';
import { Button, Carousel, Tooltip, Modal } from 'antd';
import { useQuery } from 'react-query';
import {
  LoadingOutlined, LockOutlined, FullscreenOutlined,
  ZoomInOutlined, ZoomOutOutlined, BulbOutlined,
} from '@ant-design/icons';
import type { TestResult, StepLockStatusResult } from '@/types/suite';
import { getStepScreenshotIndex, getStepScreenShortUrls } from './useRunMonitor';
import type { StepScreenshotEntry } from './useRunMonitor';
import { getTipOfTheMoment } from './testCaseTips';
import { normalizeCopilotCaseResults } from '@/utils/copilotCaseResults';
import { buildCopilotRunReport } from '@/utils/copilotRunProgress';
import { decodeActualResult } from '@/utils/decodeActualResult';
import { fetchDailyTips } from '@/api/projectApi';

const TIP_CATEGORY_COLORS: Record<string, string> = {
  writing: '#1890ff',
  debugging: '#fa8c16',
  variables: '#722ed1',
  recording: '#52c41a',
  locator: '#13c2c2',
};

interface RunMonitorProps {
  currentView: 'edit' | 'run';
  isRunActionLocked: boolean;
  isRunLoading: boolean;
  hasRunData: boolean;
  aiAndUserMessage: TestResult;
  mediaSource: { ScreenShortList: string[]; VideoUrl: string };
  totalSteps: number;
  currentStep: number | null;
  completedSteps: number;
  /**
   * Unified per-step screenshot mapping (spec step-driven-page-design).
   * Merges execution + recording screenshots by step number. Used by
   * getStepScreenshotIndex to compute Carousel index for any step.
   */
  stepScreenshots: StepScreenshotEntry[];
  currentCarouselIndex: number;
  mediaMode: 'screenshot' | 'video';
  screenshotScale: number;
  videoLoading: boolean;
  currentVideoUrl: string | undefined;
  environmentName: string;
  previewImageUrl: string | null;
  isMediaFullscreen: boolean;
  stepLockStatus: StepLockStatusResult | null;
  autoStepLock: boolean;
  detail: any;
  selectTestCases: any[];
  /**
   * P-Fix-StepOffset: Steps with original step_no preserved (not overwritten by idx+1).
   * RunMonitor uses displaySteps[i].step_no to render the correct step number and
   * index into StepsDetail (step_no - 1), fixing the offset when auxiliary steps are filtered.
   */
  displaySteps: { step_no: number; action?: string; [key: string]: any }[];
  isStepLocked: (stepNo: number) => boolean;
  setCurrentCarouselIndex: (v: number) => void;
  setMediaMode: (v: 'screenshot' | 'video') => void;
  setScreenshotScale: (fn: (s: number) => number) => void;
  setPreviewImageUrl: (v: string | null) => void;
  setIsMediaFullscreen: (v: boolean) => void;
  setCurrentVideoUrl: (v: string) => void;
  handleForceCancelRun: () => void;
  downLoadScript: () => void;
  stepRefs: React.MutableRefObject<(HTMLDivElement | null)[]>;
  videoRef: React.MutableRefObject<HTMLVideoElement | null>;
  carouselRef: React.MutableRefObject<any>;
  setVideoLoading: (v: boolean) => void;
  SCREENSHOT_ZOOM_MIN: number;
  SCREENSHOT_ZOOM_MAX: number;
  SCREENSHOT_ZOOM_STEP: number;
  /**
   * Startup phase indicator (spec step-driven-page-design UX enhancement).
   * When runPhase !== 'idle', the media area shows a "launching" animation
   * so the user gets immediate feedback after clicking Run, instead of
   * staring at a blank/tip area until the first screenshot arrives.
   */
  runPhase: 'idle' | 'saving' | 'preprocessing' | 'submitting' | 'waiting';
  runMode: 'standard' | 'fromStart' | null;
  /**
   * Instant flag set the moment a Run button is clicked (before runPhase
   * transitions). Lets the launching mask appear with zero latency.
   */
  isRunLaunching?: boolean;
}

export const RunMonitor: React.FC<RunMonitorProps> = ({
  currentView, isRunActionLocked, isRunLoading: _isRunLoading, hasRunData: _hasRunData, aiAndUserMessage,
  mediaSource, totalSteps, currentStep, completedSteps: _completedSteps,
  stepScreenshots,
  currentCarouselIndex, mediaMode, screenshotScale, videoLoading,
  currentVideoUrl, environmentName, previewImageUrl, isMediaFullscreen,
  stepLockStatus: _stepLockStatus, autoStepLock: _autoStepLock, detail: _detail, selectTestCases: _selectTestCases,
  displaySteps,
  isStepLocked, setCurrentCarouselIndex, setMediaMode, setScreenshotScale,
  setPreviewImageUrl, setIsMediaFullscreen, setCurrentVideoUrl,
  handleForceCancelRun: _handleForceCancelRun, downLoadScript, stepRefs: _stepRefs, videoRef, carouselRef,
  setVideoLoading, SCREENSHOT_ZOOM_MIN, SCREENSHOT_ZOOM_MAX, SCREENSHOT_ZOOM_STEP,
  runPhase, runMode, isRunLaunching,
}) => {
  const copilotRunReport = React.useMemo(
    () => buildCopilotRunReport(
      aiAndUserMessage?.ExecutionTraces,
      aiAndUserMessage?.StepsDetail,
      !!aiAndUserMessage?.Finished,
    ),
    [aiAndUserMessage?.ExecutionTraces, aiAndUserMessage?.StepsDetail, aiAndUserMessage?.Finished],
  );
  const { steps: normalizedRunResultSteps } = React.useMemo(
    () => normalizeCopilotCaseResults(aiAndUserMessage?.StepsDetail),
    [aiAndUserMessage?.StepsDetail],
  );
  const runResultStepDetails = copilotRunReport.hasSnapshot
    ? copilotRunReport.stepsDetail : normalizedRunResultSteps;
  const progressSteps = copilotRunReport.hasSnapshot
    ? copilotRunReport.steps.map((step) => ({ step_no: step.stepNo, action: step.stepText }))
    : displaySteps;
  const progressTotalSteps = progressSteps.length || totalSteps;
  const progressCurrentStep = copilotRunReport.hasSnapshot
    ? copilotRunReport.activeStepNo ?? currentStep
    : currentStep;

  // Daily smart tips: fetched from backend, cached 1h, falls back to static tips on error.
  const { data: dailyTipsData } = useQuery(
    ['daily-smart-tips'],
    fetchDailyTips,
    {
      staleTime: 60 * 60 * 1000,
      retry: 1,
      cacheTime: 60 * 60 * 1000,
    }
  );

  // Pick a stable tip per tips array (index based on current second, memoized on tips change).
  const tips = dailyTipsData?.tips ?? [];
  const tipIndex = React.useMemo(() => tips.length > 0 ? Math.floor(Date.now() / 1000) % tips.length : 0, [tips]);
  const currentTip = tips[tipIndex] ?? getTipOfTheMoment();
  const tipSource = dailyTipsData?.source ?? 'static';
  const tipColor = TIP_CATEGORY_COLORS[currentTip.category] || '#999';

  // Derive the step number that the left Carousel is currently showing.
  // Step-driven design: progress block ↔ Carousel ↔ step row all stay in sync.
  // When the user clicks a step row or progress block, the Carousel jumps, and
  // this memo re-derives the selected step so the corresponding block gets a
  // blue highlight ring (visual feedback for "this is the selected step").
  const selectedStepNo = React.useMemo(() => {
    if (!stepScreenshots || stepScreenshots.length === 0) return null;
    let acc = 0;
    for (const s of stepScreenshots) {
      if (currentCarouselIndex < acc + s.urls.length) {
        return s.stepNo;
      }
      acc += s.urls.length;
    }
    return null;
  }, [stepScreenshots, currentCarouselIndex]);

  return (
    <>
      {/* Step progress bar (1,2,3,4,5 blocks). Step-driven design (spec
          step-driven-page-design): shows whenever totalSteps > 0, in both run
          and edit views. Click uses unified getStepScreenshotIndex. */}
      {progressTotalSteps > 0 && (
        <div className="step-progress-bar" style={{ padding: '8px 12px', background: '#f0f5ff', borderBottom: '1px solid #e8e8e8', marginBottom: '0' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
            <span style={{ fontSize: '13px', fontWeight: 600, color: '#333' }}>Step {aiAndUserMessage?.Finished ? progressTotalSteps : (progressCurrentStep ?? 0)}/{progressTotalSteps}</span>
            {aiAndUserMessage?.Finished && (
              <span style={{ fontSize: '12px', color: (runResultStepDetails.length > 0 && runResultStepDetails.every(s => s.IsSuccess)) ? '#52c41a' : '#f5222d' }}>
                {runResultStepDetails.filter(s => s.IsSuccess).length}/{progressTotalSteps} Passed
              </span>
            )}
          </div>
          <div style={{ display: 'flex', gap: '3px', flexWrap: 'wrap' }}>
            {progressSteps.map((step, i) => {
              const stepNum = step.step_no;
              // P-Fix-StepOffset: match StepsDetail by StepNo (not by array index).
              // Backend filters auxiliary steps from StepsDetail, so index i doesn't
              // always equal stepNum-1. When StepNo is available (backend P-Fix),
              // find the detail by step number; fall back to index for old data.
              const stepDetail = runResultStepDetails.find(s => s.StepNo === stepNum)
                ?? runResultStepDetails[i];
              const status = decodeActualResult(stepDetail?.ActualResult).status?.toLowerCase() || '';
              const isSkippedResult = ['skipped', 'blocked', 'not_attempted'].includes(status);
              const isCompleted = progressCurrentStep !== null && progressCurrentStep !== undefined && stepNum < progressCurrentStep;
              const isCurrent = progressCurrentStep !== null && progressCurrentStep !== undefined && stepNum === progressCurrentStep && !aiAndUserMessage?.Finished;
              const isFinished = aiAndUserMessage?.Finished && stepDetail;
              // Selected = the step whose screenshot is currently shown in the
              // left Carousel. Adds a blue ring so users see which step they're
              // viewing without disturbing the pass/fail/current color logic.
              const isSelected = stepNum === selectedStepNo;
              let bgColor = '#d9d9d9'; let textColor = '#999';
              if (isFinished) { bgColor = isSkippedResult ? '#d9d9d9' : stepDetail.IsSuccess ? '#52c41a' : '#f5222d'; textColor = isSkippedResult ? '#666' : '#fff'; }
              else if (isCurrent) { bgColor = '#1890ff'; textColor = '#fff'; }
              else if (isCompleted && stepDetail) { bgColor = isSkippedResult ? '#d9d9d9' : stepDetail.IsSuccess ? '#52c41a' : '#f5222d'; textColor = isSkippedResult ? '#666' : '#fff'; }
              return (
                <div key={i} id={`progress-step-${stepNum}`}
                  onClick={() => {
                    // Unified index lookup (spec step-driven-page-design):
                    // single function for both run and edit views.
                    const idx = getStepScreenshotIndex(stepScreenshots, stepNum);
                    if (idx !== null) {
                      setCurrentCarouselIndex(idx);
                      carouselRef.current?.goTo(idx);
                    }
                    const resultRow = document.getElementById(`run-result-step-${stepNum}`);
                    if (resultRow) { resultRow.scrollIntoView({ behavior: 'smooth', block: 'center' }); }
                  }}
                  style={{ width: progressTotalSteps <= 20 ? `${Math.floor((100 - (progressTotalSteps - 1) * 1) / progressTotalSteps)}%` : '24px', minWidth: '24px', height: '24px', borderRadius: '4px', background: bgColor, color: textColor, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '11px', fontWeight: 500, cursor: 'pointer', transition: 'background 0.3s, box-shadow 0.2s', position: 'relative', boxShadow: isSelected ? '0 0 0 2px #1890ff' : 'none' }}
                  title={`Step ${stepNum}${stepDetail ? `: ${stepDetail.TestSteps}` : ''}`}
                >
                  {isCurrent && !aiAndUserMessage?.Finished ? <LoadingOutlined style={{ fontSize: '12px' }} /> : stepNum}
                  {isStepLocked(stepNum) && <LockOutlined style={{ fontSize: '8px', position: 'absolute', bottom: '1px', right: '1px', color: '#faad14' }} />}
                </div>
              );
            })}
          </div>
        </div>
      )}
      {currentView === 'run' && progressTotalSteps === 0 && (
        <div className="step-progress-bar" style={{ padding: '12px 16px', background: '#f0f5ff', borderBottom: '1px solid #e8e8e8', marginBottom: '0', display: 'flex', alignItems: 'center', gap: '10px' }}>
          <LoadingOutlined style={{ fontSize: '16px', color: '#1890ff' }} />
          <span style={{ fontSize: '13px', color: '#555' }}>Preparing execution steps...</span>
        </div>
      )}
      <div className="video-result">
        <div className="header">
          <div className="video-title-group">
            <div className='video-title'>Video of the running process</div>
            {(() => {
              const screenshots = mediaSource.ScreenShortList ?? [];
              const videoUrls = (mediaSource.VideoUrl ?? '').split(',').filter(url => url.trim());
              const hasScreenshots = screenshots.length > 0;
              const hasVideos = videoUrls.length > 0;
              const displayMediaMode = mediaMode === 'screenshot' && !hasScreenshots && hasVideos ? 'video' : mediaMode === 'video' && !hasVideos && hasScreenshots ? 'screenshot' : mediaMode;
              return (
                <div className="media-toggle-buttons">
                  <button type="button" className={`media-toggle-btn ${displayMediaMode === 'screenshot' ? 'active' : ''}`} onClick={() => setMediaMode('screenshot')}>
                    {screenshots.length > 0 ? `Screenshot ${currentCarouselIndex + 1}/${screenshots.length}` : 'No Screenshots'}
                  </button>
                  <button type="button" className={`media-toggle-btn ${displayMediaMode === 'video' ? 'active' : ''}`} onClick={() => { setMediaMode('video'); if (videoUrls.length > 0) { setCurrentVideoUrl(videoUrls[0]); } }}>
                    {videoUrls.length > 0 ? `Video 1/${videoUrls.length}` : 'No Videos'}
                  </button>
                </div>
              );
            })()}
          </div>
          <div className='video-down'>Want to see running process in local？<div className="btn" onClick={downLoadScript}>Download Script</div>
            <Button type="text" size="small" icon={<FullscreenOutlined style={{ color: '#666' }} />} onClick={() => setIsMediaFullscreen(true)} style={{ marginLeft: '8px' }} />
          </div>
        </div>
        <div className='videoWrapper'>
          {(() => {
            const screenshots = mediaSource.ScreenShortList ?? [];
            const videoUrls = (mediaSource.VideoUrl ?? '').split(',').filter(url => url.trim());
            const hasScreenshots = screenshots.length > 0;
            const hasVideos = videoUrls.length > 0;
            const displayMediaMode = mediaMode === 'screenshot' && !hasScreenshots && hasVideos ? 'video' : mediaMode === 'video' && !hasVideos && hasScreenshots ? 'screenshot' : mediaMode;
            return (
              <>
                {environmentName ? (<div className="media-env-tag" title={environmentName}>{environmentName}</div>) : null}
                {displayMediaMode === 'screenshot' && hasScreenshots ? (
                  <>
                    <div className="screenshot-zoom-toolbar">
                      <Tooltip title="缩小"><Button type="text" size="small" icon={<ZoomOutOutlined style={{ color: '#fff' }} />} disabled={screenshotScale <= SCREENSHOT_ZOOM_MIN} onClick={() => setScreenshotScale((s) => Math.max(SCREENSHOT_ZOOM_MIN, s - SCREENSHOT_ZOOM_STEP))} /></Tooltip>
                      <Tooltip title="放大"><Button type="text" size="small" icon={<ZoomInOutlined style={{ color: '#fff' }} />} disabled={screenshotScale >= SCREENSHOT_ZOOM_MAX} onClick={() => setScreenshotScale((s) => Math.min(SCREENSHOT_ZOOM_MAX, s + SCREENSHOT_ZOOM_STEP))} /></Tooltip>
                    </div>
                    <Carousel ref={carouselRef} arrows afterChange={(current) => setCurrentCarouselIndex(current)}>
                      {screenshots.map((url, index) => {
                        const stepsDetail = aiAndUserMessage?.StepsDetail ?? [];
                        let stepLabel = `Step ${index + 1}`;
                        let accumulated = 0;
                        for (const step of stepsDetail) {
                          const stepShotCount = getStepScreenShortUrls(step).length;
                          if (accumulated + stepShotCount > index) { stepLabel = step.TestSteps || `Step ${index + 1}`; break; }
                          accumulated += stepShotCount;
                        }
                        return (
                          <div key={index} style={{ position: 'relative' }}>
                            <div className="screenshot-step-label" style={{ position: 'absolute', top: '8px', left: '8px', background: 'rgba(0,0,0,0.6)', color: '#fff', padding: '2px 8px', borderRadius: '4px', fontSize: '12px', zIndex: 10, maxWidth: '80%', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{stepLabel}</div>
                            <div className="screenshot-zoom-viewport">
                              <img src={`${import.meta.env.VITE_API_BASE_URL}${url}`} style={{ transform: `scale(${screenshotScale})`, transformOrigin: 'center center', cursor: 'pointer' }} alt={`screenshot-${index + 1}`} onClick={() => setPreviewImageUrl(`${import.meta.env.VITE_API_BASE_URL}${url}`)} />
                            </div>
                          </div>
                        );
                      })}
                    </Carousel>
                  </>
                ) : displayMediaMode === 'video' && hasVideos ? (
                  <>
                    {videoLoading ? (<div className="video-loading-mask">视频加载中，请稍候…</div>) : null}
                    <video controls preload="auto" playsInline src={`${import.meta.env.VITE_API_BASE_URL}${currentVideoUrl}`} ref={videoRef} style={{ width: '100%', height: '100%' }}
                      onLoadStart={() => setVideoLoading(true)} onCanPlay={() => setVideoLoading(false)} onWaiting={() => setVideoLoading(true)} onPlaying={() => setVideoLoading(false)} onError={() => setVideoLoading(false)} />
                  </>
                ) : (
                  <div style={{
                    display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
                    height: '100%', padding: '24px 28px', background: '#fafafa', color: '#666',
                    position: 'relative',
                  }}>
                    <BulbOutlined style={{ fontSize: '26px', color: '#faad14', marginBottom: '12px' }} />
                    <div style={{ fontSize: '13px', fontWeight: 600, color: '#333', marginBottom: '8px', textAlign: 'center' }}>
                      {currentTip.title}
                    </div>
                    <div style={{ fontSize: '12px', color: '#666', lineHeight: 1.6, textAlign: 'center', maxWidth: '90%' }}>
                      {currentTip.content}
                    </div>
                    <div style={{
                      marginTop: '12px', padding: '2px 10px', borderRadius: '10px',
                      background: tipColor + '15', color: tipColor, fontSize: '11px', fontWeight: 500,
                    }}>
                      {currentTip.category}
                    </div>
                    <div style={{
                      position: 'absolute', right: '10px', bottom: '8px',
                      fontSize: '10px', color: '#bfbfbf',
                    }}>
                      {tipSource === 'cache' ? 'From daily insight' : 'From static tips'}
                    </div>
                  </div>
                )}
              </>
            );
          })()}
          {/* Launching overlay — appears the instant a Run button is clicked
              (isRunLaunching) and stays while runPhase transitions through the
              save/preprocess/submit/wait stages. Full-coverage mask hides the
              previous run's screenshots; a left-to-right progress bar at the
              top reflects the current phase. */}
          {(isRunLaunching || runPhase !== 'idle') && (
            (() => {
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
              const currentIdx = runPhase ? phaseOrder.indexOf(runPhase as any) : -1;
              const totalPhases = phases.length;
              // Progress fills left-to-right based on the current phase.
              // (currentIdx+1)/total gives "completed + current" proportion.
              const progressPct = totalPhases > 0
                ? Math.round(((currentIdx + 1) / totalPhases) * 100)
                : 0;
              const currentLabel = phases.find(p => p.key === runPhase)?.label || 'Starting...';
              return (
                <div style={{
                  position: 'absolute', inset: 0, zIndex: 20,
                  display: 'flex', flexDirection: 'column',
                  background: 'rgba(255,255,255,0.96)',
                }}>
                  {/* Top progress bar — fills left-to-right as phases advance */}
                  <div style={{
                    position: 'relative', width: '100%', height: 4,
                    background: '#f0f0f0', overflow: 'hidden',
                  }}>
                    <div style={{
                      width: `${progressPct}%`, height: '100%',
                      background: 'linear-gradient(90deg, #2d5fc4, #52c41a)',
                      transition: 'width 0.5s ease',
                      boxShadow: '0 0 8px rgba(45,95,196,0.4)',
                    }} />
                  </div>
                  {/* Center content */}
                  <div style={{
                    flex: 1, display: 'flex', flexDirection: 'column',
                    alignItems: 'center', justifyContent: 'center', gap: 14,
                    padding: 24,
                  }}>
                    <div style={{
                      width: 40, height: 40, borderRadius: '50%',
                      border: '3px solid #e8e8e8', borderTopColor: '#2d5fc4',
                      animation: 'launchSpin 0.9s linear infinite',
                    }} />
                    <div style={{ fontSize: 15, fontWeight: 600, color: '#2d5fc4' }}>
                      Launching run...
                    </div>
                    <div style={{ fontSize: 12, color: '#8c8c8c', fontWeight: 500 }}>
                      {currentLabel}
                    </div>
                    {/* Phase pills — mirrors the right-panel stepper for consistency */}
                    <div style={{ display: 'flex', gap: 6, marginTop: 6, flexWrap: 'wrap', justifyContent: 'center' }}>
                      {phases.map((p, i) => {
                        const status: 'done' | 'current' | 'future' = i < currentIdx ? 'done' : i === currentIdx ? 'current' : 'future';
                        const bg = status === 'done' ? '#52c41a' : status === 'current' ? '#2d5fc4' : '#f0f0f0';
                        const fg = status === 'future' ? '#bfbfbf' : '#fff';
                        return (
                          <div key={p.key} style={{
                            padding: '2px 8px', borderRadius: 10,
                            background: bg, color: fg, fontSize: 10, fontWeight: 600,
                            animation: status === 'current' ? 'phasePulse 1.2s ease-in-out infinite' : 'none',
                          }}>
                            {p.label}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                  <style>{`
                    @keyframes launchSpin {
                      to { transform: rotate(360deg); }
                    }
                    @keyframes phasePulse {
                      0%, 100% { opacity: 1; transform: scale(1); }
                      50% { opacity: 0.7; transform: scale(1.06); }
                    }
                  `}</style>
                </div>
              );
            })()
          )}
          {isRunActionLocked && runPhase === 'idle' && (!mediaSource?.ScreenShortList || mediaSource.ScreenShortList.length === 0) && !mediaSource?.VideoUrl && (
            <div style={{
              position: 'absolute', inset: 0, zIndex: 10,
              display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
              background: 'rgba(255,255,255,0.85)', gap: 12
            }}>
              <div style={{
                width: 36, height: 36, borderRadius: '50%',
                border: '3px solid #e8e8e8', borderTopColor: '#2d5fc4',
                animation: 'spin 1s linear infinite'
              }} />
              <div style={{ fontSize: 14, fontWeight: 600, color: '#2d5fc4' }}>Connecting to agent...</div>
              <div style={{ fontSize: 12, color: '#8c8c8c' }}>Waiting for first screenshot</div>
              <style>{`
                @keyframes spin {
                  to { transform: rotate(360deg); }
                }
              `}</style>
            </div>
          )}
        </div>
      </div>

      <Modal open={previewImageUrl !== null} onCancel={() => setPreviewImageUrl(null)} footer={null} width="90vw" style={{ top: 20 }}
        styles={{ body: {  padding: 0, display: 'flex', justifyContent: 'center', alignItems: 'center', background: '#000', maxHeight: '90vh' } }}>
        {previewImageUrl && (<img src={previewImageUrl} style={{ maxWidth: '100%', maxHeight: '85vh', objectFit: 'contain' }} alt="Preview" />)}
      </Modal>
      <Modal open={isMediaFullscreen} onCancel={() => setIsMediaFullscreen(false)} footer={null} width="100vw"
        style={{ top: 0, maxWidth: '100vw', paddingBottom: 0 }}
        styles={{ body: {  padding: 0, height: '100vh', background: '#000' } }} destroyOnHidden>
        {isMediaFullscreen && (() => {
          const screenshots = mediaSource.ScreenShortList ?? [];
          const videoUrls = (mediaSource.VideoUrl ?? '').split(',').filter(url => url.trim());
          if (mediaMode === 'screenshot' && screenshots.length > 0) {
            return (<Carousel arrows style={{ width: '100%' }}>{screenshots.map((url, index) => (<div key={index}><img src={`${import.meta.env.VITE_API_BASE_URL}${url}`} style={{ maxWidth: '100vw', maxHeight: '95vh', objectFit: 'contain' }} alt={`screenshot-${index + 1}`} /></div>))}</Carousel>);
          }
          if (mediaMode === 'video' && videoUrls.length > 0) {
            return (<video controls autoPlay src={`${import.meta.env.VITE_API_BASE_URL}${currentVideoUrl || videoUrls[0]}`} style={{ width: '100%', maxHeight: '95vh' }} />);
          }
          return <div style={{ color: '#fff' }}>No media available</div>;
        })()}
      </Modal>
    </>
  );
};

export default RunMonitor;
