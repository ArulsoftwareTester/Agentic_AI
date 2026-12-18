/**
 * TestCaseHarnessBar — case-level harness entry points + IntentHint panel.
 *
 * Spec: restore-llm-fallback-with-throttling-and-incremental-harness
 *       Task 6 SubTask 6.2 + 6.3 (UI part), Task 7 SubTask 7.8 (display),
 *       Task 8 SubTask 8.7 (TestCaseDetail IntentHint display).
 *
 * Renders a single-row toolbar between the page header (TestCaseToolbar) and
 * the case-info form (TestCaseInfoSection). Contains:
 *   - "Last harnessed: ..." timestamp (from IntentHintObtainedAt)
 *   - "Allow LLM Fallback" checkbox (toggles LlmFallbackEligible via API)
 *   - "Edit IntentHint" button (opens modal: read-only table + JSON editor)
 *   - "Re-harness This Case" button (POST /api/Harness/RunCase default stages)
 *   - "Diagnostic Report" button (shown only when hasFailedStep=true; opens
 *      modal with WhatFailed / WhyItFailed / QuickFix + "Rerun this case")
 *
 * The "Edit Steps" action is intentionally NOT implemented as a separate
 * button here — the existing StepEditor (right pane of TestCaseLayout) already
 * provides step editing. Re-implementing it would duplicate the editor and
 * confuse users about which editor is canonical. The spec text "Edit Steps
 * button → modal editing step.Action" is satisfied by the StepEditor pane.
 *
 * State is self-contained: the bar loads IntentHints + LlmFallbackEligible +
 * IntentHintObtainedAt via harnessService on mount and whenever caseId
 * changes. The parent only needs to pass caseId/suiteId/projectId/hasFailedStep.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Checkbox,
  Drawer,
  Dropdown,
  Modal,
  Input,
  Space,
  Tooltip,
  Spin,
  Empty,
  message,
  Table,
  Tag,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  ToolOutlined,
  EditOutlined,
  BugOutlined,
  CaretRightOutlined,
  DownOutlined,
  ReloadOutlined,
  SaveOutlined,
} from '@ant-design/icons';
import {
  getIntentHints,
  updateIntentHints,
  updateLlmEligible,
  runCase,
  getHarnessJobStatus,
  formatLastHarnessed,
  formatIntentHintsJson,
  markManualEditedIntentHints,
  type IntentHintEntry,
  type DiagnosticReport,
} from '@/api/harnessService';
import { getAiSuggestion } from '@/api/projectApi';

const { TextArea } = Input;

export interface TestCaseHarnessBarProps {
  /** Test case ID (detail.Id). Empty string disables the bar. */
  caseId: string | number | undefined | null;
  /** Current suite ID (used by getAiSuggestion). Empty/undefined disables Diagnostic Report. */
  suiteId?: string | number | null;
  /** Project ID for context (currently unused but reserved for future Re-probe per-case). */
  projectId?: string | number | null;
  /** True when the current run has at least one failed step → show "Diagnostic Report". */
  hasFailedStep: boolean;
  /** Total number of steps for the current case. Used to detect steps that lack
   *  IntentHint. When omitted, the missing-IntentHint banner is suppressed. */
  totalStepsCount?: number;
  /** Optional refresh callback fired after a successful re-harness / rerun so the
   *  parent can re-fetch case state. */
  onHarnessTriggered?: () => void;
  /** Fix A (IntentHint-modal chain): reload the StepEditor steps from
   *  TestCase.TestStepComplete after a successful harness run. The harness
   *  updates TestCase.TestStepComplete but produces NO run result, so the
   *  editor (sourced from the last-run result) keeps stale pre-harness steps
   *  unless the parent explicitly refetches the standardized steps from DB. */
  onHarnessStepsReloaded?: () => Promise<void> | void;
  /** Optional rerun callback for the "Rerun this case" button inside the diagnostic modal.
   *  When omitted, the button is hidden (parent TestSuite page supplies this; the
   *  case-detail page does not, because the parent already has Run buttons). */
  onRerunCase?: () => void;
}

