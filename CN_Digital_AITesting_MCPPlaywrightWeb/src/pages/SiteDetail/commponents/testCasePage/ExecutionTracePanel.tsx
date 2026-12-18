import React, { useState, useEffect, useCallback } from 'react';
import { Drawer, Collapse, Tag, Spin, Empty, Descriptions, Switch, Tooltip, Space } from 'antd';
import { ToolOutlined } from '@ant-design/icons';
import { getExecutionTraceByRunGuid, getExecutionTraceByRunBatchGuid } from '@/api/projectApi';

interface ExecutionTraceItem {
  Id: number | string;
  RunGuid: string;
  SuiteId: number | string;
  TestCaseId: number | string;
  Phase: string;
  Status: string;
  StartTime: string | null;
  EndTime: string | null;
  DurationMs: number | null;
  InputSnapshot: string | null;
  OutputSnapshot: string | null;
  ErrorMessage: string | null;
  Suggestion: string | null;
  ParentTraceId: number | string | null;
}

interface ExecutionTracePanelProps {
  runGuid?: string | null;
  runBatchGuid?: string | null;
  visible: boolean;
  onClose: () => void;
  /** P-Fix-StepConsistency: TestStepComplete steps (same source as edit view).
   * Used to display the edit-view action alongside trace snapshot for visual
   * consistency verification. Passed from testCasePage via displaySteps.
   * intent_hint (when present, generated cases) enables intent-aware compare. */
  testStepComplete?: {
    step_no: number;
    action: string;
    expectation?: string;
    intent_hint?: { action?: string; target?: { type?: string; label?: string } };
  }[] | null;
}

const PHASE_NAMES: Record<string, string> = {
  PreExec_ResolveRoute: 'Route Resolution',
  PreExec_Standardize: 'Step Standardization',
  PreExec_StandardizeSteps: 'Step Standardization',
  PreExec_ReplaceVars: 'Variable Replacement',
  PreExec_ReplaceVariables: 'Variable Replacement (TwoPhase)',
  PreExec_ReplaceVariables_LockTwoPhase: 'Lock Variable Replacement (TwoPhase)',
  PreExec_ReplaceVariables_LockOriginal: 'Lock Variable Replacement (Original)',
  PreExec_ReplaceVariables_LockValidationFailed: 'Lock Validation Failed',
  PreExec_UnifiedReplaceVariables: 'Variable Replacement',
  PreExec_Submit: 'Workflow Submission',
  PreExec_SubmitWorkflow: 'Workflow Submission',
  PreExec_BuildPayload: 'Build Dify Payload',
  PreExec_LockDecision: 'Lock Pathway Decision',
  PostExec_GenPhase: 'Generate Test Script',
  PostExec_GenPhaseTestScript: 'Generate Test Script',
  PostExec_SyncVars: 'Sync Variable Contracts',
  PostExec_SyncVariableContracts: 'Sync Variable Contracts',
  PostExec_AutoLock: 'Auto Lock Steps',
  PostExec_AutoLockSteps: 'Auto Lock Steps',
  PostExec_UpgradeLock: 'Upgrade Lock Status',
  PostExec_ZombieDetection: 'Zombie Detection',
  PostExec_NoStartTimeout: 'NoStart Timeout',
  PostExec_StuckRunning: 'Stuck Running Detection',
  PostExec_GenerateLockedStepResults: 'Generate Locked Step Results',
  PostExec_RestoreMCPInfoFromLock: 'Restore MCP Info',
  PostExec_DetectFailurePattern: 'Failure Pattern Detection',
  Preprocess_ResolveDependencies: 'Preprocess: Resolve Dependencies',
  Preprocess_BuildResolvedValueMap: 'Preprocess: Build Resolved Values',
  Preprocess_CascadeCase: 'Preprocess: Cascade Case',
  Preprocess_BatchStart: 'Preprocess: Batch Start',
  Preprocess_BatchComplete: 'Preprocess: Batch Complete',
  preprocess_start: 'Preprocess Start',
  preprocess_out_resolve: 'Out Variable Resolution',
  preprocess_in_resolve: 'In Variable Resolution',
  preprocess_cascade_complete: 'Cascade Complete',
  preprocess_complete: 'Preprocess Complete',
  Phase1_Standardize: 'Step Standardization',
  Phase2_Login: 'MCP Login',
  Phase3_AllSteps: 'All Steps Execution',
  ClosedLoop_Finalize: 'Finalize Result',
  CaseExecutionOrchestrator: 'Execution Orchestrator',
  OrchestratorEngine: 'Engine Dispatch',
};

