import { useState, type FC, type CSSProperties, type ReactNode } from 'react';
import {
  Card,
  Tag,
  Modal,
  Tooltip,
  Button,
  Empty,
  Typography,
  Descriptions,
  Alert,
  Dropdown,
  Select,
  Spin,
  message,
} from 'antd';
import {
  CodeOutlined,
  SearchOutlined,
  BuildOutlined,
  CheckCircleOutlined,
  FileTextOutlined,
  SafetyCertificateOutlined,
  ExperimentOutlined,
  CloudUploadOutlined,
  ApartmentOutlined,
  PlayCircleOutlined,
  ArrowRightOutlined,
  ThunderboltOutlined,
  WarningOutlined,
  MoreOutlined,
  UndoOutlined,
  DiffOutlined,
  HistoryOutlined,
  RedoOutlined,
  ForwardOutlined,
} from '@ant-design/icons';
import ReactDiffViewer, { DiffMethod } from 'react-diff-viewer-continued';
import type { PipelineStage } from '@/components/PipelineRunReport';
import type { AIPluginStatus } from '@/api/projectApi';
import {
  revertHarnessArtifacts,
  listArtifactHistory,
  readArtifactArchive,
  readHarnessArtifact,
} from '@/api/projectApi';
import { StageFunnelSkipReason } from './StageFunnelSkipReason';

const { Text } = Typography;

/** Spec: harness-dual-entry-and-home-report-indicators Phase C2.
 *
 * Vertical timeline of all pipeline stages. Each stage card shows name +
 * icon + 1-sentence description + status tag + duration, with a "View
 * Details" link that opens a modal showing the stage's input/output/dropped
 * /errors. Stages with status="success" show a "Resume from here" button,
 * disabled if any previous stage did not pass.
 *
 * Spec: harness-ai-augmentation-research Task X.1 / X.2 — when `aiPlugins`
 * is provided (the run used `--llm-augmented`), each stage card shows an
 * "AI Enhanced" badge and the detail modal shows an "AI Plugin Output"
 * section with per-plugin status + fallback warnings.
 */
export interface StageNavigatorProps {
  stages: PipelineStage[];
  stageDescriptions?: Record<string, string>;
  /** Called when "Resume from here" clicked on a passed stage. */
  onResume?: (stageName: string) => void;
  /** Called when "Retry from here" clicked on a failed/partial stage.
   * Same backend action as onResume (passes --from-stage to pipeline),
   * but surfaced on failed stages so the user can fix root cause and
   * re-run only the failed stage + downstream. */
  onRetry?: (stageName: string) => void;
  /** Called when "Force run" clicked on a skipped stage. Same backend
   * action (passes --from-stage). Used when the user wants to run a
   * stage that was skipped (e.g., source_probe skipped in cases-driven
   * mode but user wants to run it anyway to populate ontology). */
  onForceRun?: (stageName: string) => void;
  /** Spec: harness-ai-augmentation-research Phase 2.
   * When true, the pipeline is currently running and "Resume from here"
   * buttons are disabled to prevent concurrent runs. */
  isRunning?: boolean;
  /** Spec: harness-ai-augmentation-research Task X.1.
   * AI plugin status list (from `HarnessStatusResult.ai_plugins`).
   * When undefined or empty, no "AI Enhanced" badge is shown — the run
   * was rule-based only (spec §4 Principle 4 — opt-in). When provided,
   * each stage card whose `stage` field matches an AI plugin's stage
   * shows the badge with a per-plugin tooltip breakdown. */
  aiPlugins?: AIPluginStatus[];
  /** Spec §0.6.2 / Task X.5: ID of the current/last pipeline run. Used
   * by the "Revert AI Artifacts" action in the "..." menu. The button is
   * disabled when this is null/undefined (no run recorded yet). */
  harnessRunId?: string | null;
  /** Spec §0.6.6 / Task X.9: project name (slug). Used to fetch archived
   * per-run file versions for the "View History" dropdown. */
  projectName?: string;
  /** Spec §0.6.4 / Task X.7: when true, the current run used
   * `--llm-augmented`. Gates the visibility of "Revert AI Artifacts" and
   * "View Diff" menu items (only meaningful when AI artifacts exist). */
  llmAugmented?: boolean;
  /** Current pipeline mode. When 'cases-driven', source_probe +
   * runtime_census are expected to be skipped — the UI shows a "will be
   * skipped (cases-driven mode)" hint before any run starts, and a
   * "Force run" button on those skipped stages so the user can opt-in
   * to running them anyway (populates ontology for source-driven
   * reuse). When 'source-driven', all 9 stages are expected to run. */
  mode?: 'source-driven' | 'cases-driven' | null;
}

// ─── Stage icon registry ─────────────────────────────────────────────
const STAGE_ICONS: Record<string, ReactNode> = {
  source_probe: <CodeOutlined />,
  runtime_census: <SearchOutlined />,
  semantic_builder: <BuildOutlined />,
  semantic_finalize: <CheckCircleOutlined />,
  case_generator: <FileTextOutlined />,
  validation: <SafetyCertificateOutlined />,
  precheck: <ExperimentOutlined />,
  import_postprocess: <CloudUploadOutlined />,
  case_ontology_inferrer: <ApartmentOutlined />,
};

const STAGE_FALLBACK_ICON = <PlayCircleOutlined />;

function stageIcon(stageName: string): ReactNode {
  return STAGE_ICONS[stageName] ?? STAGE_FALLBACK_ICON;
}

// ─── Status → antd Tag color ─────────────────────────────────────────
function statusTagColor(
  status: PipelineStage['status'],
): 'green' | 'orange' | 'red' | 'default' | 'blue' {
  switch (status) {
    case 'success':
      return 'green';
    case 'partial':
      return 'orange';
    case 'failed':
      return 'red';
    case 'reused':
      return 'blue';
    case 'pending':
      return 'default';
    case 'skipped':
    default:
      return 'default';
  }
}

