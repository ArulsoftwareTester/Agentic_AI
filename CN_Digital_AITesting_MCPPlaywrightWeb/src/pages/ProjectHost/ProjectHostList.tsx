import React, { useState } from 'react';
import { useQuery, useQueryClient } from 'react-query';
import { useNavigate } from 'react-router-dom';
import { Tag, Progress, Button, Empty, Modal, Input, Spin, message, Tooltip } from 'antd';
import {
  PlusOutlined,
  RightOutlined,
  ReloadOutlined,
  ThunderboltOutlined,
  InfoCircleOutlined,
  ArrowRightOutlined,
  CheckCircleOutlined,
  RocketOutlined,
  ExperimentOutlined,
  FileSearchOutlined,
  FileDoneOutlined,
  BulbOutlined,
} from '@ant-design/icons';
import { getProjectHostList, createProjectHost } from '@/api/projectHostApi';
import type { ProjectHostSummary } from '@/api/projectHostApi';
import { ProjectHostStatus } from './ProjectHostTypes';
import { WAVE_ORDER } from './ProjectHostConstants';
import styles from './index.module.less';

// ---------------------------------------------------------------------------
// ProjectHostList — embedded in Home page.
// ALWAYS shows the showcase (idea-box + compare-bar + flow-grid) so users can
// see what the 6-step Wave pipeline does, even when no projects exist yet.
// Then lists all AI Native projects as Fluent-style cards below.
// Spec: rebuild-home-and-add-ai-native-project-host/spec.md §2.1 (Project Host List)
// ---------------------------------------------------------------------------

const STATUS_TAG_COLOR: Record<string, string> = {
  PENDING: 'default',
  ACTIVE: 'processing',
  LONG_TERM_SEDIMENTATION: 'success',
  NEEDS_REMEDIATION: 'error',
};

// Static showcase data for the 6 Wave steps (always displayed in the flow grid).
// Ordered to match WAVE_ORDER. Owner + what + output label per step.
const WAVE_SHOWCASE: Array<{
  wave: string;
  owner: string;
  what: string;
  icon: React.ReactNode;
  output: string;
  accent: string;
}> = [
  {
    wave: 'Wave 1',
    owner: 'AI',
    what: 'Static scan — extract patterns from source code + DB case text (no browser, no LLM).',
    icon: <FileSearchOutlined />,
    output: 'semantic_layer_draft.yaml',
    accent: 'blue',
  },
  {
    wave: 'Wave 2',
    owner: 'TC',
    what: 'Dynamic probe — launch browser, walk pages, capture real DOM selectors.',
    icon: <ExperimentOutlined />,
    output: 'probe_selectors.json',
    accent: 'blue',
  },
  {
    wave: 'Wave 3',
    owner: 'AI',
    what: 'Merge — combine Wave 1 + Wave 2 into the battle-ready foundation.',
    icon: <BulbOutlined />,
    output: 'semantic_snapshot.yaml',
    accent: 'blue',
  },
  {
    wave: 'Wave 4',
    owner: 'AI',
    what: 'Case generation — bulk-generate executable cases from the snapshot.',
    icon: <RocketOutlined />,
    output: 'new_cases.json',
    accent: 'blue',
  },
  {
    wave: 'Wave 5',
    owner: 'TC',
    what: 'Execution validation — run cases, auto-heal failures, sediment CapabilityLearned.',
    icon: <CheckCircleOutlined />,
    output: 'execution_results.json',
    accent: 'blue',
  },
  {
    wave: 'Post-Wave',
    owner: 'PO',
    what: 'Coverage audit + PO sign-off — final report and project-level decision.',
    icon: <FileDoneOutlined />,
    output: 'po_signoff.json',
    accent: 'green',
  },
];

function statusLabel(status: string): string {
  switch (status) {
    case ProjectHostStatus.ACTIVE:
      return 'Active';
    case ProjectHostStatus.LONG_TERM_SEDIMENTATION:
      return 'Long-Term Sediment';
    case ProjectHostStatus.NEEDS_REMEDIATION:
      return 'Needs Remediation';
    default:
      return 'Pending';
  }
}

function statusClassName(status: string): string {
  switch (status) {
    case ProjectHostStatus.LONG_TERM_SEDIMENTATION:
      return styles.statusLongTerm;
    case ProjectHostStatus.NEEDS_REMEDIATION:
      return styles.statusRemediation;
    default:
      return styles.statusActive;
  }
}