function getPhaseDisplayName(phaseName: string): string {
  const known = PHASE_NAMES[phaseName];
  if (known) return known;
  if (phaseName.startsWith('Phase3_Step')) {
    const stepNo = phaseName.replace('Phase3_Step', '');
    return `Step ${stepNo} Execution`;
  }
  return phaseName;
}

const PHASE_MODULE_MAP: Record<string, string> = {
  PreExec_ResolveRoute: 'Route Resolution Module',
  PreExec_Standardize: 'Step Standardization Module',
  PreExec_StandardizeSteps: 'Step Standardization Module',
  PreExec_ReplaceVars: 'Variable Replacement Module',
  PreExec_ReplaceVariables: 'TwoPhase Variable Replacement Module',
  PreExec_ReplaceVariables_LockTwoPhase: 'TwoPhase Lock Variable Replacement Module',
  PreExec_ReplaceVariables_LockOriginal: 'Original Lock Variable Replacement Module',
  PreExec_ReplaceVariables_LockValidationFailed: 'Lock Validation Module',
  PreExec_UnifiedReplaceVariables: 'Variable Replacement Module',
  PreExec_Submit: 'Workflow Submission Module',
  PreExec_SubmitWorkflow: 'Workflow Submission Module',
  PreExec_BuildPayload: 'Dify Payload Module',
  PostExec_GenPhase: 'Script Generation Module',
  PostExec_GenPhaseTestScript: 'Script Generation Module',
  PostExec_SyncVars: 'Variable Contract Sync Module',
  PostExec_SyncVariableContracts: 'Variable Contract Sync Module',
  PostExec_AutoLock: 'Step Lock Module',
  PostExec_AutoLockSteps: 'Step Lock Module',
  PostExec_UpgradeLock: 'Lock Upgrade Module',
  PostExec_ZombieDetection: 'Zombie Detection Module',
  PostExec_NoStartTimeout: 'Timeout Detection Module',
  PostExec_StuckRunning: 'Stuck Detection Module',
  PostExec_GenerateLockedStepResults: 'Locked Step Results Module',
  PostExec_RestoreMCPInfoFromLock: 'MCP Info Restore Module',
  PostExec_DetectFailurePattern: 'Failure Pattern Module',
  Preprocess_ResolveDependencies: 'Preprocess Dependency Resolution Module',
  Preprocess_BuildResolvedValueMap: 'Preprocess Value Resolution Module',
  Preprocess_CascadeCase: 'Preprocess Cascade Module',
  Preprocess_BatchStart: 'Preprocess Batch Module',
  Preprocess_BatchComplete: 'Preprocess Batch Module',
  preprocess_start: 'Preprocess Module',
  preprocess_out_resolve: 'Preprocess Out Variable Module',
  preprocess_in_resolve: 'Preprocess In Variable Module',
  preprocess_cascade_complete: 'Preprocess Cascade Module',
  preprocess_complete: 'Preprocess Module',
  Phase1_Standardize: 'Step Standardization Module',
  Phase2_Login: 'MCP Login Module',
  Phase3_AllSteps: 'Step Execution Module',
  ClosedLoop_Finalize: 'Result Finalization Module',
  CaseExecutionOrchestrator: 'Orchestration Module',
  OrchestratorEngine: 'Engine Dispatch Module',
};

function getPhaseModuleName(phaseName: string): string {
  const known = PHASE_MODULE_MAP[phaseName];
  if (known) return known;
  if (phaseName.startsWith('Phase3_Step')) {
    return 'Step Execution Module';
  }
  return phaseName;
}

const STATUS_CONFIG: Record<string, { icon: string; borderColor: string; tagColor: string; label: string }> = {
  Success: { icon: '✅', borderColor: '#52c41a', tagColor: 'success', label: 'Success' },
  Failed: { icon: '❌', borderColor: '#ff4d4f', tagColor: 'error', label: 'Failed' },
  Skipped: { icon: '⏭️', borderColor: '#d9d9d9', tagColor: 'default', label: 'Skipped' },
  Running: { icon: '⏳', borderColor: '#1890ff', tagColor: 'processing', label: 'Running' },
};

