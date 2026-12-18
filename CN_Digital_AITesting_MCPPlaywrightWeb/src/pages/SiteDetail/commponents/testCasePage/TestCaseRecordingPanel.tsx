import React from 'react';
import { Button } from 'antd';
import { PauseCircleOutlined, VideoCameraOutlined } from '@ant-design/icons';

/**
 * Wave 4 Task 14: Extracted from testCasePage.tsx (lines 1324-1470).
 *
 * Fixed-position recording control panel. Shown when recording mode is
 * enabled OR the recording poller detects an active recording / failure /
 * pause trigger. Renders two button groups:
 *   - FOR CASE:    Pause / Stop / Skip & Continue (case-level control)
 *   - FOR RECORDING: Start Recording / Complete / Cancel (recording-level control)
 *
 * Purely presentational — all state and handlers come from the
 * `useRecordingPoller` hook via props. No internal state.
 */

/** Subset of useRecordingPoller return values needed by this panel. */
export interface RecordingPanelProps {
  /** True when the user clicked "Run with Recording" (recording mode armed). */
  recordingEnabled: boolean;
  /** Whether the recording modal is showing (failure/pause trigger). */
  showModal: boolean;
  /** True while the backend is actively recording browser actions. */
  isRecordingInProgress: boolean;
  /** Trigger type from the backend: 'Failure' | 'Pause' | ''. */
  triggerType: string;
  /** Step number that triggered the recording (for the title). */
  triggerStepNo: number;
  /** Human-readable modal content from the backend. */
  modalContent: string;
  /** Loading flags for the six action buttons. */
  isPausing: boolean;
  isAborting: boolean;
  isStartingRecording: boolean;
  isStoppingRecording: boolean;
  /** True after the user clicks Pause (waiting for backend to enter Recording). */
  pauseRequested: boolean;
  /** Other cases currently waiting for recording (concurrent recording info). */
  otherActiveRecordings: Array<{ runGuid: string }>;
  /** Action handlers. */
  handlePause: () => void;
  handleAbortCase: () => void;
  handleSkip: () => void;
  handleStartRecording: () => void;
  handleStopRecording: () => void;
  handleCancelRecording: () => void;
}

/**
 * Fixed-position recording control panel.
 * Rendered as a floating card at bottom-right of the viewport.
 */