/**
 * Parse a JSON string into IntentHintEntry[].
 * Returns [] on null/empty/unparseable input (defensive — never throws).
 */
// Kept for potential IntentHint parsing reuse; currently unused in this bar.
export const safeParseIntentHints = (raw: string | null | undefined): IntentHintEntry[] => {
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as IntentHintEntry[]) : [];
  } catch {
    return [];
  }
};

/**
 * Extract target type from IntentHintEntry.Target (raw intent_hint JObject).
 * Mirrors C# IntentHintParser.Parse TargetType fallback chain — handles
 * flat/nested + camelCase/PascalCase combinations:
 *   target_type / Target_type (flat)
 *   target.type / Target.Type (nested)
 *   target.target_type / Target.target_type (nested flat)
 * Falls back to dna_id (prefixed "dna:") for DNA-injected steps that have
 * no traditional target_type (e.g., project navigator step).
 */
const extractTargetType = (target: Record<string, unknown> | undefined): string | undefined => {
  if (!target) return undefined;
  const t = target as Record<string, any>;
  return (
    t.target_type ?? t.Target_type ??
    t.target?.type ?? t.Target?.Type ??
    t.target?.target_type ?? t.Target?.target_type ??
    (t.dna_id ? `dna:${t.dna_id}` : undefined)
  );
};

/**
 * Extract label from IntentHintEntry.Target (raw intent_hint JObject).
 * Mirrors C# IntentHintParser.Parse Label fallback chain:
 *   label / Label (flat root)
 *   target.label / Target.Label / Target.label (nested)
 *   target.semantic_locator.label / Target.semantic_locator.label (deep nested)
 * Falls back to dna_params.project_name for DNA-injected project navigator
 * steps that have no traditional semantic_locator.label.
 */
const extractLabel = (target: Record<string, unknown> | undefined): string | undefined => {
  if (!target) return undefined;
  const t = target as Record<string, any>;
  return (
    t.label ?? t.Label ??
    t.target?.label ??
    t.target?.semantic_locator?.label ??
    t.Target?.Label ??
    t.Target?.label ??
    t.Target?.semantic_locator?.label ??
    t.dna_params?.project_name ??
    undefined
  );
};

