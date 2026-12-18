import React, { useState, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from 'react-query';
import {
  Tag,
  Progress,
  Button,
  Empty,
  Skeleton,
  Alert,
  Space,
  Typography,
  Modal,
  Input,
  message,
} from 'antd';
import {
  ArrowLeftOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  PlayCircleOutlined,
  LoadingOutlined,
  ExperimentOutlined,
  FileDoneOutlined,
  BulbOutlined,
  RocketOutlined,
  AimOutlined,
  FileSearchOutlined,
  InfoCircleOutlined,
  WarningOutlined,
  ArrowRightOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';
import {
  getProjectHostDetail,
  getStepStatus,
  startExecution,
  signOff,
} from '@/api/projectHostApi';
import type { ProjectHostDetail as ProjectHostDetailData, ProjectHostStep } from '@/api/projectHostApi';
import {
  StepStatus,
  StepResponsibility,
  SignOffDecision,
} from './ProjectHostTypes';
import { getWaveMetadata, waveIndex } from './ProjectHostConstants';
import AIOutputDialog from './AIOutputDialog';
import styles from './index.module.less';

const { Text } = Typography;

// ---------------------------------------------------------------------------
// ProjectHostDetail — single AI Native project page at /project-host/:projectId.
// Layout (Fluent + idea-box + compare-bar + flow-grid style):
//   Header -> Idea Box (real data) -> Compare Bar (OLD vs NEW)
//   -> 5-col Flow Grid (Wave 1..5) -> Post-Wave section
//   -> 6 Step Detail Cards (What/How/Done/Outputs guidance)
// Spec: rebuild-home-and-add-ai-native-project-host/spec.md §2.2 / §2.3
// ---------------------------------------------------------------------------

const STATUS_TAG_COLOR: Record<string, string> = {
  PENDING: 'default',
  IN_PROGRESS: 'processing',
  COMPLETED: 'success',
  BLOCKED: 'error',
};

const RESPONSIBILITY_TAG_COLOR: Record<string, string> = {
  AI: 'purple',
  TC: 'blue',
  PO: 'gold',
  Human: 'cyan',
};

function isStepStatus(status: string, expected: StepStatus): boolean {
  return status === expected;
}

function responsibilityMatches(responsibility: string, expected: StepResponsibility): boolean {
  return responsibility?.toLowerCase() === expected;
}

// Map a step's Status to a flow-card CSS variant.
function flowCardClass(status: string, isMerge = false): string {
  const parts: string[] = [styles.flowCard];
  if (isMerge) parts.push(styles.merge);
  if (status === StepStatus.COMPLETED) parts.push(styles.completed);
  if (status === StepStatus.IN_PROGRESS) parts.push(styles.inProgress);
  if (status === StepStatus.BLOCKED) parts.push(styles.blocked);
  return parts.filter(Boolean).join(' ');
}

// Map a step's Status to a fc-out color class.
function flowOutClass(status: string): string {
  if (status === StepStatus.COMPLETED) return styles.fcOutGreen;
  if (status === StepStatus.IN_PROGRESS) return styles.fcOutOrange;
  if (status === StepStatus.BLOCKED) return styles.fcOutRed;
  return styles.fcOutGray;
}

// Map a step's Status to a short label for fc-out.
function flowOutLabel(status: string): string {
  if (status === StepStatus.COMPLETED) return 'DONE';
  if (status === StepStatus.IN_PROGRESS) return 'RUNNING';
  if (status === StepStatus.BLOCKED) return 'BLOCKED';
  return 'PENDING';
}

const ProjectHostDetail: React.FC = () => {
  const { projectId } = useParams<{ projectId: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [aiDialogStep, setAiDialogStep] = useState<ProjectHostStep | null>(null);
  const [startingStepId, setStartingStepId] = useState<string | null>(null);
  const [signOffModal, setSignOffModal] = useState<{ decision: SignOffDecision } | null>(null);
  const [signOffNotes, setSignOffNotes] = useState('');
  const [signingOff, setSigningOff] = useState(false);

  const queryKey = ['projectHostDetail', projectId];

  const { data, isLoading, isError, error } = useQuery(
    queryKey,
    async () => {
      if (!projectId) {
        throw new Error('projectId is required');
      }
      const res = await getProjectHostDetail(projectId);
      if (res?.Tag === 1) {
        return res.Data as ProjectHostDetailData;
      }
      throw new Error(res?.Message || 'Failed to load project detail');
    },
    {
      enabled: !!projectId,
      keepPreviousData: true,
    },
  );

  const refetch = () => {
    queryClient.invalidateQueries(queryKey);
    queryClient.invalidateQueries(['projectHostList']);
  };

  const handleStartExecution = async (step: ProjectHostStep) => {
    if (!projectId) return;
    setStartingStepId(step.StepId);
    try {
      const res = await startExecution(projectId, step.StepId);
      if (res?.Tag === 1) {
        message.success(`Step "${step.Name}" execution started`);
        refetch();
      } else {
        message.error(res?.Message || 'Failed to start execution');
      }
    } catch (e: unknown) {
      const err = e as { message?: string };
      message.error(err?.message || 'Failed to start execution');
    } finally {
      setStartingStepId(null);
    }
  };

  const openSignOff = (decision: SignOffDecision) => {
    setSignOffNotes('');
    setSignOffModal({ decision });
  };

  const handleSignOffConfirm = async () => {
    if (!projectId || !signOffModal) return;
    const { decision } = signOffModal;
    if (decision === SignOffDecision.REJECTED && !signOffNotes.trim()) {
      message.warning('Please enter a remediation plan');
      return;
    }
    setSigningOff(true);
    try {
      const remediationPlan = decision === SignOffDecision.REJECTED ? signOffNotes.trim() : undefined;
      const revisionNotes = decision === SignOffDecision.NEEDS_REVISION ? signOffNotes.trim() : undefined;
      const res = await signOff(projectId, decision, remediationPlan, revisionNotes);
      if (res?.Tag === 1) {
        message.success(`PO sign-off recorded: ${decision}`);
        setSignOffModal(null);
        setSignOffNotes('');
        refetch();
      } else {
        message.error(res?.Message || 'Failed to submit sign-off');
      }
    } catch (e: unknown) {
      const err = e as { message?: string };
      message.error(err?.message || 'Failed to submit sign-off');
    } finally {
      setSigningOff(false);
    }
  };

  if (!projectId) {
    return (
      <div className={styles.detailPage}>
        <Alert type="error" message="Missing projectId in URL" showIcon />
      </div>
    );
  }

  if (isLoading && !data) {
    return (
      <div className={styles.detailPage}>
        <Skeleton active paragraph={{ rows: 8 }} />
      </div>
    );
  }

  if (isError && !data) {
    const err = error as { message?: string };
    return (
      <div className={styles.detailPage}>
        <Alert
          type="error"
          message="Failed to load project detail"
          description={err?.message || 'Unknown error'}
          showIcon
          action={
            <Button size="small" onClick={() => navigate('/')}>
              Back to Home
            </Button>
          }
        />
      </div>
    );
  }

  if (!data) {
    return (
      <div className={styles.detailPage}>
        <Empty description="Project not found" />
      </div>
    );
  }

  const {
    Project: project,
    GoalAProgress,
    GoalBProgress,
    GoalCProgress,
    SignOffDecision: existingDecision,
    Steps,
  } = data;

  const isPostWaveCompleted = existingDecision === SignOffDecision.APPROVED;

  // Split steps into Wave 1..5 (flow grid) and Post-Wave (separate section).
  // Steps[].Wave is "Wave 1".."Wave 5" / "Post-Wave".
  const waveSteps = Steps.filter((s) => !s.Wave?.toLowerCase().includes('post'));
  const postWaveStep = Steps.find((s) => s.Wave?.toLowerCase().includes('post'));

  // For compare-bar: OLD = CasesTotal (legacy hand-written target),
  //                  NEW = CasesGenerated (AI-generated so far).
  const oldCount = project.CasesTotal || 0;
  const newCount = project.CasesGenerated || 0;
  const coveragePct = project.CoverageRate || 0;

  // For idea-box highlight color: pass rate >= 70 green, else warning.
  const passRateColor = project.PassRate >= 70 ? 'hlGreen' : 'hlWarn';

  return (
    <div className={styles.detailPage}>
      <div className={styles.detailContainer}>
        {/* Header: back button + project name + status */}
        <div className={styles.detailHeaderRow}>
          <Button
            type="text"
            icon={<ArrowLeftOutlined />}
            onClick={() => navigate('/')}
          >
            Back
          </Button>
          <h2 className={styles.detailTitle}>{project.Name}</h2>
          <Tag color="purple" style={{ fontSize: 13, padding: '4px 12px' }}>
            {project.CurrentWave || 'Wave 1'}
          </Tag>
          <Tag
            color={
              project.Status === 'NEEDS_REMEDIATION'
                ? 'error'
                : project.Status === 'LONG_TERM_SEDIMENTATION'
                ? 'success'
                : 'processing'
            }
          >
            {project.Status || 'ACTIVE'}
          </Tag>
        </div>
        <div className={styles.detailSubtitle}>
          AI Native Project Host — 6-step Wave pipeline (Wave 1 static scan → Wave 5 execution → Post-Wave PO sign-off)
        </div>

        {/* ── Idea Box — real-data summary ── */}
        <div className={styles.sectionTitle}>
          <ThunderboltOutlined />
          Project Snapshot
          <span className={styles.badge}>LIVE</span>
        </div>
        <div className={styles.ideaBox}>
          <div className={styles.ideaLine}>
            Project <span className={styles.hl}>{project.Name}</span> is at{' '}
            <span className={styles.hl}>{project.CurrentWave || 'Wave 1'}</span> with{' '}
            <span className={styles.hl}>{project.OverallProgress}%</span> overall progress.
          </div>
          <div className={styles.ideaLine}>
            <span className={styles.hlGreen}>{project.CasesGenerated}</span> of{' '}
            <span className={styles.hl}>{project.CasesTotal}</span> cases generated,{' '}
            <span className={styles.hlGreen}>{project.CasesExecuted}</span> executed,{' '}
            <span className={styles[passRateColor]}>{project.PassRate}%</span> pass rate.
          </div>
          <div className={styles.ideaLine}>
            Goal A (Semantic Layer): <span className={styles.hl}>{GoalAProgress}%</span>
            {' · '}
            Goal B (High-Executability): <span className={styles.hl}>{GoalBProgress}%</span>
            {' · '}
            Goal C (PO Decision Report): <span className={styles.hl}>{GoalCProgress}%</span>
          </div>
          <div className={styles.ideaLine}>
            Coverage rate: <span className={styles.hlGreen}>{project.CoverageRate}%</span>
            {' · '}
            Status:{' '}
            <span className={styles[passRateColor]}>{project.Status || 'ACTIVE'}</span>
          </div>
        </div>

        {/* ── Compare Bar — OLD vs NEW ── */}
        <div className={styles.sectionTitle}>
          <ArrowRightOutlined />
          Transformation
          <span className={`${styles.badge} ${styles.badgeGreen}`}>AI NATIVE</span>
        </div>
        <div className={styles.compareBar}>
          <div className={`${styles.cbItem} ${styles.cbOld}`}>
            <div className={styles.cbLabel}>Before (Manual)</div>
            <div className={styles.cbLine}>{oldCount.toLocaleString()} hand-written cases</div>
            <div className={styles.cbMeta}>
              Manual IntentHint extraction · 1 LLM call per case · ~80% cost on routing
            </div>
          </div>
          <div className={styles.cbArrow}>
            <ArrowRightOutlined />
          </div>
          <div className={`${styles.cbItem} ${styles.cbNew}`}>
            <div className={styles.cbLabel}>After (Wave Pipeline)</div>
            <div className={styles.cbLine}>
              {newCount.toLocaleString()} AI-generated cases, {coveragePct}% coverage
            </div>
            <div className={styles.cbMeta}>
              Static + dynamic scan foundation · 0 LLM calls on FastPath · closed-loop sedimentation
            </div>
          </div>
        </div>

        {/* ── Flow Grid — 5-col Wave cards (real step data) ── */}
        <div className={styles.sectionTitle}>
          <RocketOutlined />
          Wave Pipeline
          <span className={styles.badge}>5 STEPS + POST-WAVE</span>
        </div>
        <div className={styles.flowGrid}>
          {waveSteps.map((step, i) => {
            const meta = getWaveMetadata(step.Wave);
            const isMerge = step.Wave === 'Wave 3';
            const idx = waveIndex(step.Wave);
            return (
              <div
                key={step.StepId || i}
                className={flowCardClass(step.Status, isMerge)}
                onClick={() => {
                  // Click scrolls to the corresponding detail card below.
                  const el = document.getElementById(`step-detail-${step.StepId || i}`);
                  el?.scrollIntoView({ behavior: 'smooth', block: 'start' });
                }}
              >
                {isMerge ? <div className={styles.mergeTag}>MERGE</div> : null}
                <div className={styles.fcNum}>
                  Wave {idx >= 0 ? idx + 1 : i + 1}
                </div>
                <div className={styles.fcTitle}>{step.Name}</div>
                <div className={styles.fcOwner}>
                  Owner: {step.Responsibility || 'AI'}
                </div>
                <div className={styles.fcDesc}>{meta.what}</div>
                <div className={`${styles.fcOut} ${flowOutClass(step.Status)}`}>
                  {flowOutLabel(step.Status)}
                </div>
              </div>
            );
          })}
        </div>

        {/* ── Post-Wave section (separate, below flow grid) ── */}
        {postWaveStep ? (
          <div className={styles.postWaveSection}>
            <div className={styles.postWaveHeader}>
              <div className={styles.postWaveTitle}>
                <CheckCircleOutlined style={{ color: '#0066ff' }} />
                Post-Wave: Coverage Audit + PO Sign-Off
                <Tag color={STATUS_TAG_COLOR[postWaveStep.Status] || 'default'}>
                  {postWaveStep.Status}
                </Tag>
              </div>
              <div>
                {existingDecision ? (
                  <Tag
                    color={
                      existingDecision === SignOffDecision.APPROVED
                        ? 'success'
                        : existingDecision === SignOffDecision.REJECTED
                        ? 'error'
                        : 'warning'
                    }
                  >
                    PO: {existingDecision}
                  </Tag>
                ) : null}
              </div>
            </div>
            <div className={styles.postWaveDesc}>
              Final coverage report + project-level PO decision. Once APPROVED, the project transitions
              to Long-Term Sedimentation. NEEDS_REVISION returns to Wave 4. REJECTED marks the project
              as NEEDS_REMEDIATION.
            </div>
            {!isPostWaveCompleted ? (
              <Space>
                <Button
                  size="small"
                  style={{ borderColor: '#16a34a', color: '#16a34a' }}
                  disabled={!!existingDecision}
                  onClick={() => {
                    Modal.confirm({
                      title: 'Confirm PO Sign-Off: APPROVED',
                      content:
                        'This will transition the project to Long-Term Sedimentation and mark it as completed. Continue?',
                      okText: 'Approve',
                      cancelText: 'Cancel',
                      okButtonProps: { style: { background: '#16a34a', borderColor: '#16a34a' } },
                      onOk: () => openSignOff(SignOffDecision.APPROVED),
                    });
                  }}
                >
                  Approve
                </Button>
                <Button
                  size="small"
                  style={{ borderColor: '#d97706', color: '#d97706' }}
                  disabled={!!existingDecision}
                  onClick={() => openSignOff(SignOffDecision.NEEDS_REVISION)}
                >
                  Needs Revision
                </Button>
                <Button
                  size="small"
                  danger
                  disabled={!!existingDecision}
                  onClick={() => openSignOff(SignOffDecision.REJECTED)}
                >
                  Reject
                </Button>
              </Space>
            ) : (
              <div style={{ color: '#16a34a', fontSize: 13, fontWeight: 600 }}>
                <CheckCircleOutlined style={{ marginRight: 6 }} />
                Project approved and transitioned to Long-Term Sedimentation.
              </div>
            )}
          </div>
        ) : null}

        {/* ── Step Detail Cards (6 cards below — What/How/Done/Outputs guidance) ── */}
        <div className={styles.stepDetailsSection}>
          <div className={styles.stepDetailsTitle}>
            <InfoCircleOutlined />
            Step-by-Step Guidance
            <span className={styles.badge}>WHAT · HOW · DONE · OUTPUTS</span>
          </div>
          <div>
            {Steps.map((step, idx) => (
              <StepCard
                key={step.StepId || idx}
                step={step}
                index={idx}
                startingStepId={startingStepId}
                onPasteAIOutput={() => setAiDialogStep(step)}
                onStartExecution={() => handleStartExecution(step)}
                onSignOff={openSignOff}
                existingSignOffDecision={existingDecision}
                isPostWaveCompleted={isPostWaveCompleted}
                projectId={projectId}
                onStepStatusChanged={refetch}
              />
            ))}
          </div>
        </div>
      </div>

      {/* AI Output Dialog */}
      <AIOutputDialog
        open={!!aiDialogStep}
        projectId={projectId}
        stepId={aiDialogStep?.StepId || ''}
        stepName={aiDialogStep?.Name}
        onClose={() => setAiDialogStep(null)}
        onSuccess={refetch}
      />

      {/* Sign-Off notes modal (REJECTED / NEEDS_REVISION) */}
      <Modal
        title={`PO Sign-Off: ${signOffModal?.decision || ''}`}
        open={!!signOffModal}
        onCancel={() => {
          setSignOffModal(null);
          setSignOffNotes('');
        }}
        onOk={handleSignOffConfirm}
        okText="Confirm Sign-Off"
        cancelText="Cancel"
        confirmLoading={signingOff}
        okButtonProps={{
          danger: signOffModal?.decision === SignOffDecision.REJECTED,
        }}
        destroyOnClose
      >
        <div style={{ padding: '12px 0' }}>
          {signOffModal?.decision === SignOffDecision.REJECTED ? (
            <>
              <div style={{ marginBottom: 6, fontWeight: 500 }}>
                <span style={{ color: '#ff4d4f' }}>*</span> Remediation Plan
              </div>
              <Input.TextArea
                value={signOffNotes}
                onChange={(e) => setSignOffNotes(e.target.value)}
                rows={4}
                placeholder="Describe what needs to be fixed before this project can be re-signed-off..."
              />
              <div style={{ marginTop: 8, color: '#6b7280', fontSize: 12 }}>
                Project will be marked as NEEDS_REMEDIATION.
              </div>
            </>
          ) : signOffModal?.decision === SignOffDecision.NEEDS_REVISION ? (
            <>
              <div style={{ marginBottom: 6, fontWeight: 500 }}>Revision Notes (optional)</div>
              <Input.TextArea
                value={signOffNotes}
                onChange={(e) => setSignOffNotes(e.target.value)}
                rows={4}
                placeholder="Describe what revisions are needed..."
              />
            </>
          ) : null}
        </div>
      </Modal>
    </div>
  );
};

// ---------------------------------------------------------------------------
// Single step card — Fluent style with 4 explicit sections:
//   What is this step | How to do it | Done criteria | Output artifacts
// ---------------------------------------------------------------------------

interface StepCardProps {
  step: ProjectHostStep;
  index: number;
  startingStepId: string | null;
  onPasteAIOutput: () => void;
  onStartExecution: () => void;
  onSignOff: (decision: SignOffDecision) => void;
  existingSignOffDecision: string | null;
  isPostWaveCompleted: boolean;
  projectId: string | undefined;
  onStepStatusChanged: () => void;
}

const StepCard: React.FC<StepCardProps> = ({
  step,
  index,
  startingStepId,
  onPasteAIOutput,
  onStartExecution,
  onSignOff,
  existingSignOffDecision,
  isPostWaveCompleted,
  projectId,
  onStepStatusChanged,
}) => {
  const {
    StepId,
    Wave,
    Name,
    Responsibility,
    Status,
    Inputs,
    Outputs,
    Blockers,
    StartedAt,
    CompletedAt,
    ProgressPercent,
    ProgressMessage,
  } = step;

  const isPending = isStepStatus(Status, StepStatus.PENDING);
  const isInProgress = isStepStatus(Status, StepStatus.IN_PROGRESS);
  const isCompleted = isStepStatus(Status, StepStatus.COMPLETED);
  const isBlocked = isStepStatus(Status, StepStatus.BLOCKED);

  const isAI = responsibilityMatches(Responsibility, StepResponsibility.AI);
  const isTC = responsibilityMatches(Responsibility, StepResponsibility.TC);
  const isPostWaveStep = (Wave || '').toLowerCase().includes('post');

  const starting = startingStepId === StepId;

  // Pull Wave metadata — What / How / Done / Outputs
  const waveMeta = getWaveMetadata(Wave);

  // MVP+1: poll the lightweight /status endpoint every 3s while IN_PROGRESS.
  const [liveProgress, setLiveProgress] = useState<{ percent: number | null; message: string | null }>({
    percent: ProgressPercent ?? null,
    message: ProgressMessage ?? null,
  });

  useEffect(() => {
    setLiveProgress({ percent: ProgressPercent ?? null, message: ProgressMessage ?? null });
  }, [ProgressPercent, ProgressMessage]);

  useEffect(() => {
    if (!isInProgress || !projectId || !StepId) {
      return;
    }
    let cancelled = false;
    let timer: ReturnType<typeof setInterval> | null = null;
    const poll = async () => {
      try {
        const res = await getStepStatus(projectId, StepId);
        if (cancelled) return;
        if (res?.Tag === 1 && res?.Data) {
          const data = res.Data;
          if (data.Status && data.Status !== StepStatus.IN_PROGRESS) {
            if (timer) clearInterval(timer);
            onStepStatusChanged();
            return;
          }
          setLiveProgress({
            percent: data.ProgressPercent ?? null,
            message: data.ProgressMessage ?? null,
          });
        }
      } catch {
        // Silent — polling failures should not bother the user.
      }
    };
    poll();
    timer = setInterval(poll, 3000);
    return () => {
      cancelled = true;
      if (timer) clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isInProgress, projectId, StepId]);

  const confirmApprove = () => {
    Modal.confirm({
      title: 'Confirm PO Sign-Off: APPROVED',
      content:
        'This will transition the project to Long-Term Sedimentation and mark it as completed. Continue?',
      okText: 'Approve',
      cancelText: 'Cancel',
      okButtonProps: { style: { background: '#52c41a', borderColor: '#52c41a' } },
      onOk: () => onSignOff(SignOffDecision.APPROVED),
    });
  };

  const stepCardClass = [
    styles.stepCard,
    isCompleted ? styles.stepCompleted : '',
    isInProgress ? styles.stepInProgress : '',
    isBlocked ? styles.stepBlocked : '',
    isPending ? styles.stepPending : '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <div className={stepCardClass}>
      {/* Header: index + name + status tag + responsibility tag + wave tag */}
      <div className={styles.stepHeader}>
        <span className={styles.stepIndex}>{`#${index + 1}`}</span>
        <span className={styles.stepName}>{Name}</span>
        <Tag color={STATUS_TAG_COLOR[Status] || 'default'}>{Status}</Tag>
        <Tag color={RESPONSIBILITY_TAG_COLOR[Responsibility] || 'default'}>{Responsibility}</Tag>
        {Wave ? <Tag>{Wave}</Tag> : null}
      </div>

      {/* Body: 4 explicit sections */}
      <div className={styles.stepBody}>
        {/* 4-section grid */}
        <div className={styles.stepSections}>
          {/* WHAT — what is this step */}
          <div className={`${styles.stepSection} ${styles.whatSection}`}>
            <div className={styles.sectionLabel}>
              <InfoCircleOutlined />
              What is this step
            </div>
            <div className={styles.sectionText}>{waveMeta.what}</div>
            <div className={styles.sectionPurpose}>{waveMeta.purpose}</div>
          </div>

          {/* HOW — how to do it */}
          <div className={`${styles.stepSection} ${styles.howSection}`}>
            <div className={styles.sectionLabel}>
              <RocketOutlined />
              How to do it
            </div>
            <ul className={styles.sectionList}>
              {waveMeta.howTo.map((line, i) => (
                <li
                  key={i}
                  className={line.startsWith('  ') && line.trim().startsWith('.') ? styles.mono : ''}
                >
                  {line.startsWith('  ') ? line.trim() : line}
                </li>
              ))}
            </ul>
          </div>

          {/* DONE — completion criteria */}
          <div className={`${styles.stepSection} ${styles.doneSection}`}>
            <div className={styles.sectionLabel}>
              <AimOutlined />
              Done criteria
            </div>
            <ul className={styles.sectionList}>
              {waveMeta.doneCriteria.map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
          </div>

          {/* OUTPUTS — concrete artifacts */}
          <div className={`${styles.stepSection} ${styles.outputsSection}`}>
            <div className={styles.sectionLabel}>
              <FileSearchOutlined />
              Output artifacts
            </div>
            <ul className={styles.sectionList}>
              {waveMeta.outputArtifacts.map((o, i) => (
                <li key={i}>
                  <FileDoneOutlined style={{ marginRight: 4, color: '#faad14' }} />
                  {o}
                </li>
              ))}
            </ul>
          </div>
        </div>

        {/* Tip / callout */}
        {waveMeta.tip ? (
          <div
            className={`${styles.stepTip} ${
              waveMeta.tip.tone === 'info'
                ? styles.toneInfo
                : waveMeta.tip.tone === 'warning'
                ? styles.toneWarning
                : styles.toneSuccess
            }`}
          >
            {waveMeta.tip.tone === 'warning' ? <WarningOutlined /> : <BulbOutlined />}
            <span>{waveMeta.tip.text}</span>
          </div>
        ) : null}

        {/* Inputs checklist (DB-driven, may overlap with Output artifacts but kept for traceability) */}
        {Inputs.length > 0 ? (
          <div style={{ marginBottom: 12 }}>
            <div style={{ marginBottom: 4, fontWeight: 500, fontSize: 12, color: '#6b7280' }}>
              <ExperimentOutlined style={{ marginRight: 6 }} />
              Required Inputs (from previous steps)
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 12px', fontSize: 12 }}>
              {Inputs.map((item, i) => (
                <Tag key={i} style={{ fontSize: 11 }}>
                  {item}
                </Tag>
              ))}
            </div>
          </div>
        ) : null}

        {/* Outputs checklist (DB-driven, shows actual submitted outputs) */}
        {Outputs.length > 0 ? (
          <div style={{ marginBottom: 12 }}>
            <div style={{ marginBottom: 4, fontWeight: 500, fontSize: 12, color: '#6b7280' }}>
              <FileDoneOutlined style={{ marginRight: 6 }} />
              Submitted Outputs (from AI/TC submissions)
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 12px', fontSize: 12 }}>
              {Outputs.map((item, i) => (
                <Tag
                  key={i}
                  color={isCompleted ? 'success' : 'default'}
                  style={{ fontSize: 11 }}
                  icon={isCompleted ? <CheckCircleOutlined /> : <CloseCircleOutlined />}
                >
                  {item}
                </Tag>
              ))}
            </div>
          </div>
        ) : null}

        {/* Blockers */}
        {isBlocked && Blockers.length > 0 ? (
          <Alert
            className={styles.blockersAlert}
            type="error"
            showIcon
            message="Step is blocked"
            description={
              <ul style={{ margin: 0, paddingLeft: 18 }}>
                {Blockers.map((b, i) => (
                  <li key={i}>{b}</li>
                ))}
              </ul>
            }
          />
        ) : null}

        {/* Timestamps */}
        {(isCompleted && CompletedAt) || (isInProgress && StartedAt) ? (
          <div className={styles.timestampRow}>
            {isCompleted && CompletedAt
              ? `Completed at ${new Date(CompletedAt).toLocaleString()}`
              : isInProgress && StartedAt
              ? `Started at ${new Date(StartedAt).toLocaleString()}`
              : ''}
          </div>
        ) : null}

        {/* MVP+1: Real-time progress bar */}
        {isInProgress ? (
          <div className={styles.liveProgress}>
            <div className={styles.liveHeader}>
              <span className={styles.liveMessage}>
                <LoadingOutlined style={{ marginRight: 6 }} />
                {liveProgress.message || 'Execution in progress...'}
              </span>
              {liveProgress.percent !== null ? (
                <span className={styles.livePercent}>{liveProgress.percent}%</span>
              ) : null}
            </div>
            {liveProgress.percent !== null ? (
              <Progress percent={liveProgress.percent} size="small" status="active" showInfo={false} />
            ) : (
              <Progress size="small" status="active" showInfo={false} percent={0} />
            )}
          </div>
        ) : null}

        {/* Footer actions */}
        <div className={styles.stepFooter}>
          {isAI && (isPending || isInProgress) ? (
            <Button type="primary" icon={<FileDoneOutlined />} onClick={onPasteAIOutput}>
              Paste AI Output
            </Button>
          ) : null}

          {isTC && isPending ? (
            <Button
              type="primary"
              icon={<PlayCircleOutlined />}
              loading={starting}
              onClick={onStartExecution}
            >
              Start Execution
            </Button>
          ) : null}

          {isTC && isInProgress ? (
            <Button disabled icon={<LoadingOutlined />}>
              In Progress...
            </Button>
          ) : null}

          {isPostWaveStep && !isCompleted ? (
            <Space>
              <Text type="secondary" style={{ fontSize: 12 }}>
                PO Sign-Off:
              </Text>
              <Button
                size="small"
                style={{ borderColor: '#52c41a', color: '#52c41a' }}
                disabled={!!existingSignOffDecision}
                onClick={confirmApprove}
              >
                Approve
              </Button>
              <Button
                size="small"
                style={{ borderColor: '#faad14', color: '#faad14' }}
                disabled={!!existingSignOffDecision}
                onClick={() => onSignOff(SignOffDecision.NEEDS_REVISION)}
              >
                Needs Revision
              </Button>
              <Button
                size="small"
                danger
                disabled={!!existingSignOffDecision}
                onClick={() => onSignOff(SignOffDecision.REJECTED)}
              >
                Reject
              </Button>
            </Space>
          ) : null}

          {isPostWaveStep && isCompleted && existingSignOffDecision ? (
            <Tag
              color={
                existingSignOffDecision === SignOffDecision.APPROVED
                  ? 'success'
                  : existingSignOffDecision === SignOffDecision.REJECTED
                  ? 'error'
                  : 'warning'
              }
            >
              PO: {existingSignOffDecision}
            </Tag>
          ) : null}

          {isCompleted ? (
            <Tag color="success" icon={<CheckCircleOutlined />}>
              Completed
            </Tag>
          ) : null}

          {isBlocked ? (
            <Tag color="error" icon={<CloseCircleOutlined />}>
              Blocked
            </Tag>
          ) : null}
        </div>

        {isPostWaveCompleted ? (
          <div className={styles.postWaveBanner}>
            <CheckCircleOutlined />
            Project approved and transitioned to Long-Term Sedimentation.
          </div>
        ) : null}
      </div>
    </div>
  );
};

export default ProjectHostDetail;