function getPhaseGroup(phase: string): { label: string; color: string } {
  const lower = phase.toLowerCase();
  if (lower.startsWith('preprocess_') || lower.startsWith('preprocess')) return { label: 'PRE', color: '#722ed1' };
  if (phase.startsWith('PreExec_')) return { label: 'PREX', color: '#1890ff' };
  if (phase.startsWith('PostExec_')) return { label: 'POST', color: '#fa8c14' };
  if (phase.startsWith('Phase1_') || phase.startsWith('Phase2_') || phase.startsWith('Phase3_')) return { label: 'EXEC', color: '#13c2c2' };
  if (phase.startsWith('ClosedLoop_') || phase === 'CaseExecutionOrchestrator' || phase === 'OrchestratorEngine') return { label: 'SYS', color: '#eb2f96' };
  return { label: '??', color: '#8c8c8c' };
}

function getStatusConfig(status: string) {
  return STATUS_CONFIG[status] || { icon: '❓', borderColor: '#d9d9d9', tagColor: 'default', label: status || 'Unknown' };
}

function tryParseJson(value: string | null): any {
  if (!value) return null;
  try {
    return JSON.parse(value);
  } catch {
    return value;
  }
}

/**
 * P-Fix-IntentAwareCompare: the executor standardizes natural-language actions
 * into canonical executor text (e.g. "Click header menu 'New Deal'" becomes
 * "navigate 'header menu' menu_item"), so trace OutputSnapshot.action is NOT
 * the edit-view text and a literal comparison false-positives on every
 * generated case. Compare intent instead: verb class + target label from the
 * edit-side intent_hint vs the trace-side mcpToolArgs. Only a genuine intent
 * conflict (different verb class, or a different target) flags a MISMATCH.
 */
const ACTION_VERB_CLASSES: Record<string, string> = {
  click: 'nav', navigate: 'nav', press: 'nav', open: 'nav', toggle: 'nav',
  fill: 'fill', input: 'fill', type: 'fill', select: 'fill', upload: 'fill', clear: 'fill',
  verify: 'verify', assert: 'verify', check: 'verify', wait: 'verify',
  submit: 'workflow', workflow: 'workflow', login: 'workflow', start: 'workflow', end: 'workflow',
};

function verbClass(action: unknown): string | null {
  if (typeof action !== 'string' || !action.trim()) return null;
  return ACTION_VERB_CLASSES[action.trim().toLowerCase()] ?? null;
}

/** Conflict only when the edit label matches NO trace label (equal or containment). */
function labelsConflict(editLabel: unknown, traceLabels: unknown[]): boolean {
  if (typeof editLabel !== 'string' || !editLabel.trim()) return false;
  const e = editLabel.trim().toLowerCase();
  const present = traceLabels
    .filter((t): t is string => typeof t === 'string' && t.trim().length > 0)
    .map(t => t.trim().toLowerCase());
  if (present.length === 0) return false;
  return !present.some(t => t === e || t.includes(e) || e.includes(t));
}