// Map a CurrentWave label to its index in WAVE_ORDER (0-based).
// Falls back to 0 (Wave 1) when the label is missing or unknown.
function waveIdxFromLabel(label: string | undefined | null): number {
  if (!label) return 0;
  const idx = WAVE_ORDER.indexOf(label.trim());
  return idx >= 0 ? idx : 0;
}

const ProjectHostList: React.FC = () => {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [newName, setNewName] = useState('');
  const [creating, setCreating] = useState(false);

  const { data, isLoading, isFetching } = useQuery(
    ['projectHostList'],
    async () => {
      const res = await getProjectHostList();
      return (res?.Data as ProjectHostSummary[] | undefined) ?? [];
    },
    {
      keepPreviousData: true,
    },
  );

  const projects = data ?? [];

  const handleCreate = async () => {
    if (!newName.trim()) {
      message.warning('Please enter a project name');
      return;
    }
    setCreating(true);
    try {
      const res = await createProjectHost(newName.trim());
      if (res?.Tag === 1) {
        message.success('AI Native project created');
        setCreateOpen(false);
        setNewName('');
        queryClient.invalidateQueries(['projectHostList']);
        const newProject = res?.Data?.Project;
        if (newProject?.ProjectId) {
          navigate(`/project-host/${newProject.ProjectId}`);
        }
      } else {
        message.error(res?.Message || 'Failed to create project');
      }
    } catch (e: unknown) {
      const err = e as { message?: string };
      message.error(err?.message || 'Failed to create project');
    } finally {
      setCreating(false);
    }
  };

  const handleRefresh = () => {
    queryClient.invalidateQueries(['projectHostList']);
  };

  // Aggregate real stats from the projects list (drives the Idea Box).
  const agg = projects.reduce(
    (acc, p) => {
      acc.casesTotal += p.CasesTotal ?? 0;
      acc.casesGenerated += p.CasesGenerated ?? 0;
      acc.casesExecuted += p.CasesExecuted ?? 0;
      acc.longTerm += p.Status === ProjectHostStatus.LONG_TERM_SEDIMENTATION ? 1 : 0;
      acc.active += p.Status === ProjectHostStatus.ACTIVE ? 1 : 0;
      acc.needsRemediation += p.Status === ProjectHostStatus.NEEDS_REMEDIATION ? 1 : 0;
      return acc;
    },
    { casesTotal: 0, casesGenerated: 0, casesExecuted: 0, longTerm: 0, active: 0, needsRemediation: 0 },
  );

  // Coverage percentage (avoid divide-by-zero).
  const coveragePct = agg.casesTotal > 0
    ? Math.round((agg.casesGenerated / agg.casesTotal) * 100)
    : 0;

  return (
    <section id="project-host-section" className={styles.hostSection}>
      {/* Header */}
      <div className={styles.sectionHeader}>
        <h3 className={styles.sectionTitle}>
          <ThunderboltOutlined />
          AI Native Project Host
        </h3>
        <div className={styles.sectionActions}>
          <Button
            size="small"
            type="text"
            icon={<ReloadOutlined spin={isFetching} />}
            onClick={handleRefresh}
            disabled={isLoading}
          >
            Refresh
          </Button>
          <Button
            type="primary"
            size="small"
            icon={<PlusOutlined />}
            onClick={() => setCreateOpen(true)}
          >
            New Project
          </Button>
        </div>
      </div>

      {/* ──────────────────────────────────────────────────────────
       * SHOWCASE — always visible (idea-box + compare-bar + flow-grid)
       * Tells users WHAT the 6-step Wave pipeline does, even with 0 projects.
       * ────────────────────────────────────────────────────────── */}

      {/* Idea Box — real aggregate stats (or pipeline overview when empty) */}
      <div className={styles.showcaseSectionTitle}>
        <ThunderboltOutlined />
        Pipeline Overview
        <span className={styles.showcaseBadge}>6 STEPS · LIVE</span>
      </div>
      <div className={styles.ideaBox}>
        <div className={styles.ideaLine}>
          AI Native Project Host runs the{' '}
          <span className={styles.hl}>6-step Wave pipeline</span> — from static scan to PO sign-off —
          turning source code into executable, sedimented test cases.
        </div>
        <div className={styles.ideaLine}>
          <span className={styles.hl}>{projects.length}</span> project{projects.length === 1 ? '' : 's'} hosted ·{' '}
          <span className={styles.hlGreen}>{agg.active}</span> active ·{' '}
          <span className={styles.hlGreen}>{agg.longTerm}</span> long-term sediment ·{' '}
          {agg.needsRemediation > 0 ? (
            <span className={styles.hlWarn}>{agg.needsRemediation} needs remediation</span>
          ) : (
            <span className={styles.hlGreen}>0 needs remediation</span>
          )}
        </div>
        <div className={styles.ideaLine}>
          <span className={styles.hlGreen}>{agg.casesGenerated.toLocaleString()}</span> of{' '}
          <span className={styles.hl}>{agg.casesTotal.toLocaleString()}</span> cases generated
          ({coveragePct}% coverage) ·{' '}
          <span className={styles.hlGreen}>{agg.casesExecuted.toLocaleString()}</span> executed
        </div>
      </div>

      {/* Compare Bar — OLD (manual) vs NEW (Wave pipeline) */}
      <div className={styles.showcaseSectionTitle}>
        <ArrowRightOutlined />
        Transformation
        <span className={`${styles.showcaseBadge} ${styles.showcaseBadgeGreen}`}>AI NATIVE</span>
      </div>
      <div className={styles.compareBar}>
        <div className={`${styles.cbItem} ${styles.cbOld}`}>
          <div className={styles.cbLabel}>Before (Manual)</div>
          <div className={styles.cbLine}>Hand-written cases, 1 LLM call per case</div>
          <div className={styles.cbMeta}>Manual IntentHint · Slow · Hard to maintain</div>
        </div>
        <div className={styles.cbArrow}><ArrowRightOutlined /></div>
        <div className={`${styles.cbItem} ${styles.cbNew}`}>
          <div className={styles.cbLabel}>After (Wave Pipeline)</div>
          <div className={styles.cbLine}>AI-generated cases, 0 LLM calls on FastPath</div>
          <div className={styles.cbMeta}>Static + dynamic scan foundation · Self-healing</div>
        </div>
      </div>

      {/* Flow Grid — 6 Wave cards (always visible) */}
      <div className={styles.showcaseSectionTitle}>
        <RocketOutlined />
        The 6-Step Wave Pipeline
        <span className={styles.showcaseBadge}>CLICK A PROJECT BELOW TO START</span>
      </div>
      <div className={styles.showcaseFlowGrid}>
        {WAVE_SHOWCASE.map((step, i) => (
          <div
            key={step.wave}
            className={`${styles.showcaseFlowCard} ${step.wave === 'Wave 3' ? styles.showcaseFlowCardMerge : ''} ${step.wave === 'Post-Wave' ? styles.showcaseFlowCardGreen : ''}`}
          >
            {step.wave === 'Wave 3' ? <div className={styles.mergeTag}>MERGE</div> : null}
            <div className={styles.showcaseFlowNum}>STEP {i + 1}</div>
            <div className={styles.showcaseFlowTitleRow}>
              <span className={styles.showcaseFlowIcon}>{step.icon}</span>
              <span className={styles.showcaseFlowTitle}>{step.wave}</span>
            </div>
            <div className={styles.showcaseFlowOwner}>Owner: {step.owner}</div>
            <div className={styles.showcaseFlowDesc}>{step.what}</div>
            <div className={`${styles.showcaseFlowOut} ${step.wave === 'Post-Wave' ? styles.showcaseFlowOutGreen : styles.showcaseFlowOutBlue}`}>
              OUTPUT: {step.output}
            </div>
          </div>
        ))}
      </div>

      {/* ──────────────────────────────────────────────────────────
       * PROJECT LIST — real projects or empty-state CTA
       * ────────────────────────────────────────────────────────── */}
      <div className={styles.showcaseSectionTitle}>
        <InfoCircleOutlined />
        Hosted Projects
        <span className={styles.showcaseBadge}>{projects.length} TOTAL</span>
      </div>

      {isLoading ? (
        <div className={styles.loadingState}>
          <Spin />
        </div>
      ) : projects.length === 0 ? (
        <div className={styles.emptyStateShowcase}>
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="No AI Native projects yet — create your first project to run the Wave pipeline."
          >
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>
              Create your first AI Native project
            </Button>
          </Empty>
        </div>
      ) : (
        <div className={styles.cardsGrid}>
          {projects.map((p) => (
            <ProjectHostCard
              key={p.ProjectId}
              project={p}
              onViewDetail={() => navigate(`/project-host/${p.ProjectId}`)}
            />
          ))}
        </div>
      )}

      {/* Create project modal */}
      <Modal
        title="Create AI Native Project"
        open={createOpen}
        onCancel={() => {
          setCreateOpen(false);
          setNewName('');
        }}
        onOk={handleCreate}
        okText="Create"
        cancelText="Cancel"
        confirmLoading={creating}
        okButtonProps={{ disabled: !newName.trim() }}
        destroyOnClose
      >
        <div style={{ padding: '12px 0' }}>
          <div style={{ marginBottom: 6, fontWeight: 500 }}>
            <span style={{ color: '#ff4d4f' }}>*</span> Project Name
          </div>
          <Input
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="e.g., OneForma, pm-workbench"
            onPressEnter={handleCreate}
            autoFocus
          />
          <div style={{ marginTop: 8, color: '#6b7280', fontSize: 12 }}>
            Creates the project with 6 default steps (Wave 1 - Post-Wave), all in PENDING state.
          </div>
        </div>
      </Modal>
    </section>
  );
};