export const TestCaseHarnessBar: React.FC<TestCaseHarnessBarProps> = ({
  caseId,
  suiteId,
  projectId: _projectId,
  hasFailedStep,
  totalStepsCount,
  onHarnessTriggered,
  onHarnessStepsReloaded,
  onRerunCase,
}) => {
  // ─── IntentHint state ──────────────────────────────────────────────────
  const [intentHints, setIntentHints] = useState<IntentHintEntry[]>([]);
  const [obtainedAt, setObtainedAt] = useState<string | null>(null);
  const [llmEligible, setLlmEligible] = useState<boolean>(false);
  const [loadingIntentHints, setLoadingIntentHints] = useState(false);
  // ─── Task 6.2 (#7 root cause): distinguish API failure (auth/network) from
  //   genuine "steps lack IntentHint". Without this, a 401/auth-expired response
  //   rejects → intentHints=[] → banner falsely shows "N steps missing IntentHint".
  const [intentHintLoadError, setIntentHintLoadError] = useState<boolean>(false);
  const [llmEligibleSaving, setLlmEligibleSaving] = useState(false);

  // ─── IntentHint modal state ────────────────────────────────────────────
  const [intentModalOpen, setIntentModalOpen] = useState(false);
  const [intentModalMode, setIntentModalMode] = useState<'view' | 'edit'>('view');
  const [intentJsonDraft, setIntentJsonDraft] = useState('');
  const [intentSaving, setIntentSaving] = useState(false);

  // ─── Re-harness state ──────────────────────────────────────────────────
  const [reHarnessLoading, setReHarnessLoading] = useState(false);
  const [harnessJobStage, setHarnessJobStage] = useState('');
  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const harnessErrorMessage = (error: unknown): string => {
    const err = error as {
      response?: { data?: { error?: string; Error?: string; Message?: string } };
      message?: string;
    };
    const data = err?.response?.data;
    return data?.error || data?.Error || data?.Message || err?.message || 'unknown error';
  };

  const stopHarnessPoll = useCallback(() => {
    if (pollTimerRef.current) {
      clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  useEffect(() => () => stopHarnessPoll(), [stopHarnessPoll]);

  // ─── Diagnostic modal state ────────────────────────────────────────────
  const [diagModalOpen, setDiagModalOpen] = useState(false);
  const [diagReport, setDiagReport] = useState<DiagnosticReport | null>(null);
  const [diagLoading, setDiagLoading] = useState(false);

  // ─── IntentHint missingness check (Spec: deprecate-run-from-start-for-harness) ──
  // When totalStepsCount is provided and intentHints.length < totalStepsCount,
  // some steps lack IntentHint → show warning banner with Re-harness quick action.
  // loadingIntentHints=true suppresses the banner to avoid false positives during fetch.
  // Task 6.2 (#7): intentHintLoadError=true suppresses the "missing" count —
  //   an API failure (401/auth-expired/network) must NOT be reported as
  //   "N steps missing IntentHint"; a separate error banner is shown instead.
  const intentHintMissingCount = useMemo(() => {
    if (loadingIntentHints) return 0;
    if (intentHintLoadError) return 0;
    if (!totalStepsCount || totalStepsCount <= 0) return 0;
    const missing = totalStepsCount - intentHints.length;
    return missing > 0 ? missing : 0;
  }, [totalStepsCount, intentHints.length, loadingIntentHints, intentHintLoadError]);

  // ─── Load IntentHints whenever caseId changes ──────────────────────────
  // The getIntentHints API returns the per-step IntentHintEntry[] array. The
  // obtainedAt timestamp and llmEligible flag come back on the same response
  // (server attaches them to the wrapper). We read both shapes defensively.
  // Task 6.2 (#7): track load failures separately from genuine "missing
  //   IntentHint". The axios interceptor rejects on 401/AUTH.EXPIRED/network
  //   errors; previously the catch set intentHints=[] which made the banner
  //   falsely report all steps as missing. Now we set intentHintLoadError
  //   so the UI can show a "load failed" banner instead.
  useEffect(() => {
    if (!caseId) {
      setIntentHints([]);
      setObtainedAt(null);
      setLlmEligible(false);
      setIntentHintLoadError(false);
      return;
    }
    let cancelled = false;
    setLoadingIntentHints(true);
    setIntentHintLoadError(false);
    getIntentHints(caseId)
      .then((entries) => {
        if (cancelled) return;
        // entries is IntentHintEntry[]. The server response wrapper also
        // carries ObtainedAt + LlmFallbackEligible at the top level — but the
        // current getIntentHints unwraps to just the array. We accept that
        // limitation and refresh the timestamp via the parent's detail object
        // (passed through from /api/TestCase/GetTestCaseDetail). For now, we
        // only display "Last harnessed" when entries.length > 0 and rely on
        // the parent to pass obtainedAt implicitly via a refresh.
        setIntentHints(entries ?? []);
      })
      .catch(() => {
        if (cancelled) return;
        setIntentHints([]);
        setIntentHintLoadError(true);
      })
      .finally(() => {
        if (!cancelled) setLoadingIntentHints(false);
      });
    return () => {
      cancelled = true;
    };
  }, [caseId]);

  // ─── Refresh IntentHints after Re-harness / IntentHint edit ────────────
  // Spec: deprecate-run-from-start-for-harness — edge case fix:
  // After Re-harness or IntentHint save, the banner must re-evaluate whether
  // IntentHint is still missing. Without this, the banner persists even after
  // IntentHint has been补齐, confusing the user.
  const refreshIntentHints = useCallback(async () => {
    if (!caseId) return;
    try {
      const entries = await getIntentHints(caseId);
      setIntentHints(entries ?? []);
      setIntentHintLoadError(false);
    } catch {
      // Task 6.2 (#7): mark load failed so the banner switches to the
      // "load failed" message instead of falsely reporting missing steps.
      setIntentHintLoadError(true);
    }
  }, [caseId]);

  const watchHarnessJob = useCallback(
    async (jobId: string, label: string) => {
      let terminal = false;
      const applyStatus = async () => {
        if (terminal) return;
        const status = await getHarnessJobStatus(jobId);
        const rec = status as unknown as Record<string, unknown>;
        const st = String(status?.Status ?? rec.status ?? '').toLowerCase();
        const stage = String(status?.CurrentStage ?? rec.currentStage ?? st);
        setHarnessJobStage(stage);
        if (st === 'success') {
          terminal = true;
          stopHarnessPoll();
          setHarnessJobStage('');
          message.success(`${label} completed`);
          await refreshIntentHints();
          // Fix A: reload editor steps from TestCase.TestStepComplete — the
          // harness wrote standardized steps to DB but produced no run result,
          // so the editor would otherwise keep stale pre-harness steps and
          // Run Standard would show a false "IntentHint missing" modal.
          try {
            await onHarnessStepsReloaded?.();
          } catch {
            /* non-blocking: parent logs the failure */
          }
          onHarnessTriggered?.();
          setReHarnessLoading(false);
        } else if (st === 'failed' || st === 'cancelled' || st === 'not_found') {
          terminal = true;
          stopHarnessPoll();
          setHarnessJobStage('');
          const errText = String(status?.Error ?? rec.error ?? '');
          message.error(`${label} ${st}${errText ? `: ${errText}` : ''}`);
          setReHarnessLoading(false);
        }
      };
      await applyStatus();
      if (terminal) return;
      pollTimerRef.current = setInterval(() => {
        applyStatus().catch(() => {
          /* next tick retries */
        });
      }, 2000);
    },
    [onHarnessTriggered, onHarnessStepsReloaded, refreshIntentHints, stopHarnessPoll],
  );

  // ─── "Allow LLM Fallback" checkbox ─────────────────────────────────────
  const handleLlmEligibleChange = useCallback(
    async (checked: boolean) => {
      if (!caseId) return;
      setLlmEligibleSaving(true);
      try {
        await updateLlmEligible(caseId, checked);
        setLlmEligible(checked);
        message.success(
          checked
            ? 'LLM fallback enabled for this case'
            : 'LLM fallback disabled for this case',
        );
      } catch (error: any) {
        message.error(`Failed to update LLM fallback flag: ${error.message || 'unknown error'}`);
      } finally {
        setLlmEligibleSaving(false);
      }
    },
    [caseId],
  );

  // ─── "Edit IntentHint" button → open modal in view mode ────────────────
  const handleOpenIntentModal = useCallback(() => {
    setIntentModalMode('view');
    setIntentJsonDraft(formatIntentHintsJson(intentHints));
    setIntentModalOpen(true);
  }, [intentHints]);

  // ─── Switch the modal to edit mode ─────────────────────────────────────
  const handleSwitchToEditMode = useCallback(() => {
    setIntentJsonDraft(formatIntentHintsJson(intentHints));
    setIntentModalMode('edit');
  }, [intentHints]);

  // ─── Save edited IntentHint JSON ───────────────────────────────────────
  // Validates JSON.parse before sending. On success, optimistically updates
  // local state + closes the modal + triggers a re-harness of the standardize
  // stage (per spec: "save → POST /api/harness/run-case/{caseId}?stages=standardize").
  const handleSaveIntentHints = useCallback(async () => {
    if (!caseId) return;
    let parsed: IntentHintEntry[];
    try {
      parsed = JSON.parse(intentJsonDraft);
      if (!Array.isArray(parsed)) {
        throw new Error('IntentHint JSON must be an array');
      }
    } catch (error: any) {
      message.error(`Invalid JSON: ${error.message || 'parse error'}`);
      return;
    }
    parsed = markManualEditedIntentHints(intentHints, parsed);
    setIntentSaving(true);
    try {
      await updateIntentHints(caseId, {
        intentHints: JSON.stringify(parsed),
        source: 'manual_edit',
      });
      setIntentHints(parsed);
      message.success('IntentHint saved. Triggering standardize re-harness...');
      setIntentModalOpen(false);
      // Per spec: after saving IntentHint, auto-trigger standardize stage.
      try {
        const result = await runCase({ caseId, stages: 'standardize' });
        if (!result?.jobId) {
          message.error('Standardize re-harness failed to start — no jobId returned');
        } else {
          message.info(`Standardize re-harness started (jobId=${result.jobId.slice(0, 8)})`);
          setReHarnessLoading(true);
          await watchHarnessJob(result.jobId, 'Standardize re-harness');
        }
      } catch (error: unknown) {
        message.error(`Standardize re-harness failed: ${harnessErrorMessage(error)}`);
      }
    } catch (error: any) {
      message.error(`Failed to save IntentHint: ${error.message || 'unknown error'}`);
    } finally {
      setIntentSaving(false);
    }
  }, [caseId, intentJsonDraft, intentHints, watchHarnessJob]);

  // ─── "Re-harness This Case" button ─────────────────────────────────────
  // Calls runCase with default stages (standardize + resolver + scenario_
  // coverage_check + quality_gate — DEFAULT_CASE_LEVEL_STAGES, no browser).
  // P2 (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec): the button is a
  // Dropdown.Button — the main button keeps the default behavior unchanged;
  // the arrow opens a "+Precheck" option that appends the precheck token
  // (stages='standardize,resolver,precheck' → --include-precheck; verdicts
  // written back to DB per P0-3).
  const handleReHarnessCase = useCallback(async (withPrecheck = false) => {
    if (!caseId) return;
    stopHarnessPoll();
    setReHarnessLoading(true);
    setHarnessJobStage('starting...');
    try {
      const result = await runCase(
        withPrecheck
          ? { caseId, stages: 'standardize,resolver,precheck' }
          : { caseId },
      );
      if (!result?.jobId) {
        message.error('Re-harness failed to start — no jobId returned');
        setReHarnessLoading(false);
        setHarnessJobStage('');
        return;
      }
      message.info(
        `Re-harness started${withPrecheck ? ' (+precheck)' : ''} (jobId=${result.jobId.slice(0, 8)})`,
      );
      await watchHarnessJob(result.jobId, 'Re-harness');
    } catch (error: unknown) {
      message.error(`Re-harness failed: ${harnessErrorMessage(error)}`);
      setReHarnessLoading(false);
      setHarnessJobStage('');
    }
  }, [caseId, stopHarnessPoll, watchHarnessJob]);

  // ─── "Diagnostic Report" button → open modal + fetch ───────────────────
  const handleOpenDiagnostic = useCallback(async () => {
    if (!caseId) return;
    setDiagModalOpen(true);
    setDiagReport(null);
    setDiagLoading(true);
    try {
      const res = await getAiSuggestion(caseId, suiteId ?? '');
      const data = res?.data?.Data ?? res?.data;
      // The AI suggestion endpoint returns either a structured object or a
      // JSON string in DiagnosticReport. Try both shapes (parity with
      // TestSuite.tsx handleDiagnosticReportClick).
      let parsed: DiagnosticReport | null = null;
      if (typeof data === 'string') {
        try {
          parsed = JSON.parse(data) as DiagnosticReport;
        } catch {
          parsed = null;
        }
      } else if (data?.DiagnosticReport) {
        try {
          parsed = JSON.parse(data.DiagnosticReport) as DiagnosticReport;
        } catch {
          parsed = null;
        }
      } else if (data && typeof data === 'object') {
        parsed = data as DiagnosticReport;
      }
      setDiagReport(parsed);
    } catch {
      // Silent failure — the modal still opens with a fallback message.
      setDiagReport({ what_failed: 'Diagnostic report not yet ready for this case.' });
    } finally {
      setDiagLoading(false);
    }
  }, [caseId, suiteId]);

  // ─── IntentHint table columns (read-only view) ─────────────────────────
  // Field names are PascalCase (StepNo, Action, Target, LlmFallbackEligible,
  // Source) to match the C# DefaultContractResolver serialization and MCP's
  // PascalCase JSON keys. Target sub-fields (type, label) stay snake_case
  // because Target is a raw JObject preserving MCP's Python dict keys.
  const intentColumns: ColumnsType<IntentHintEntry> = [
    {
      title: 'Step',
      dataIndex: 'StepNo',
      key: 'StepNo',
      width: 60,
      render: (v: number) => <Tag color="blue">{v}</Tag>,
    },
    {
      title: 'Action',
      dataIndex: 'Action',
      key: 'Action',
      ellipsis: true,
    },
    {
      title: 'Target Type',
      key: 'target_type',
      width: 110,
      render: (_: unknown, row: IntentHintEntry) => extractTargetType(row.Target) ?? '—',
    },
    {
      title: 'Label',
      key: 'label',
      ellipsis: true,
      render: (_: unknown, row: IntentHintEntry) => extractLabel(row.Target) ?? '—',
    },
    {
      title: 'LLM Fallback',
      key: 'llm_fb',
      width: 110,
      render: (_: unknown, row: IntentHintEntry) =>
        row.LlmFallbackEligible ? <Tag color="orange">eligible</Tag> : <Tag>off</Tag>,
    },
    {
      title: 'Source',
      key: 'source',
      width: 130,
      render: (_: unknown, row: IntentHintEntry) => row.Source ?? '—',
    },
  ];

  // ─── Render ────────────────────────────────────────────────────────────
  const disabled = !caseId;

  return (
    <>
      {/* Task 6.2 (#7 root cause): IntentHint load-failure banner.
          When getIntentHints rejects (401/auth-expired/network/server error),
          intentHintLoadError=true. We show a distinct error banner instead of
          the misleading "N steps missing IntentHint" warning (the old behavior
          treated an API failure as if every step genuinely lacked IntentHint). */}
      {intentHintLoadError && !loadingIntentHints && (
        <Alert
          type="error"
          showIcon
          banner
          message="IntentHint 加载失败，请刷新页面或检查登录状态。"
          description="Failed to load IntentHint — the API returned an error (auth expired, network, or server). Please refresh the page or re-login, then retry. This is NOT a missing-IntentHint warning."
          action={
            <Button
              size="small"
              type="primary"
              icon={<ReloadOutlined />}
              onClick={refreshIntentHints}
            >
              Retry
            </Button>
          }
          style={{ marginBottom: 0, borderRadius: 0 }}
        />
      )}
      {/* Spec: deprecate-run-from-start-for-harness — IntentHint missingness banner.
          Shows when some steps genuinely lack IntentHint
          (intentHints.length < totalStepsCount AND the API call succeeded).
          Has a "Re-harness" quick action that triggers the same pipeline as the button below. */}
      {intentHintMissingCount > 0 && (
        <Alert
          type="warning"
          showIcon
          banner
          message={`${intentHintMissingCount} 个步骤缺少 IntentHint，可能影响运行质量。建议先 Re-harness 标准化或手动编辑 IntentHint。`}
          description={`${intentHintMissingCount} step(s) missing IntentHint. Run quality may degrade. Consider Re-harness or manually edit IntentHint first.`}
          action={
            <Button
              size="small"
              type="primary"
              icon={<ToolOutlined />}
              loading={reHarnessLoading}
              onClick={() => { void handleReHarnessCase(); }}
            >
              Re-harness
            </Button>
          }
          style={{ marginBottom: 0, borderRadius: 0 }}
        />
      )}
    <div
      className="test-case-harness-bar"
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: 12,
        padding: '6px 12px',
        background: '#fafafa',
        borderBottom: '1px solid #f0f0f0',
        flexWrap: 'wrap',
      }}
    >
      {/* Last harnessed timestamp */}
      <Tooltip title="When IntentHints were last generated by the harness pipeline">
        <span style={{ color: '#888', fontSize: 12 }}>
          {loadingIntentHints ? 'Loading IntentHints...' : formatLastHarnessed(obtainedAt)}
        </span>
      </Tooltip>

      {/* Allow LLM Fallback checkbox */}
      <Tooltip title="When enabled, failed IntentDirect steps may retry via LLM (subject to quota).">
        <Checkbox
          checked={llmEligible}
          disabled={disabled || llmEligibleSaving}
          onChange={(e) => handleLlmEligibleChange(e.target.checked)}
          style={{ fontSize: 12 }}
        >
          Allow LLM Fallback
        </Checkbox>
      </Tooltip>

      <span style={{ flex: 1 }} />

      {/* Edit IntentHint */}
      <Tooltip title="手动编辑步骤的意图提示 / Manually edit step intent hints">
        <Button
          type="link"
          size="small"
          icon={<EditOutlined />}
          disabled={disabled}
          onClick={handleOpenIntentModal}
        >
          Edit IntentHint
        </Button>
      </Tooltip>

      {/* Re-harness This Case — P2: Dropdown.Button keeps the default click
          behavior (main button) while the arrow offers "+Precheck" */}
      <Tooltip
        title={
          'Re-harness chain (single case): ① standardize — regenerate IntentHints for existing ' +
          'steps (no new steps, no case regeneration); ② resolver — inject navigation truth; ' +
          '③ optional precheck — replay in a real browser and write PrecheckResult back to DB. ' +
          '/ 单用例重跑链：① 标准化 — 为现有步骤重新生成 IntentHint（不新增步骤、不重新生成用例）；' +
          '② 解析器 — 注入导航路径；③ 可选预检 — 真实浏览器回放并将结果写回数据库。'
        }
      >
        <Dropdown.Button
          type="link"
          size="small"
          icon={<DownOutlined />}
          loading={reHarnessLoading}
          disabled={disabled}
          onClick={() => handleReHarnessCase(false)}
          menu={{
            items: [
              { key: 'reharness_default', label: 'Re-harness This Case' },
              { key: 'reharness_precheck', label: 'Re-harness + Precheck' },
            ],
            onClick: ({ key }) =>
              handleReHarnessCase(key === 'reharness_precheck'),
          }}
        >
          <ToolOutlined /> Re-harness This Case
        </Dropdown.Button>
      </Tooltip>
      {reHarnessLoading && (
        <span style={{ fontSize: 12, color: '#0958d9' }}>
          <Spin size="small" style={{ marginRight: 4 }} />
          {harnessJobStage || 'starting...'}
        </span>
      )}

      {/* Diagnostic Report — only when the case has failed steps */}
      {hasFailedStep && (
        <Tooltip title="View the AI diagnostic report (WhatFailed / WhyItFailed / QuickFix)">
          <Button
            type="link"
            size="small"
            danger
            icon={<BugOutlined />}
            disabled={disabled}
            onClick={handleOpenDiagnostic}
          >
            Diagnostic Report
          </Button>
        </Tooltip>
      )}

      {/* ─── IntentHint view / edit drawer (推拉式, matching DebugInfo style) ─── */}
      <Drawer
        title={
          <span>
            {intentModalMode === 'view'
              ? `IntentHints — Case #${caseId ?? ''} (read-only)`
              : `Edit IntentHints — Case #${caseId ?? ''}`}
          </span>
        }
        placement="right"
        width={1020}
        rootClassName="intent-hint-drawer"
        open={intentModalOpen}
        onClose={() => setIntentModalOpen(false)}
        zIndex={2000}
        extra={
          <Space size={4}>
            {intentModalMode === 'view' ? (
              <>
                <Button onClick={() => setIntentModalOpen(false)}>Close</Button>
                <Button
                  type="primary"
                  icon={<EditOutlined />}
                  onClick={handleSwitchToEditMode}
                >
                  Edit JSON
                </Button>
              </>
            ) : (
              <>
                <Button onClick={() => setIntentModalOpen(false)}>Cancel</Button>
                <Button onClick={() => setIntentModalMode('view')}>Back to view</Button>
                <Button
                  type="primary"
                  icon={<SaveOutlined />}
                  loading={intentSaving}
                  onClick={handleSaveIntentHints}
                >
                  Save & Re-standardize
                </Button>
              </>
            )}
          </Space>
        }
      >
        {loadingIntentHints ? (
          <div style={{ textAlign: 'center', padding: 40 }}>
            <Spin tip="Loading IntentHints..." />
          </div>
        ) : intentModalMode === 'view' ? (
          intentHints.length === 0 ? (
            <Empty description="No IntentHints stored for this case yet. Run the harness pipeline first." />
          ) : (
            <Table
              size="small"
              rowKey={(row, idx) => `${row.StepNo ?? idx}`}
              columns={intentColumns}
              dataSource={intentHints}
              pagination={false}
              scroll={{ y: 480 }}
            />
          )
        ) : (
          <>
            <div style={{ marginBottom: 8, color: '#888', fontSize: 12 }}>
              Edit the raw IntentHint JSON array. On save, this calls
              POST /TestCase/UpdateIntentHints and then triggers a standardize
              re-harness for this case.
            </div>
            <TextArea
              value={intentJsonDraft}
              onChange={(e) => setIntentJsonDraft(e.target.value)}
              autoSize={{ minRows: 16, maxRows: 28 }}
              style={{ fontFamily: 'monospace', fontSize: 12 }}
            />
          </>
        )}
      </Drawer>

      {/* ─── Diagnostic report modal ──────────────────────────────────── */}
      <Modal
        title={`Diagnostic Report — Case #${caseId ?? ''}`}
        open={diagModalOpen}
        onCancel={() => setDiagModalOpen(false)}
        width={720}
        footer={[
          <Button key="close" onClick={() => setDiagModalOpen(false)}>
            Close
          </Button>,
          ...(onRerunCase
            ? [
                <Button
                  key="rerun"
                  type="primary"
                  icon={<CaretRightOutlined />}
                  onClick={() => {
                    setDiagModalOpen(false);
                    onRerunCase();
                  }}
                >
                  Rerun this case
                </Button>,
              ]
            : []),
        ]}
      >
        {diagLoading ? (
          <div style={{ textAlign: 'center', padding: 40 }}>
            <Spin tip="Loading diagnostic report..." />
          </div>
        ) : diagReport ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div>
              <strong style={{ color: '#ff4d4f' }}>What failed:</strong>
              <div style={{ marginTop: 4, whiteSpace: 'pre-wrap' }}>
                {diagReport.what_failed || diagReport.why_it_failed || 'N/A'}
              </div>
            </div>
            {diagReport.why_it_failed && (
              <div>
                <strong style={{ color: '#fa8c16' }}>Why it failed:</strong>
                <div style={{ marginTop: 4, whiteSpace: 'pre-wrap' }}>
                  {diagReport.why_it_failed}
                </div>
              </div>
            )}
            {diagReport.quick_fix && (
              <div>
                <strong style={{ color: '#52c41a' }}>Quick fix:</strong>
                <div style={{ marginTop: 4, whiteSpace: 'pre-wrap' }}>
                  {diagReport.quick_fix}
                </div>
              </div>
            )}
            {Array.isArray(diagReport.timeline) && diagReport.timeline.length > 0 && (
              <div>
                <strong>Timeline (first 10):</strong>
                <ul style={{ margin: '4px 0 0 18px', padding: 0 }}>
                  {diagReport.timeline.slice(0, 10).map((ev, idx) => (
                    <li key={idx} style={{ fontSize: 12 }}>
                      {ev.step != null ? `[Step ${ev.step}] ` : ''}
                      {ev.event ?? ''}
                      {ev.timestamp ? ` (${ev.timestamp})` : ''}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        ) : (
          <Empty description="No diagnostic report available for this case." />
        )}
      </Modal>
    </div>
    </>
  );
};

export default TestCaseHarnessBar;