export const TestCaseRecordingPanel: React.FC<RecordingPanelProps> = (props) => {
  const {
    recordingEnabled,
    showModal,
    isRecordingInProgress,
    triggerType,
    triggerStepNo,
    modalContent,
    isPausing,
    isAborting,
    isStartingRecording,
    isStoppingRecording,
    pauseRequested,
    otherActiveRecordings,
    handlePause,
    handleAbortCase,
    handleSkip,
    handleStartRecording,
    handleStopRecording,
    handleCancelRecording,
  } = props;

  const isRecording = isRecordingInProgress;
  const isFailed = showModal && triggerType !== 'Pause';
  const isPaused = showModal && triggerType === 'Pause';

  // Color scheme: running=blue / paused=purple / failed=orange / recording=blue
  const accentColor = isRecording ? '#1890ff'
    : isFailed ? '#fa541c'
    : isPaused ? '#722ed1'
    : '#1890ff';
  const statusDot = isRecording ? '#52c41a'  // recording=green pulse
    : isFailed ? '#fa541c'
    : isPaused ? '#722ed1'
    : '#1890ff';

  const title = isRecording ? 'Recording in Progress'
    : isFailed ? `Step ${triggerStepNo} Failed`
    : isPaused ? 'Case Paused'
    : 'Case Running';

  const desc = showModal ? modalContent
    : isRecording ? 'Perform actions in the browser, then click "Complete".'
    : recordingEnabled
      ? 'Case is running. Click "Pause" to enter recording at the next step.'
      : 'Case is running (normal mode). Use "Run with Recording" to enable pause & patch.';

  return (
    <div style={{
      position: 'fixed', bottom: 16, right: 16, width: 360,
      background: '#fff', borderRadius: 10, padding: 0,
      boxShadow: '0 6px 20px rgba(0,0,0,0.12), 0 2px 8px rgba(0,0,0,0.08)',
      zIndex: 9999, overflow: 'hidden',
      border: `1px solid ${accentColor}33`,
    }}>
      {/* Top color bar */}
      <div style={{ height: 3, background: accentColor }} />
      {/* Title area */}
      <div style={{ padding: '12px 14px 8px', display: 'flex', alignItems: 'center', gap: 8 }}>
        <VideoCameraOutlined style={{ color: accentColor, fontSize: 18 }} />
        <span style={{ fontWeight: 600, fontSize: 14, color: '#1a1a1a', flex: 1 }}>{title}</span>
        {/* Recording mode badge */}
        {!recordingEnabled && !isRecording && !showModal && (
          <span style={{ fontSize: 10, color: '#999', background: '#f5f5f5', padding: '1px 6px', borderRadius: 8, border: '1px solid #e8e8e8' }}>Normal</span>
        )}
        {recordingEnabled && !isRecording && !showModal && (
          <span style={{ fontSize: 10, color: '#fff', background: '#1890ff', padding: '1px 6px', borderRadius: 8 }}>REC</span>
        )}
        {/* Status dot (recording = pulse animation) */}
        <span style={{
          width: 8, height: 8, borderRadius: '50%', background: statusDot,
          boxShadow: isRecording ? `0 0 0 0 ${statusDot}80` : 'none',
          animation: isRecording ? 'recPulse 1.4s infinite' : 'none',
        }} />
      </div>
      {/* Description area */}
      <div style={{ padding: '0 14px 10px', fontSize: 12.5, color: '#666', lineHeight: 1.5 }}>{desc}</div>
      {/* Button area — two groups: For Case + For Recording */}
      <div style={{ padding: '0 14px 12px' }}>
        {/* ── For Case (case-level control) ── */}
        <div style={{ fontSize: 10.5, color: '#999', fontWeight: 600, marginBottom: 4, letterSpacing: 0.3 }}>FOR CASE</div>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 10 }}>
          {/* Pause: available when Case Running */}
          <Button
            size="small"
            icon={<PauseCircleOutlined />}
            loading={isPausing}
            disabled={showModal || isRecording || pauseRequested || !recordingEnabled}
            onClick={handlePause}
            title={!recordingEnabled ? 'Click "Run with Recording" to enable pause'
              : (showModal || isRecording) ? 'Cannot pause in current state' : 'Pause case execution, enter recording-ready state'}
          >
            {pauseRequested ? 'Pause Requested' : 'Pause'}
          </Button>
          {/* Stop: available in any state (terminate case) */}
          <Button
            size="small"
            danger
            loading={isAborting}
            onClick={handleAbortCase}
            title="Terminate the entire case (irreversible)"
          >
            Stop
          </Button>
          {/* Skip & Continue: available when Paused/Failed/PauseRequested — skip current step, case continues (no patch recording) */}
          <Button
            size="small"
            disabled={!showModal && !pauseRequested || isRecording}
            onClick={handleSkip}
            title={(!showModal && !pauseRequested) ? 'Must pause or step-fail first to skip' : 'Skip current failed/paused step, case continues (no patch recording)'}
          >
            Skip & Continue
          </Button>
        </div>
        {/* ── For Recording (recording-level control) ── */}
        <div style={{ fontSize: 10.5, color: '#999', fontWeight: 600, marginBottom: 4, letterSpacing: 0.3 }}>FOR RECORDING</div>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {/* Start Recording: clickable after Pause (handleStartRecording internally waits for backend Recording state) */}
          <Button
            size="small"
            type={isRecording ? 'primary' : 'default'}
            danger={isRecording}
            loading={isStartingRecording}
            disabled={(!showModal && !pauseRequested) || isRecording}
            onClick={handleStartRecording}
            title={isRecording ? 'Recording is in progress — click Complete to finish' : (!showModal && !pauseRequested) ? 'Must pause or step-fail first to start recording' : 'Start recording — browser actions will be captured'}
            style={isRecording
              ? { fontWeight: 700, borderWidth: 1.5, animation: 'recBtnPulse 1.4s ease-in-out infinite' }
              : { color: '#389e0d', borderColor: '#389e0d', fontWeight: 600, borderWidth: 1.5 }}
          >
            {isRecording ? 'Recording in Process' : 'Start Recording'}
          </Button>
          {/* Complete: available when Recording in Progress */}
          <Button
            size="small"
            loading={isStoppingRecording}
            disabled={!isRecording}
            onClick={handleStopRecording}
            title={!isRecording ? 'Must start recording first to complete' : 'Finish recording — recorded steps will be inserted into the case'}
            style={{ color: '#08979c', borderColor: '#08979c', fontWeight: 600, borderWidth: 1.5 }}
          >
            Complete
          </Button>
          {/* Cancel: available when Recording in Progress — exit recording, case continues (no steps inserted) */}
          <Button
            size="small"
            disabled={!isRecording}
            onClick={handleCancelRecording}
            title={!isRecording ? 'No recording in progress' : 'Exit recording, case continues (no steps inserted)'}
          >
            Cancel
          </Button>
        </div>
      </div>
      {/* Concurrent recording info */}
      {otherActiveRecordings.length > 0 && (
        <div style={{ padding: '6px 14px', borderTop: '1px solid #f0f0f0', fontSize: 11.5, color: '#999', background: '#fafafa' }}>
          +{otherActiveRecordings.length} other case(s) waiting for recording
        </div>
      )}
      {/* Pulse animation keyframes (injected once globally) */}
      <style>{`@keyframes recPulse{0%{box-shadow:0 0 0 0 #52c41a80}70%{box-shadow:0 0 0 8px #52c41a00}100%{box-shadow:0 0 0 0 #52c41a00}}@keyframes recBtnPulse{0%,100%{box-shadow:0 0 0 0 #cf132280}50%{box-shadow:0 0 0 6px #cf132200}}`}</style>
    </div>
  );
};

export default TestCaseRecordingPanel;