// ---------------------------------------------------------------------------
// Single project card — Fluent style with Wave stage chips
// ---------------------------------------------------------------------------

interface ProjectHostCardProps {
  project: ProjectHostSummary;
  onViewDetail: () => void;
}

const ProjectHostCard: React.FC<ProjectHostCardProps> = ({ project, onViewDetail }) => {
  const {
    Name,
    CurrentWave,
    OverallProgress,
    Status,
    CasesTotal,
    CasesGenerated,
    CasesExecuted,
    PassRate,
    CoverageRate,
  } = project;

  const currentWaveIdx = waveIdxFromLabel(CurrentWave);

  const cardClass = `${styles.projectCard} ${statusClassName(Status)}`;

  return (
    <div className={cardClass} onClick={onViewDetail}>
      {/* Header: name + status tag */}
      <div className={styles.cardHeader}>
        <Tooltip title={Name}>
          <span className={styles.cardName}>{Name}</span>
        </Tooltip>
        <Tag color={STATUS_TAG_COLOR[Status] || 'default'}>
          {statusLabel(Status)}
        </Tag>
      </div>

      {/* Wave stage chips — 6 mini dots showing progress through the pipeline */}
      <div className={styles.cardWaveRow}>
        <Tag color="purple" style={{ margin: 0 }}>
          {CurrentWave || 'Wave 1'}
        </Tag>
        <div style={{ display: 'flex', gap: 3, flex: 1 }}>
          {WAVE_ORDER.map((wave, i) => (
            <Tooltip key={wave} title={wave}>
              <div
                style={{
                  width: 14,
                  height: 14,
                  borderRadius: '50%',
                  background:
                    i < currentWaveIdx
                      ? '#52c41a'
                      : i === currentWaveIdx
                      ? '#00359B'
                      : '#e5e7eb',
                  border: i === currentWaveIdx ? '2px solid #e8eef8' : 'none',
                  flex: '0 0 auto',
                }}
              />
            </Tooltip>
          ))}
        </div>
        <span style={{ color: '#6b7280', fontSize: 12, fontWeight: 500 }}>
          {OverallProgress}%
        </span>
      </div>

      {/* Overall progress bar */}
      <div className={styles.cardProgress}>
        <Progress
          percent={OverallProgress}
          size="small"
          status={OverallProgress >= 100 ? 'success' : 'active'}
        />
      </div>

      {/* Metrics grid */}
      <div className={styles.cardMetrics}>
        <span>
          Cases total: <strong>{CasesTotal}</strong>
        </span>
        <span>
          Generated: <strong>{CasesGenerated}</strong>
        </span>
        <span>
          Executed: <strong>{CasesExecuted}</strong>
        </span>
        <span>
          Pass rate:{' '}
          <strong style={{ color: PassRate >= 70 ? '#52c41a' : '#faad14' }}>{PassRate}%</strong>
        </span>
        <span>
          Coverage: <strong>{CoverageRate}%</strong>
        </span>
        <span className={styles.viewDetailLink}>
          View Detail <RightOutlined style={{ fontSize: 10 }} />
        </span>
      </div>
    </div>
  );
};

export default ProjectHostList;