/** Human-readable label shown on the status tag. */
function statusLabel(status: PipelineStage['status']): string {
  switch (status) {
    case 'success':
      return 'Success';
    case 'partial':
      return 'Partial';
    case 'failed':
      return 'Failed';
    case 'reused':
      return 'Reused';
    case 'pending':
      return 'Pending';
    case 'skipped':
    default:
      return 'Skipped';
  }
}

/** Format ms as "Xs" or "Xms". */
function formatDuration(ms: number | null | undefined): string {
  if (ms == null) return '-';
  if (ms >= 1000) return `${(ms / 1000).toFixed(1)}s`;
  return `${ms}ms`;
}

// ─── AI plugin helpers (Task X.1 / X.2) ──────────────────────────────

/** Maps a `stage_name` (e.g., "source_probe") to its 1-based pipeline
 * stage number (1-7). Used to find which AI plugins belong to which
 * StageNavigator card. The mapping mirrors the canonical pipeline order
 * defined in spec §0.1. */
const STAGE_NAME_TO_NUMBER: Record<string, number> = {
  source_probe: 1,
  runtime_census: 2,
  semantic_builder: 3,
  semantic_finalize: 4,
  case_generator: 5,
  validation: 6,
  supervision_gate: 6,
  precheck: 7,
  import_postprocess: 7,
  case_ontology_inferrer: 1, // ontology inference hooks into source_probe (Stage 1)
};

function stageNumberFor(stageName: string): number | undefined {
  return STAGE_NAME_TO_NUMBER[stageName];
}

/** Returns the AI plugins attached to a given stage name. */
function pluginsForStage(
  plugins: AIPluginStatus[] | undefined,
  stageName: string,
): AIPluginStatus[] {
  if (!plugins || plugins.length === 0) return [];
  const stageNo = stageNumberFor(stageName);
  if (stageNo == null) return [];
  return plugins.filter((p) => p.stage === stageNo);
}

/** Aggregates a list of AI plugins into a single badge color based on
 * the worst status (failed > fallback > running > succeeded > skipped).
 * Per spec implementation requirements:
 *   - GREEN when all AI plugins succeeded
 *   - ORANGE when any plugin fell back to rule-based
 *   - RED when any plugin failed (without fallback)
 */
function aiBadgeColor(plugins: AIPluginStatus[]): 'green' | 'orange' | 'red' {
  if (plugins.some((p) => p.status === 'failed')) return 'red';
  if (plugins.some((p) => p.status === 'fallback')) return 'orange';
  return 'green';
}

/** Builds the tooltip text shown when hovering the "AI Enhanced" badge.
 * Per spec Task X.1.3: "L1 doc rules: +{N} rules, L2 ontology: +{M} triples,
 * L3 cases: +{K} cases". Each plugin shows its artifact count and a short
 * label derived from the plugin id. */
function aiBadgeTooltip(plugins: AIPluginStatus[]): ReactNode {
  return (
    <div>
      <div style={{ fontWeight: 600, marginBottom: 4 }}>AI Enhanced</div>
      {plugins.map((p) => (
        <div key={p.plugin_id} style={{ fontSize: 12 }}>
          <span style={{ fontWeight: 600 }}>{p.plugin_id}</span>{' '}
          <span style={{ color: '#d9d9d9' }}>{p.plugin_name}:</span>{' '}
          <span>+{p.artifact_count}</span>
          {p.status === 'fallback' && (
            <span style={{ color: '#fa8c16', marginLeft: 4 }}>(fallback)</span>
          )}
          {p.status === 'failed' && (
            <span style={{ color: '#ff4d4f', marginLeft: 4 }}>(failed)</span>
          )}
          {p.cost_usd > 0 && (
            <span style={{ color: '#8c8c8c', marginLeft: 4 }}>
              ${p.cost_usd.toFixed(2)}
            </span>
          )}
        </div>
      ))}
    </div>
  );
}

/** Spec: harness-ai-augmentation-research Task X.1.
 * Inline "AI Enhanced" badge shown on stage cards when `--llm-augmented`
 * is on. Hidden when no AI plugins are attached to this stage (no visual
 * clutter for rule-only stages — spec §0.6 "user visibility (optional)"). */
const AIEnhancedBadge: FC<{ plugins: AIPluginStatus[] }> = ({ plugins }) => {
  if (plugins.length === 0) return null;
  const color = aiBadgeColor(plugins);
  return (
    <Tooltip title={aiBadgeTooltip(plugins)} placement="top">
      <Tag
        color={color}
        icon={<ThunderboltOutlined />}
        style={{ margin: 0, fontSize: 11, padding: '0 6px', display: 'inline-flex', alignItems: 'center', gap: 4 }}
      >
        AI Enhanced
      </Tag>
    </Tooltip>
  );
};

/** Spec: harness-ai-augmentation-research Task X.2.
 * Maps an AI plugin status to an antd Tag color for the detail panel. */
function pluginStatusColor(
  status: AIPluginStatus['status'],
): 'green' | 'orange' | 'red' | 'blue' | 'default' {
  switch (status) {
    case 'succeeded':
      return 'green';
    case 'fallback':
      return 'orange';
    case 'failed':
      return 'red';
    case 'running':
      return 'blue';
    case 'skipped':
    default:
      return 'default';
  }
}

// ─── Styles ──────────────────────────────────────────────────────────

const timelineStyle: CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  gap: 0,
  padding: 0,
};

const stageRowStyle: CSSProperties = {
  display: 'flex',
  gap: 12,
  position: 'relative',
};

const railColumnStyle: CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  alignItems: 'center',
  width: 32,
  flexShrink: 0,
};