function formatDuration(ms: number | null): string {
  if (ms == null) return '—';
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(2)}s`;
}

function formatTime(time: string | null): string {
  if (!time) return '—';
  try {
    const d = new Date(time);
    if (isNaN(d.getTime())) return '—';
    return d.toLocaleString();
  } catch {
    return '—';
  }
}

const ExecutionTracePanel: React.FC<ExecutionTracePanelProps> = ({ runGuid, runBatchGuid, visible, onClose, testStepComplete }) => {
  const [traces, setTraces] = useState<ExecutionTraceItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [viewMode, setViewMode] = useState<'overview' | 'debug'>('overview');

  const fetchTraces = useCallback(async () => {
    if (!visible) return;
    if (!runGuid && !runBatchGuid) return;
    setTraces([]);
    setLoading(true);
    try {
      const allTraces: ExecutionTraceItem[] = [];

      if (runGuid) {
        const res = await getExecutionTraceByRunGuid(runGuid);
        const data = res.data?.Data;
        if (Array.isArray(data)) {
          allTraces.push(...data);
        }
      }

      if (runBatchGuid) {
        const res = await getExecutionTraceByRunBatchGuid(runBatchGuid);
        const data = res.data?.Data;
        if (Array.isArray(data)) {
          allTraces.push(...data);
        }
      }

      allTraces.sort((a, b) => {
        const ta = a.StartTime ? new Date(a.StartTime).getTime() : 0;
        const tb = b.StartTime ? new Date(b.StartTime).getTime() : 0;
        return ta - tb;
      });
      // P-Fix-TraceDedup: runGuid and runBatchGuid queries can overlap (a trace
      // matching both) — dedupe by Id so the panel never renders one trace twice.
      const seen = new Set<string>();
      const deduped = allTraces.filter(t => {
        const key = String(t.Id);
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
      });
      setTraces(deduped);
    } catch {
      setTraces([]);
    } finally {
      setLoading(false);
    }
  }, [runGuid, runBatchGuid, visible]);

  useEffect(() => {
    fetchTraces();
  }, [fetchTraces]);

  useEffect(() => {
    if (!visible) {
      setTraces([]);
    }
  }, [visible]);

  useEffect(() => {
    setTraces([]);
  }, [runGuid]);

  const collapseItems = traces.map((trace, idx) => {
    const cfg = getStatusConfig(trace.Status);
    const moduleName = getPhaseModuleName(trace.Phase);
    const group = getPhaseGroup(trace.Phase);

    // P-Fix-StepConsistency: for Phase3_Step{N}, look up the edit-view action
    // from TestStepComplete by step_no. This guarantees trace and edit view
    // share the same data source — if they disagree, the discrepancy is
    // visible immediately (red mismatch text) instead of silently wrong.
    //
    // P-Fix-IntentAwareCompare: the executor standardizes the natural-language
    // action before execution (see ACTION_VERB_CLASSES note above), so a literal
    // text comparison false-positives on every generated case. When both sides
    // carry intent data, compare intent (verb class + target label) instead and
    // only flag a real conflict. When intent data is unavailable on either side,
    // stay neutral (green ✓) — no evidence, no mismatch.
    let editViewAction: string | null = null;
    let traceExecutorAction: string | null = null;
    let editViewMismatch = false;
    if (trace.Phase.startsWith('Phase3_Step') && testStepComplete) {
      const stepNoStr = trace.Phase.replace('Phase3_Step', '');
      const stepNo = parseInt(stepNoStr, 10);
      if (!isNaN(stepNo)) {
        const tscStep = testStepComplete.find(s => s.step_no === stepNo);
        if (tscStep) {
          editViewAction = tscStep.action || '';
          const outSnap = tryParseJson(trace.OutputSnapshot);
          if (typeof outSnap === 'object' && outSnap?.action) {
            traceExecutorAction = outSnap.action;
          }
          // Parse the routed MCP tool args (JSON string) for trace-side intent.
          let args: any = null;
          const rawArgs = outSnap?.mcpToolArgs;
          if (typeof rawArgs === 'string' && rawArgs.trim().startsWith('{')) {
            args = tryParseJson(rawArgs);
          } else if (rawArgs && typeof rawArgs === 'object') {
            args = rawArgs;
          }
          if (args && typeof args === 'object') {
            const editHint = tscStep.intent_hint;
            const eCls = verbClass(editHint?.action);
            const tCls = verbClass(args.action);
            const clsConflict = eCls !== null && tCls !== null && eCls !== tCls;
            // navigate stores the destination in value; verify tools may carry the
            // target in target.label / semantic_locator.label / expectation.
            const labelConflict = labelsConflict(editHint?.target?.label, [
              args.label,
              args.value,
              args.target?.label,
              args.target?.semantic_locator?.label,
              args.expectation,
            ]);
            editViewMismatch = clsConflict || labelConflict;
          }
        }
      }
    }

    const label = (
      <div style={{
        display: 'flex',
        alignItems: 'center',
        gap: 8,
        borderLeft: `3px solid ${cfg.borderColor}`,
        paddingLeft: 10,
        borderRadius: 2,
      }}>
        <Tag style={{ fontSize: 10, lineHeight: '16px', padding: '0 4px', background: group.color, color: '#fff', border: 'none', borderRadius: 2 }}>{group.label}</Tag>
        <span>{cfg.icon}</span>
        <span style={{ fontWeight: 500 }}>{getPhaseDisplayName(trace.Phase)}</span>
        <Tag color={cfg.tagColor} style={{ marginLeft: 4 }}>{cfg.label}</Tag>
        {trace.DurationMs != null && (
          <Tag color="default" style={{ marginLeft: 4 }}>{formatDuration(trace.DurationMs)}</Tag>
        )}
        {moduleName && (
          <Tooltip title={moduleName}>
            <ToolOutlined style={{ color: '#999', fontSize: 12, cursor: 'pointer' }} />
          </Tooltip>
        )}
        {trace.Status === 'Failed' && trace.ErrorMessage && viewMode === 'overview' && (
          <span style={{ color: '#ff4d4f', fontSize: 12, marginLeft: 8, maxWidth: 300, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {trace.ErrorMessage}
          </span>
        )}
        {editViewAction !== null && (
          <span style={{
            fontSize: 12,
            marginLeft: 8,
            maxWidth: 400,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
            color: editViewMismatch ? '#ff4d4f' : '#52c41a',
            fontWeight: editViewMismatch ? 600 : 400,
          }} title={traceExecutorAction
            ? `${editViewAction}\n(executed as: ${traceExecutorAction})`
            : editViewAction}>
            {editViewMismatch ? '⚠ MISMATCH: ' : '✓ '}{editViewAction}
          </span>
        )}
      </div>
    );

    const children = viewMode === 'overview' ? (
      <div style={{ padding: '8px 0', fontSize: 12, color: '#666' }}>
        {trace.ErrorMessage && <div style={{ color: '#ff4d4f', marginBottom: 4 }}>Error: {trace.ErrorMessage}</div>}
        {trace.Suggestion && <div style={{ color: '#faad14' }}>Suggestion: {trace.Suggestion}</div>}
        {!trace.ErrorMessage && !trace.Suggestion && <div>No additional details in Overview mode. Switch to Debug mode for full details.</div>}
      </div>
    ) : (
      <div style={{ padding: '8px 0' }}>
        <Descriptions size="small" column={1} bordered>
          <Descriptions.Item label="Phase">{trace.Phase}</Descriptions.Item>
          <Descriptions.Item label="Status">
            <Tag color={cfg.tagColor}>{cfg.label}</Tag>
          </Descriptions.Item>
          <Descriptions.Item label="Start Time">{formatTime(trace.StartTime)}</Descriptions.Item>
          <Descriptions.Item label="End Time">{formatTime(trace.EndTime)}</Descriptions.Item>
          <Descriptions.Item label="Duration">{formatDuration(trace.DurationMs)}</Descriptions.Item>
          {trace.ErrorMessage && (
            <Descriptions.Item label="Error Message">
              <div style={{ color: '#ff4d4f', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
                {trace.ErrorMessage}
              </div>
            </Descriptions.Item>
          )}
          {trace.Suggestion && (
            <Descriptions.Item label="Suggestion">
              <div style={{ color: '#faad14', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
                💡 {trace.Suggestion}
              </div>
            </Descriptions.Item>
          )}
          {tryParseJson(trace.InputSnapshot) && (
            <Descriptions.Item label="Input Snapshot">
              <pre style={{
                margin: 0,
                padding: 8,
                background: '#f7f9fa',
                borderRadius: 4,
                fontSize: 12,
                maxHeight: 200,
                overflow: 'auto',
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
              }}>
                {typeof tryParseJson(trace.InputSnapshot) === 'string' ? tryParseJson(trace.InputSnapshot) : JSON.stringify(tryParseJson(trace.InputSnapshot), null, 2)}
              </pre>
            </Descriptions.Item>
          )}
          {tryParseJson(trace.OutputSnapshot) && (
            <Descriptions.Item label="Output Snapshot">
              <pre style={{
                margin: 0,
                padding: 8,
                background: '#f7f9fa',
                borderRadius: 4,
                fontSize: 12,
                maxHeight: 200,
                overflow: 'auto',
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
              }}>
                {typeof tryParseJson(trace.OutputSnapshot) === 'string' ? tryParseJson(trace.OutputSnapshot) : JSON.stringify(tryParseJson(trace.OutputSnapshot), null, 2)}
              </pre>
            </Descriptions.Item>
          )}
        </Descriptions>
      </div>
    );

    return {
      key: String(trace.Id || idx),
      label,
      children,
      style: { marginBottom: 4 },
    };
  });

  return (
    <Drawer
      title={
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', paddingRight: 24 }}>
          <span>Execution Trace</span>
          <Space>
            <span style={{ fontSize: 12, color: viewMode === 'overview' ? '#999' : '#1890ff' }}>Debug</span>
            <Switch
              size="small"
              checked={viewMode === 'overview'}
              onChange={(checked) => setViewMode(checked ? 'overview' : 'debug')}
            />
            <span style={{ fontSize: 12, color: viewMode === 'overview' ? '#52c41a' : '#999' }}>Overview</span>
          </Space>
        </div>
      }
      placement="right"
      width={640}
      open={visible}
      onClose={onClose}
      styles={{ body: { padding: '12px 16px' } }}
    >
      {loading ? (
        <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', padding: '60px 0' }}>
          <Spin size="large" tip="Loading execution trace..." />
        </div>
      ) : traces.length === 0 ? (
        <Empty description="No execution trace available" />
      ) : (
        <Collapse
          items={collapseItems}
          defaultActiveKey={traces.filter(t => t.Status === 'Failed').map((t, i) => String(t.Id || i))}
          expandIconPosition="end"
        />
      )}
    </Drawer>
  );
};

export default ExecutionTracePanel;