const iconBubbleStyle = (status: PipelineStage['status']): CSSProperties => ({
  width: 32,
  height: 32,
  borderRadius: '50%',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  fontSize: 16,
  background:
    status === 'success'
      ? '#f6ffed'
      : status === 'failed'
        ? '#fff1f0'
        : status === 'partial'
          ? '#fff7e6'
          : status === 'reused'
            ? '#e6f4ff'
            : '#fafafa',
  color:
    status === 'success'
      ? '#52c41a'
      : status === 'failed'
        ? '#ff4d4f'
        : status === 'partial'
          ? '#fa8c16'
          : status === 'reused'
            ? '#1677ff'
            : '#8c8c8c',
  border: '1px solid #f0f0f0',
  flexShrink: 0,
});

const connectorStyle: CSSProperties = {
  width: 2,
  flex: 1,
  minHeight: 24,
  background: '#f0f0f0',
  marginTop: 4,
  marginBottom: 4,
};

// ─── Component ───────────────────────────────────────────────────────

const StageNavigator: FC<StageNavigatorProps> = ({
  stages,
  stageDescriptions,
  onResume,
  onRetry,
  onForceRun,
  isRunning,
  aiPlugins,
  harnessRunId,
  projectName,
  llmAugmented,
  mode: _mode,
}) => {
  const [activeStage, setActiveStage] = useState<PipelineStage | null>(null);
  // ── Spec §0.6.2 / Task X.5: Revert AI Artifacts modal state ──
  const [revertModalStage, setRevertModalStage] = useState<PipelineStage | null>(null);
  const [reverting, setReverting] = useState(false);
  // ── Spec §0.6.6 / Task X.9: View History dropdown state ──
  const [historyModalStage, setHistoryModalStage] = useState<PipelineStage | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyEntries, setHistoryEntries] = useState<Record<string, Array<{
    source: string;
    timestamp: string;
    path: string;
    size_bytes: number;
  }>>>({});
  // ── Spec §0.6.2 / Task X.5.3: View Diff modal state ──
  const [diffModalStage, setDiffModalStage] = useState<PipelineStage | null>(null);
  const [diffLoading, setDiffLoading] = useState(false);
  const [diffCurrentContent, setDiffCurrentContent] = useState<string>('');
  const [diffArchivedContent, setDiffArchivedContent] = useState<string>('');
  const [diffArchivedLabel, setDiffArchivedLabel] = useState<string>('');
  const [diffSelectedFile, setDiffSelectedFile] = useState<string>('');

  if (!stages || stages.length === 0) {
    return (
      <Card title="Stage Navigator" size="small">
        <Empty description="No stages available. Run the harness pipeline first." />
      </Card>
    );
  }

  /** A stage's "Resume from here" button is disabled if any PREVIOUS stage
   * has status != "success". Spec: harness-dual-entry Phase C2 gating. */
  const canResumeFrom = (index: number): { allowed: boolean; failedStageName?: string } => {
    for (let i = 0; i < index; i++) {
      if (stages[i].status !== 'success') {
        return { allowed: false, failedStageName: stages[i].stage_name };
      }
    }
    return { allowed: true };
  };

  // ── Spec §0.6.2 / Task X.10: Revert AI Artifacts handler ──
  // Confirmation dialog text MUST contain keywords: "Downstream",
  // "NOT be reverted", "re-run without --llm-augmented", "DB imports"
  // (per spec §0.6.2 — keyword assertions, not exact text match).
  const handleRevertArtifacts = (stage: PipelineStage) => {
    if (!harnessRunId) {
      message.warning('No pipeline run recorded yet — cannot revert.');
      return;
    }
    setRevertModalStage(stage);
  };

  const confirmRevert = async () => {
    if (!revertModalStage || !harnessRunId) return;
    setReverting(true);
    try {
      const res = await revertHarnessArtifacts(harnessRunId);
      const data = (res as any)?.data ?? res;
      const reverted = data?.reverted ?? {};
      const totalDeleted = data?.totalDeleted ?? 0;
      if (totalDeleted > 0) {
        message.success(`Reverted ${totalDeleted} AI artifact(s) from ${Object.keys(reverted).length} file(s).`);
      } else {
        message.info('No AI artifacts found to revert (no `source: "llm"` entries).');
      }
      setRevertModalStage(null);
    } catch (err: any) {
      message.error(`Revert failed: ${err?.message || err}`);
    } finally {
      setReverting(false);
    }
  };

  // ── Spec §0.6.6 / Task X.9: View History dropdown handler ──
  const handleViewHistory = async (stage: PipelineStage) => {
    if (!projectName) {
      message.warning('Project name not available — cannot fetch archive history.');
      return;
    }
    setHistoryModalStage(stage);
    setHistoryLoading(true);
    try {
      const res = await listArtifactHistory(projectName);
      const data = (res as any)?.data ?? res;
      const inner = data?.Data ?? data;
      if (inner && typeof inner === 'object') {
        setHistoryEntries(inner as Record<string, Array<{
          source: string;
          timestamp: string;
          path: string;
          size_bytes: number;
        }>>);
      } else {
        setHistoryEntries({});
      }
    } catch (err: any) {
      message.error(`Failed to load archive history: ${err?.message || err}`);
      setHistoryEntries({});
    } finally {
      setHistoryLoading(false);
    }
  };

  // ── Spec §0.6.2 / Task X.5.3 + §0.6.6 / Task X.9.7: View Diff handler ──
  // Loads current per-run file content + an archived version, then shows
  // a side-by-side diff using react-diff-viewer-continued.
  const handleViewDiff = async (stage: PipelineStage, archivedFilename?: string) => {
    if (!projectName) {
      message.warning('Project name not available — cannot load diff.');
      return;
    }
    setDiffModalStage(stage);
    setDiffLoading(true);
    setDiffSelectedFile('');
    setDiffArchivedLabel(archivedFilename ?? '');
    try {
      // Load current artifact content for the stage's primary output file.
      // Stage → primary artifact name mapping (mirrors backend DrilldownArtifactRow).
      const stageArtifactMap: Record<string, string> = {
        source_probe: 'element_registry.json',
        runtime_census: 'runtime_census.json',
        semantic_builder: 'doc_rules.json',
        semantic_finalize: 'semantic_snapshot.json',
        case_generator: 'generated_cases_v2.json',
        validation: 'supervision_report.json',
        supervision_gate: 'supervision_report.json',
        precheck: 'precheck_report.json',
        import_postprocess: 'import_report.json',
        case_ontology_inferrer: 'inferred_ontology.json',
      };
      const artifactName = stageArtifactMap[stage.stage_name] ?? 'doc_rules.json';
      const currentRes = await readHarnessArtifact(projectName, artifactName);
      const currentData = (currentRes as any)?.data ?? currentRes;
      const currentInner = currentData?.Data ?? currentData;
      const currentContent =
        currentInner && typeof currentInner === 'object' && 'content' in currentInner
          ? (currentInner as { content: string }).content
          : typeof currentInner === 'string'
            ? currentInner
            : JSON.stringify(currentInner, null, 2);
      setDiffCurrentContent(currentContent);
      // Load archived version if specified.
      if (archivedFilename) {
        const archRes = await readArtifactArchive(projectName, archivedFilename);
        const archData = (archRes as any)?.data ?? archRes;
        const archInner = archData?.Data ?? archData;
        const archContent =
          typeof archInner === 'string' ? archInner : JSON.stringify(archInner, null, 2);
        setDiffArchivedContent(archContent);
        setDiffArchivedLabel(archivedFilename);
      } else {
        // No archived version selected — show empty placeholder so the
        // user can pick one from the dropdown to populate the right side.
        setDiffArchivedContent('');
        setDiffArchivedLabel('(select an archived version)');
      }
      setDiffSelectedFile(artifactName);
    } catch (err: any) {
      message.error(`Failed to load diff: ${err?.message || err}`);
      setDiffCurrentContent('');
      setDiffArchivedContent('');
    } finally {
      setDiffLoading(false);
    }
  };

  /** Loads an archived version into the diff modal's right pane. */
  const loadArchivedForDiff = async (archivedPath: string, label: string) => {
    if (!projectName) return;
    setDiffLoading(true);
    try {
      // Extract just the filename from the archived path (backend expects
      // a filename like "doc_rules.20260811-1432.json").
      const filename = archivedPath.split(/[\\/]/).pop() ?? archivedPath;
      const res = await readArtifactArchive(projectName, filename);
      const data = (res as any)?.data ?? res;
      const inner = data?.Data ?? data;
      const content = typeof inner === 'string' ? inner : JSON.stringify(inner, null, 2);
      setDiffArchivedContent(content);
      setDiffArchivedLabel(label);
    } catch (err: any) {
      message.error(`Failed to load archived version: ${err?.message || err}`);
    } finally {
      setDiffLoading(false);
    }
  };

  return (
    <Card title="Stage Navigator" size="small" bodyStyle={{ padding: 16 }}>
      <div style={timelineStyle}>
        {stages.map((stage, idx) => {
          const isLast = idx === stages.length - 1;
          const description =
            stageDescriptions?.[stage.stage_name] ??
            stage.impact ??
            'No description available.';
          const statusColor = statusTagColor(stage.status);
          const isFailed = stage.status === 'failed';
          const isPartial = stage.status === 'partial';
          const isSkipped = stage.status === 'skipped';
          const hasErrors = stage.errors && stage.errors.length > 0;
          const canResume =
            stage.status === 'success' ? canResumeFrom(idx) : { allowed: false };
          // Spec: harness-ai-augmentation-research Phase 2.
          // Button is disabled when: (a) a previous stage didn't pass, OR
          // (b) the pipeline is currently running (prevents concurrent runs).
          const resumeDisabledByPrev = !canResume.allowed;
          const resumeDisabledByRunning = !!isRunning;
          const resumeDisabled = resumeDisabledByPrev || resumeDisabledByRunning;
          const resumeTooltip = resumeDisabledByPrev
            ? `Cannot resume — stage ${canResume.failedStageName} did not pass. Fix stage ${canResume.failedStageName} first or resume from an earlier stage.`
            : resumeDisabledByRunning
              ? 'Pipeline is currently running. Wait for it to finish before resuming.'
              : 'Re-run pipeline starting from this stage';
          // Retry button (failed/partial stages): same backend action as
          // resume (passes --from-stage). Disabled when running. The user
          // is expected to have fixed the root cause before clicking.
          const retryDisabledByRunning = !!isRunning;
          const retryTooltip = retryDisabledByRunning
            ? 'Pipeline is currently running. Wait for it to finish before retrying.'
            : 'Re-run pipeline starting from this failed stage (make sure you fixed the root cause first)';
          // Force run button (skipped stages): same backend action. Used
          // when the user wants to run a stage that was skipped (e.g.,
          // source_probe skipped in cases-driven mode but user wants to
          // populate ontology for source-driven reuse).
          const forceRunDisabledByRunning = !!isRunning;
          const forceRunTooltip = forceRunDisabledByRunning
            ? 'Pipeline is currently running. Wait for it to finish before force-running.'
            : 'Run this skipped stage anyway (overrides the skip)';
          // Spec: harness-ai-augmentation-research Task X.1.
          // The badge only renders when at least one AI plugin is attached
          // to this stage. When `aiPlugins` is undefined (rule-based run),
          // pluginsForStage returns [] and the badge is hidden.
          const stagePlugins = pluginsForStage(aiPlugins, stage.stage_name);

          return (
            <div key={stage.stage_name} style={stageRowStyle}>
              {/* Rail column: icon bubble + connector line */}
              <div style={railColumnStyle}>
                <div style={iconBubbleStyle(stage.status)}>{stageIcon(stage.stage_name)}</div>
                {!isLast && <div style={connectorStyle} />}
              </div>

              {/* Stage card — failed stages get a red border to draw the eye */}
              <div
                style={{
                  flex: 1,
                  marginBottom: isLast ? 0 : 12,
                  padding: '10px 12px',
                  borderRadius: 8,
                  background: isFailed ? '#fff1f0' : '#fafafa',
                  border: isFailed
                    ? '1px solid #ffa39e'
                    : hasErrors
                      ? '1px solid #ffd591'
                      : '1px solid #f0f0f0',
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                    flexWrap: 'wrap',
                    marginBottom: 4,
                  }}
                >
                  <Text strong style={{ fontSize: 14 }}>
                    {stage.stage_name}
                  </Text>
                  {/* Spec: harness-console-ux-fixes Task 7 — render a
                      StageFunnelSkipReason tooltip next to the "skipped"
                      status tag, explaining WHY the stage was skipped in
                      plain English (user-initiated vs pipeline-initiated). */}
                  {stage.status === 'skipped' ? (
                    <StageFunnelSkipReason
                      stageName={stage.stage_name}
                      skipReason={stage.skipped_reason ?? undefined}
                    />
                  ) : (
                    <Tag color={statusColor} style={{ margin: 0 }}>
                      {statusLabel(stage.status)}
                    </Tag>
                  )}
                  {/* Spec: harness-ai-augmentation-research Task X.1.
                      "AI Enhanced" badge — hidden when no plugins are attached
                      (rule-based run or stage with no AI hook). */}
                  <AIEnhancedBadge plugins={stagePlugins} />
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {formatDuration(stage.duration_ms)}
                  </Text>
                  <div style={{ marginLeft: 'auto', display: 'flex', gap: 8 }}>
                    <Button
                      type="link"
                      size="small"
                      style={{ padding: 0, height: 'auto', fontSize: 12 }}
                      onClick={() => setActiveStage(stage)}
                    >
                      View Details
                    </Button>
                    {/* Resume button — shown on success stages. Previously
                        hidden on the last stage, but now shown everywhere
                        because the user may want to re-run the whole
                        pipeline from the last stage (e.g., to refresh
                        artifacts after a code change). */}
                    {stage.status === 'success' && onResume && (
                      <Tooltip title={resumeTooltip}>
                        <Button
                          type="link"
                          size="small"
                          disabled={resumeDisabled}
                          style={{
                            padding: 0,
                            height: 'auto',
                            fontSize: 12,
                            color: resumeDisabled ? '#d9d9d9' : '#1677ff',
                          }}
                          onClick={() => !resumeDisabled && onResume(stage.stage_name)}
                        >
                          Resume from here <ArrowRightOutlined />
                        </Button>
                      </Tooltip>
                    )}
                    {/* Retry button — shown on failed + partial stages.
                        Same backend action as Resume (passes --from-stage),
                        but surfaced on failed stages so the user can fix
                        root cause and re-run only the failed stage +
                        downstream. Distinct from "View Error" which just
                        opens the detail modal. */}
                    {(isFailed || isPartial) && onRetry && (
                      <Tooltip title={retryTooltip}>
                        <Button
                          type="link"
                          size="small"
                          disabled={retryDisabledByRunning}
                          style={{
                            padding: 0,
                            height: 'auto',
                            fontSize: 12,
                            color: retryDisabledByRunning ? '#d9d9d9' : '#fa8c16',
                            fontWeight: 600,
                          }}
                          onClick={() =>
                            !retryDisabledByRunning && onRetry(stage.stage_name)
                          }
                        >
                          <RedoOutlined /> Retry from here
                        </Button>
                      </Tooltip>
                    )}
                    {/* Force run button — shown on skipped stages. Lets
                        the user run a stage that was skipped (e.g.,
                        source_probe skipped in cases-driven mode but the
                        user wants to populate ontology for reuse).
                        Backend action is the same (--from-stage). */}
                    {isSkipped && onForceRun && (
                      <Tooltip title={forceRunTooltip}>
                        <Button
                          type="link"
                          size="small"
                          disabled={forceRunDisabledByRunning}
                          style={{
                            padding: 0,
                            height: 'auto',
                            fontSize: 12,
                            color: forceRunDisabledByRunning ? '#d9d9d9' : '#722ed1',
                          }}
                          onClick={() =>
                            !forceRunDisabledByRunning && onForceRun(stage.stage_name)
                          }
                        >
                          <ForwardOutlined /> Force run
                        </Button>
                      </Tooltip>
                    )}
                    {isFailed && (
                      <Button
                        type="link"
                        size="small"
                        danger
                        style={{ padding: 0, height: 'auto', fontSize: 12, fontWeight: 600 }}
                        onClick={() => setActiveStage(stage)}
                      >
                        View Error <ArrowRightOutlined />
                      </Button>
                    )}
                    {/* Spec §0.6.2 / Task X.10.4 + §0.6.6 / Task X.9.6:
                        "..." menu collapsed in stage card to reduce visual
                        noise (per spec §0.6.2 "collapsed in '...' menu —
                        not shown as a primary button"). Menu items:
                          - View Diff (spec §0.6.2 Task X.5.3 — opens
                            rule-based baseline vs AI-augmented comparison)
                          - View History (spec §0.6.6 Task X.9.6 — archived
                            per-run file versions dropdown)
                          - Revert AI Artifacts (spec §0.6.2 Task X.5.4 —
                            deletes top-level `source: "llm"` entries)
                        Only shown when AI augmentation was used (llmAugmented=true),
                        otherwise these actions are not meaningful. */}
                    {llmAugmented && (
                      <Dropdown
                        trigger={['click']}
                        placement="bottomRight"
                        menu={{
                          items: [
                            {
                              key: 'view-diff',
                              icon: <DiffOutlined />,
                              label: 'View Diff',
                              onClick: () => handleViewDiff(stage),
                            },
                            {
                              key: 'view-history',
                              icon: <HistoryOutlined />,
                              label: 'View History',
                              onClick: () => handleViewHistory(stage),
                            },
                            { type: 'divider' as const },
                            {
                              key: 'revert',
                              icon: <UndoOutlined />,
                              label: 'Revert AI Artifacts',
                              disabled: !harnessRunId || !!isRunning,
                              danger: true,
                              onClick: () => handleRevertArtifacts(stage),
                            },
                          ],
                        }}
                      >
                        <Button
                          type="text"
                          size="small"
                          icon={<MoreOutlined />}
                          style={{ padding: '0 4px', height: 'auto', fontSize: 14 }}
                          aria-label={`More actions for ${stage.stage_name}`}
                        />
                      </Dropdown>
                    )}
                  </div>
                </div>
                <Text type="secondary" style={{ fontSize: 12, display: 'block' }}>
                  {description}
                </Text>
                <div style={{ marginTop: 6, fontSize: 11, color: '#8c8c8c' }}>
                  in={stage.input_count} · out={stage.output_count} · dropped={stage.dropped?.length ?? 0}
                  {hasErrors ? ` · errors=${stage.errors.length}` : ''}
                  {stage.skipped_reason ? ` · reason=${stage.skipped_reason}` : ''}
                </div>
                {isFailed && hasErrors && (
                  <div
                    style={{
                      marginTop: 6,
                      padding: '4px 8px',
                      background: '#fff',
                      border: '1px solid #ffa39e',
                      borderRadius: 4,
                      fontSize: 11,
                      color: '#cf1322',
                      fontFamily: 'monospace',
                      whiteSpace: 'nowrap',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                    }}
                    title={stage.errors[0]?.error ?? ''}
                  >
                    {stage.errors[0]?.error ?? '(no error message)'}
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* ── Spec §0.6.2 / Task X.10: Revert AI Artifacts confirmation modal ──
          Keyword assertions (per spec §0.6.2): the dialog text MUST contain
          "Downstream", "NOT be reverted", "re-run without --llm-augmented",
          and "DB imports". Keyword assertions are used (not exact text match)
          so the message can be phrased naturally while still being verifiable. */}
      <Modal
        open={!!revertModalStage}
        onCancel={() => setRevertModalStage(null)}
        title={
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <UndoOutlined style={{ color: '#ff4d4f' }} />
            <span>Revert AI Artifacts</span>
          </div>
        }
        okText="Revert now"
        okButtonProps={{ danger: true, loading: reverting }}
        cancelText="Cancel"
        onOk={confirmRevert}
        width={560}
      >
        <Alert
          type="warning"
          showIcon
          icon={<WarningOutlined />}
          style={{ marginBottom: 12 }}
          message='This action deletes top-level `source: "llm"` entries from per-run output files.'
        />
        <div style={{ fontSize: 13, lineHeight: 1.7, color: '#595959' }}>
          <p style={{ marginTop: 0 }}>
            <Text strong>Revert boundary (spec §0.6.2):</Text>
          </p>
          <ul style={{ paddingLeft: 20, margin: '8px 0' }}>
            <li>
              <Text strong style={{ color: '#cf1322' }}>Downstream</Text> per-run files will{' '}
              <Text strong style={{ color: '#cf1322' }}>NOT be reverted</Text> — L3 cases built
              from L1 rules still exist after revert.
            </li>
            <li>
              <Text strong style={{ color: '#cf1322' }}>DB imports</Text> (rows already written to
              the external system database) will <Text strong style={{ color: '#cf1322' }}>NOT be
              reverted</Text> — DB rows persist unchanged.
            </li>
            <li>
              For a clean rule-based baseline,{' '}
              <Text code>re-run without --llm-augmented</Text> after reverting.
            </li>
          </ul>
          <p style={{ marginBottom: 0, fontSize: 12, color: '#8c8c8c' }}>
            Reverted scope: top-level array elements with `source: "llm"` only (no recursion
            into nested objects). Archived prior versions are preserved (spec §0.6.6).
          </p>
        </div>
      </Modal>

      {/* ── Spec §0.6.6 / Task X.9: View History modal ──
          Shows archived per-run file versions (up to 5 most recent per file)
          with timestamp, size, and a "Load into Diff" action. */}
      <Modal
        open={!!historyModalStage}
        onCancel={() => {
          setHistoryModalStage(null);
          setHistoryEntries({});
        }}
        title={
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <HistoryOutlined style={{ color: '#1677ff' }} />
            <span>Artifact History</span>
            {projectName && <Tag color="blue">{projectName}</Tag>}
          </div>
        }
        footer={null}
        width={640}
      >
        {historyLoading ? (
          <div style={{ textAlign: 'center', padding: 24 }}>
            <Spin />
          </div>
        ) : Object.keys(historyEntries).length === 0 ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="No archived versions yet. Run the pipeline again to create archives."
          />
        ) : (
          <div style={{ maxHeight: '60vh', overflowY: 'auto' }}>
            {Object.entries(historyEntries).map(([filename, versions]) => (
              <div
                key={filename}
                style={{
                  marginBottom: 16,
                  padding: 10,
                  background: '#fafafa',
                  border: '1px solid #f0f0f0',
                  borderRadius: 6,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                  <FileTextOutlined style={{ color: '#1677ff' }} />
                  <Text strong style={{ fontSize: 13 }}>
                    {filename}
                  </Text>
                  <Tag style={{ fontSize: 11, margin: 0 }}>
                    {versions.length} version{versions.length === 1 ? '' : 's'}
                  </Tag>
                </div>
                {versions.length === 0 ? (
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    No archived versions for this file.
                  </Text>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                    {versions.map((v) => (
                      <div
                        key={v.path}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 8,
                          padding: '4px 6px',
                          background: '#fff',
                          border: '1px solid #f0f0f0',
                          borderRadius: 4,
                          fontSize: 12,
                        }}
                      >
                        <HistoryOutlined style={{ color: '#8c8c8c', fontSize: 11 }} />
                        <Text style={{ fontSize: 12, fontFamily: 'monospace' }}>
                          {v.timestamp}
                        </Text>
                        <Text type="secondary" style={{ fontSize: 11 }}>
                          ({(v.size_bytes / 1024).toFixed(1)} KB)
                        </Text>
                        <Button
                          type="link"
                          size="small"
                          icon={<DiffOutlined />}
                          style={{ marginLeft: 'auto', padding: 0, height: 'auto', fontSize: 11 }}
                          onClick={() => {
                            if (historyModalStage) {
                              setHistoryModalStage(null);
                              handleViewDiff(historyModalStage, v.path.split(/[\\/]/).pop() ?? v.path);
                            }
                          }}
                        >
                          Diff vs current
                        </Button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Modal>

      {/* ── Spec §0.6.2 / Task X.5.3 + §0.6.6 / Task X.9.7: View Diff modal ──
          Side-by-side comparison of the current per-run file vs an archived
          version. Uses react-diff-viewer-continued (already a project dep).
          Archived version selector lives at the top so the user can switch
          between historical versions without re-opening the modal. */}
      <Modal
        open={!!diffModalStage}
        onCancel={() => {
          setDiffModalStage(null);
          setDiffCurrentContent('');
          setDiffArchivedContent('');
          setDiffArchivedLabel('');
          setDiffSelectedFile('');
        }}
        title={
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <DiffOutlined style={{ color: '#722ed1' }} />
            <span>Diff Viewer</span>
            {diffSelectedFile && (
              <Tag color="purple" style={{ fontSize: 11 }}>
                {diffSelectedFile}
              </Tag>
            )}
          </div>
        }
        footer={null}
        width="80%"
        style={{ top: 40 }}
        bodyStyle={{ maxHeight: '70vh', overflowY: 'auto' }}
        destroyOnClose
      >
        {/* Archived version selector — populated from historyEntries (or
            fetched on demand if the user opened View Diff directly without
            first opening View History). */}
        {projectName && Object.keys(historyEntries).length > 0 && diffSelectedFile && (
          <div style={{ marginBottom: 12, display: 'flex', alignItems: 'center', gap: 8 }}>
            <Text type="secondary" style={{ fontSize: 12 }}>
              Compare against:
            </Text>
            <Select
              size="small"
              style={{ minWidth: 280 }}
              value={diffArchivedLabel || undefined}
              placeholder="Select an archived version"
              onChange={(value) => {
                const [path, label] = value.split('||');
                loadArchivedForDiff(path, label);
              }}
            >
              {(historyEntries[diffSelectedFile] ?? []).map((v) => (
                <Select.Option
                  key={v.path}
                  value={`${v.path}||${v.timestamp}`}
                >
                  {v.timestamp} ({(v.size_bytes / 1024).toFixed(1)} KB)
                </Select.Option>
              ))}
            </Select>
            <Text type="secondary" style={{ fontSize: 11 }}>
              ← left: current · right: archived
            </Text>
          </div>
        )}
        {diffLoading ? (
          <div style={{ textAlign: 'center', padding: 24 }}>
            <Spin />
          </div>
        ) : diffCurrentContent || diffArchivedContent ? (
          <ReactDiffViewer
            oldValue={diffCurrentContent || '(empty)'}
            newValue={diffArchivedContent || '(no archived version selected)'}
            splitView
            compareMethod={DiffMethod.WORDS}
            useDarkTheme={false}
            hideLineNumbers={false}
            styles={{
              contentText: { fontSize: '12px', lineHeight: '1.5' },
            }}
          />
        ) : (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="No content loaded. Select an archived version above to compare."
          />
        )}
      </Modal>

      {/* Stage details modal */}
      <Modal
        open={!!activeStage}
        onCancel={() => setActiveStage(null)}
        footer={null}
        width="60%"
        style={{ top: 40 }}
        bodyStyle={{ maxHeight: '70vh', overflowY: 'auto' }}
        title={
          activeStage ? (
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              {stageIcon(activeStage.stage_name)}
              <span>{activeStage.stage_name}</span>
              <Tag color={statusTagColor(activeStage.status)} style={{ marginLeft: 8 }}>
                {activeStage.status}
              </Tag>
            </div>
          ) : (
            ''
          )
        }
        destroyOnClose
      >
        {activeStage && (
          <>
            <Descriptions size="small" column={2} bordered style={{ marginBottom: 16 }}>
              <Descriptions.Item label="Input count">
                {activeStage.input_count}
              </Descriptions.Item>
              <Descriptions.Item label="Output count">
                {activeStage.output_count}
              </Descriptions.Item>
              <Descriptions.Item label="Dropped">
                {activeStage.dropped?.length ?? 0}
              </Descriptions.Item>
              <Descriptions.Item label="Errors">
                {activeStage.errors?.length ?? 0}
              </Descriptions.Item>
              <Descriptions.Item label="Duration">
                {formatDuration(activeStage.duration_ms)}
              </Descriptions.Item>
              <Descriptions.Item label="Skipped reason">
                {activeStage.skipped_reason ?? '-'}
              </Descriptions.Item>
            </Descriptions>

            {stageDescriptions?.[activeStage.stage_name] && (
              <div style={{ marginBottom: 16 }}>
                <Text strong>Description</Text>
                <div style={{ marginTop: 4 }}>
                  <Text type="secondary">
                    {stageDescriptions[activeStage.stage_name]}
                  </Text>
                </div>
              </div>
            )}

            {activeStage.impact && (
              <div style={{ marginBottom: 16 }}>
                <Text strong>Impact</Text>
                <div style={{ marginTop: 4 }}>
                  <Text type="secondary">{activeStage.impact}</Text>
                </div>
              </div>
            )}

            {/* Spec: harness-ai-augmentation-research Task X.2.
                Two-section output display. "Rule-Based Output" is always
                shown (the immutable main flow per spec §0.2). "AI Plugin
                Output" is shown only when `--llm-augmented` is on AND at
                least one AI plugin is attached to this stage. When the
                backend does not yet emit `ai_plugins`, the AI Plugin
                Output section shows a discreet "AI plugins not available"
                notice (graceful degradation). */}
            <div style={{ marginBottom: 16 }}>
              <div style={{ marginBottom: 6 }}>
                <Text strong>Rule-Based Output</Text>
                <Tag color="blue" style={{ marginLeft: 8, fontSize: 11 }}>
                  always runs
                </Tag>
              </div>
              <div style={{ fontSize: 12, color: '#595959', paddingLeft: 4 }}>
                in={activeStage.input_count} · out={activeStage.output_count} ·
                dropped={activeStage.dropped?.length ?? 0}
                {activeStage.errors && activeStage.errors.length > 0
                  ? ` · errors=${activeStage.errors.length}`
                  : ''}
              </div>
            </div>

            {/* AI Plugin Output section — only rendered when `aiPlugins` is
                provided (run used `--llm-augmented`). Per spec §4 Principle 4,
                the toggle is opt-in, so this section is hidden by default. */}
            {aiPlugins !== undefined && (
              <div style={{ marginBottom: 16 }}>
                <div style={{ marginBottom: 6, display: 'flex', alignItems: 'center', gap: 6 }}>
                  <ThunderboltOutlined style={{ color: '#722ed1' }} />
                  <Text strong>AI Plugin Output</Text>
                  <Tag color="purple" style={{ fontSize: 11 }}>
                    opt-in (--llm-augmented)
                  </Tag>
                </div>
                {pluginsForStage(aiPlugins, activeStage.stage_name).length === 0 ? (
                  <Text type="secondary" style={{ fontSize: 12, paddingLeft: 4 }}>
                    No AI plugins attached to this stage.
                  </Text>
                ) : (
                  <>
                    {/* Fallback warning banner — shown when any plugin on this
                        stage fell back to rule-based. Per spec §4 Principle 6. */}
                    {pluginsForStage(aiPlugins, activeStage.stage_name)
                      .filter((p) => p.status === 'fallback' || p.status === 'failed')
                      .map((p) => (
                        <Alert
                          key={p.plugin_id}
                          type="warning"
                          showIcon
                          icon={<WarningOutlined />}
                          style={{ marginBottom: 8 }}
                          message={`AI plugin ${p.plugin_id} failed, fell back to rule-based`}
                          description={
                            p.error_message ? (
                              <Text type="secondary" style={{ fontSize: 12 }}>
                                {p.error_message}
                              </Text>
                            ) : undefined
                          }
                        />
                      ))}
                    {/* Per-plugin status list. Each row: plugin id (Tag) +
                        plugin name + status Tag + artifact count + cost. */}
                    <div
                      style={{
                        background: '#fafafa',
                        border: '1px solid #f0f0f0',
                        borderRadius: 6,
                        padding: 8,
                      }}
                    >
                      {pluginsForStage(aiPlugins, activeStage.stage_name).map((p) => (
                        <div
                          key={p.plugin_id}
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: 8,
                            padding: '4px 0',
                            borderBottom: '1px dashed #f0f0f0',
                            fontSize: 12,
                          }}
                        >
                          <Tag color="purple" style={{ margin: 0, fontSize: 11 }}>
                            {p.plugin_id}
                          </Tag>
                          <Text style={{ fontSize: 12, flex: 1 }}>{p.plugin_name}</Text>
                          <Tag color={pluginStatusColor(p.status)} style={{ margin: 0, fontSize: 11 }}>
                            {p.status}
                          </Tag>
                          <Text type="secondary" style={{ fontSize: 11 }}>
                            +{p.artifact_count} artifacts
                          </Text>
                          {p.cost_usd > 0 && (
                            <Text type="secondary" style={{ fontSize: 11 }}>
                              ${p.cost_usd.toFixed(2)}
                            </Text>
                          )}
                        </div>
                      ))}
                    </div>
                  </>
                )}
              </div>
            )}

            {activeStage.errors && activeStage.errors.length > 0 && (
              <div style={{ marginBottom: 16 }}>
                <Text strong>Errors</Text>
                <pre
                  style={{
                    background: '#fff1f0',
                    padding: 12,
                    borderRadius: 6,
                    fontSize: 12,
                    marginTop: 4,
                    maxHeight: 200,
                    overflow: 'auto',
                  }}
                >
                  {activeStage.errors.map((e) => e.error).join('\n\n')}
                </pre>
              </div>
            )}

            {activeStage.dropped && activeStage.dropped.length > 0 && (
              <div>
                <Text strong>Dropped items ({activeStage.dropped.length})</Text>
                <pre
                  style={{
                    background: '#fff7e6',
                    padding: 12,
                    borderRadius: 6,
                    fontSize: 12,
                    marginTop: 4,
                    maxHeight: 200,
                    overflow: 'auto',
                  }}
                >
                  {JSON.stringify(activeStage.dropped, null, 2)}
                </pre>
              </div>
            )}
          </>
        )}
      </Modal>
    </Card>
  );
};

export default StageNavigator;
