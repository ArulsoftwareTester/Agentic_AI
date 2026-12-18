import { useState, useEffect, useRef } from 'react';
import type { FC, CSSProperties } from 'react';
import { Card, Row, Col, Statistic, Typography, Button, Tag, Alert, Space, Tooltip, Collapse, Progress } from 'antd';
import { Link } from 'react-router-dom';
import {
  CheckCircleOutlined,
  DatabaseOutlined,
  FileSearchOutlined,
  RocketOutlined,
  ReloadOutlined,
  WarningOutlined,
  FileTextOutlined,
  AimOutlined,
  StopOutlined,
} from '@ant-design/icons';
import type { PipelineRunReport, PipelineStage } from '@/components/PipelineRunReport';

const { Text } = Typography;

/** Props for the PipelineOutcomeCard. */
export interface PipelineOutcomeCardProps {
  /** The full pipeline run report (from notes/{project}/harness/pipeline_run_report.json). */
  report: PipelineRunReport;
  /** Numeric project ID (from URL ?project=123) — used to build deep links
   * to the Test Suite page filtered by this project. */
  projectId: string | null;
  /** Project name slug (e.g., "testing_coworker") — used for display + artifact links. */
  projectName: string;
  /** Last harness run ID — for the "Re-run" deep link (preserves the run
   * context for diagnostic logs). */
  harnessRunId: string | null;
}

const cardStyle: CSSProperties = {
  marginBottom: 16,
  borderRadius: 10,
  border: '1px solid #d9f7be',
  boxShadow: '0 2px 8px rgba(82, 196, 26, 0.12)',
};

const headerStyle: CSSProperties = {
  background: 'linear-gradient(90deg, #f6ffed 0%, #fff 100%)',
  borderBottom: '1px solid #d9f7be',
  padding: '12px 16px',
  borderRadius: '10px 10px 0 0',
};

const ctaButtonStyle: CSSProperties = {
  height: 64,
  display: 'flex',
  flexDirection: 'column',
  alignItems: 'center',
  justifyContent: 'center',
  gap: 4,
  padding: '8px 12px',
};

/** Extracts case-generation outcome metrics from the report.
 *
 * Pipeline stages of interest:
 *   - case_generator (stage 5): output_count = generated cases
 *   - validation (stage 6): output_count = cases that passed dry-run
 *   - import_postprocess (stage 7): output_count = cases imported to DB
 *
 * Also reads db_comparison.actual_import as the canonical DB import count
 * (cross-check against import_postprocess.output_count). */
interface OutcomeMetrics {
  generated: number;
  validated: number;
  imported: number;
  dbActualImport: number;
  droppedAtValidation: number;
  droppedAtImport: number;
  hasDiscrepancy: boolean;
  /** CQs covered by ≥1 generated case (from cq_coverage_report.json). */
  cqCovered: number;
  /** CQ cases rejected by supervision_gate (from cq_rejected_cases.json). */
  cqRejected: number;
  /** Whether CQ assurance ran (cq_quality_summary present in report). */
  hasCqData: boolean;
  /** Spec Task 8 — Entity Classification counts (4-layer standard).
   *  Source: entity_classification.json aggregated into cq_quality_summary.
   *  Degrade to 0 when the backend predates Stage 1.5. */
  businessEntities: number;
  technicalEntities: number;
  grayZone: number;
  /** Spec Task 8 — LLM 3-scheme invocation counts (Reference / Review /
   *  Feedback). Source: cq_quality_summary. Degrade to 0 when LLM
   *  augmentation is disabled or the backend predates CQ support. */
  referenceCalls: number;
  reviewCalls: number;
  feedbackCalls: number;
}

function extractMetrics(report: PipelineRunReport): OutcomeMetrics {
  const findStage = (name: string): PipelineStage | undefined =>
    report.stages.find((s) => s.stage_name === name);

  const caseGen = findStage('case_generator');
  const validation = findStage('validation');
  const importStage = findStage('import_postprocess');

  const generated = caseGen?.output_count ?? 0;
  const validated = validation?.output_count ?? 0;
  const imported = importStage?.output_count ?? 0;
  const dbActualImport = report.db_comparison?.actual_import ?? imported;

  const droppedAtValidation =
    (caseGen?.output_count ?? 0) - (validation?.output_count ?? 0);
  const droppedAtImport =
    (validation?.output_count ?? 0) - (importStage?.output_count ?? 0);

  // CQ quality summary — optional, absent when CQ assurance is disabled or
  // the backend predates CQ support. Degrades gracefully to 0.
  const cq = report.cq_quality_summary;

  return {
    generated,
    validated,
    imported,
    dbActualImport,
    droppedAtValidation: Math.max(0, droppedAtValidation),
    droppedAtImport: Math.max(0, droppedAtImport),
    hasDiscrepancy: dbActualImport !== imported,
    cqCovered: cq?.covered_cqs ?? 0,
    cqRejected: cq?.rejected_cases ?? 0,
    hasCqData: !!cq,
    // Entity classification counts — optional fields, degrade to 0 when
    // the backend predates Stage 1.5 entity_classification.
    businessEntities: cq?.business_entities ?? 0,
    technicalEntities: cq?.technical_entities ?? 0,
    grayZone: cq?.gray_zone ?? 0,
    // LLM 3-scheme invocation counts — optional fields, degrade to 0 when
    // LLM augmentation is disabled or the backend predates CQ support.
    referenceCalls: cq?.reference_calls ?? 0,
    reviewCalls: cq?.review_calls ?? 0,
    feedbackCalls: cq?.feedback_calls ?? 0,
  };
}

/** Extracted shape of the optional `cq_quality_summary` field on
 * PipelineRunReport. Lifted into a type alias so the sub-component below
 * can declare a typed prop without restating the inline shape. */
type CqQualitySummary = NonNullable<PipelineRunReport['cq_quality_summary']>;

/** Renders the CQ Quality Report Collapse panel.
 *
 * Extracted as a sub-component (instead of an inline IIFE) so we can use
 * React hooks to detect the pending → numeric transition for pass_rate /
 * answer_rate and trigger:
 *   1. A brief success Alert banner ("CQ execution results updated")
 *   2. A smooth CSS transition on each KPI card (opacity + transform)
 *
 * The Rules of Hooks forbid calling hooks inside an IIFE rendered inline in
 * the parent JSX, so the original IIFE body was lifted into this FC. The
 * existing pending / non-pending rendering logic is preserved unchanged —
 * only transition styles + the Alert are layered on top.
 *
 * Pending behavior (unchanged): pass_rate / answer_rate === "pending"
 * (pre-batch-run) renders a gray "Pending · 待 batch run" tag + a gray
 * Progress bar; once they become numeric, the colored Progress bar renders.
 */
const CqQualityReportPanel: FC<{ cq: CqQualitySummary }> = ({ cq }) => {
  // P-Fix-CqKpiUndefined: DealForce 等新项目首次打开 Console 时，后端
  // 返回的 cq_quality_summary 可能存在但 kpis/total_cqs/rejected_cqs 字段
  // 为 undefined（项目尚未运行过 pipeline，CQ 数据不完整）。直接访问
  // kpis.coverage 会抛出 TypeError: Cannot read properties of undefined
  // (reading 'coverage')，由于没有 ErrorBoundary，React 整个组件树崩溃，
  // 页面变空白。修复：对所有可选字段添加默认值。
  const kpis = cq.kpis ?? {
    coverage: 0,
    executable_rate: 0,
    pass_rate: 'pending' as const,
    answer_rate: 'pending' as const,
  };
  const cqTotal = cq.total_cqs ?? 0;
  const cqRejectedCqs = cq.rejected_cqs ?? 0;
  // Treat pass_rate / answer_rate as numeric only when not "pending".
  // Pre-batch-run they are the literal string "pending" — multiplying
  // by 100 would yield NaN, so we render a Pending tag instead.
  const isPending = (v: unknown): v is 'pending' => v === 'pending';
  const kpiEntries = [
    { key: 'coverage', label: 'Coverage / 覆盖率', value: kpis.coverage, color: '#13c2c2' },
    { key: 'executable_rate', label: 'Executable Rate / 可执行率', value: kpis.executable_rate, color: '#52c41a' },
    { key: 'pass_rate', label: 'Pass Rate / 通过率', value: kpis.pass_rate, color: '#1677ff' },
    { key: 'answer_rate', label: 'Answer Rate / 应答率', value: kpis.answer_rate, color: '#722ed1' },
  ];

  // Track each KPI's pending → numeric transition separately so:
  //   1. The success Alert description names exactly which KPI(s) just
  //      resolved (instead of always claiming both flipped — wrong when
  //      only one of them transitions, e.g. async staggered fetches).
  //   2. The scale(1.02) pulse applies only to the KPI(s) that actually
  //      changed. coverage / executable_rate were never pending and must
  //      not pulse; if only pass_rate flipped, answer_rate (still
  //      pending) must not pulse either.
  // Both checks run in the same effect call, so when both KPIs flip in
  // the same render (the common case — the batch run completes and
  // re-fetch returns both numeric values together), both flags are set
  // in the same React batch and the Alert / pulse fire together without
  // an extra render cycle.
  const [passRateJustResolved, setPassRateJustResolved] = useState(false);
  const [answerRateJustResolved, setAnswerRateJustResolved] = useState(false);
  const prevPassPendingRef = useRef<boolean | null>(null);
  const prevAnswerPendingRef = useRef<boolean | null>(null);

  useEffect(() => {
    const passPending = isPending(kpis.pass_rate);
    const answerPending = isPending(kpis.answer_rate);

    // Fire one-shot pulses on the true pending → numeric edge for each
    // KPI independently. Timers are collected so a single cleanup clears
    // both (the previous early-return skipped the ref update below,
    // leaving the ref stuck on the stale `true` value).
    const timers: ReturnType<typeof setTimeout>[] = [];
    if (prevPassPendingRef.current === true && !passPending) {
      setPassRateJustResolved(true);
      timers.push(setTimeout(() => setPassRateJustResolved(false), 2000));
    }
    if (prevAnswerPendingRef.current === true && !answerPending) {
      setAnswerRateJustResolved(true);
      timers.push(setTimeout(() => setAnswerRateJustResolved(false), 2000));
    }

    // Always sync both refs to the current pending state — no early
    // return, so the refs stay truthful for the next transition.
    prevPassPendingRef.current = passPending;
    prevAnswerPendingRef.current = answerPending;

    return () => {
      timers.forEach(clearTimeout);
    };
  }, [kpis.pass_rate, kpis.answer_rate]);

  // Build a dynamic Alert description that names only the KPI(s) that
  // actually just resolved, so the message stays accurate whether one
  // or both flipped in this render.
  const anyJustResolved = passRateJustResolved || answerRateJustResolved;
  const resolvedLabels: string[] = [];
  if (passRateJustResolved) resolvedLabels.push('通过率 / pass rate');
  if (answerRateJustResolved) resolvedLabels.push('应答率 / answer rate');
  const resolvedLabelsText = resolvedLabels.join(' 与 / and ');

  return (
    <div style={{ marginBottom: 16 }}>
      <Collapse
        size="small"
        items={[{
          key: 'cq-quality',
          label: (
            <Space size={6}>
              <AimOutlined style={{ color: '#13c2c2' }} />
              <Text strong style={{ fontSize: 13 }}>
                CQ 质量报告 / CQ Quality Report
              </Text>
              <Tag color="cyan" style={{ fontSize: 11, margin: 0 }}>
                cq_quality_report.json
              </Tag>
            </Space>
          ),
          children: (
            <div>
              <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 10 }}>
                4 core KPIs (0–100%). Source: cq_quality_report.json written by the CQ
                quality gate inside case_generator. Inventory: {cqTotal} CQs
                ({cqRejectedCqs} rejected by R1–R8).
              </Text>
              {/* One-shot banner shown for ~2s after pass_rate / answer_rate
                  transition from "pending" to numeric values. The
                  description names only the KPI(s) that actually flipped
                  in this render, so it stays accurate for both the
                  simultaneous-flip and staggered-flip cases. */}
              {anyJustResolved && (
                <Alert
                  type="success"
                  showIcon
                  banner
                  message="CQ 执行结果已更新 / CQ execution results updated"
                  description={`${resolvedLabelsText} 已从 pending 更新为实际数值。 / ${resolvedLabelsText} ${resolvedLabels.length > 1 ? 'have' : 'has'} been updated from pending to actual values.`}
                  style={{ marginBottom: 12 }}
                />
              )}
              <Row gutter={[12, 16]}>
                {kpiEntries.map((kpi) => {
                  const pending = isPending(kpi.value);
                  // Only the KPI(s) that actually just flipped pending →
                  // numeric get the scale pulse. coverage / executable_rate
                  // were never pending and never pulse; if only pass_rate
                  // flipped, answer_rate (still pending) does not pulse.
                  const kpiJustResolved =
                    kpi.key === 'pass_rate' ? passRateJustResolved :
                    kpi.key === 'answer_rate' ? answerRateJustResolved :
                    false;
                  return (
                    <Col span={12} key={kpi.key}>
                      {/* Wrapper div carries the transition styles so the
                          pending→numeric swap animates smoothly instead of
                          snapping. opacity dimming for pending KPIs,
                          transform scale for the just-resolved flash. */}
                      <div
                        style={{
                          transition: 'opacity 0.6s ease, transform 0.6s ease',
                          opacity: pending ? 0.6 : 1,
                          transform: kpiJustResolved ? 'scale(1.02)' : 'scale(1)',
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                          <Text style={{ fontSize: 12 }}>{kpi.label}</Text>
                          {pending ? (
                            <Tag color="default" style={{ fontSize: 11, margin: 0 }}>
                              Pending · 待 batch run
                            </Tag>
                          ) : (
                            <Text strong style={{ fontSize: 12, color: kpi.color }}>
                              {((kpi.value as number) * 100).toFixed(1)}%
                            </Text>
                          )}
                        </div>
                        {pending ? (
                          <Progress percent={0} strokeColor="#d9d9d9" size="small" showInfo={false} />
                        ) : (
                          <Progress
                            percent={Math.round((kpi.value as number) * 100)}
                            strokeColor={kpi.color}
                            size="small"
                          />
                        )}
                      </div>
                    </Col>
                  );
                })}
              </Row>
              {/* ── LLM 3-scheme invocation counts — Spec Task 8 ───────────
                  Reference / Review / Feedback call counts surfaced from
                  cq_quality_summary. Optional fields that degrade to 0 when
                  LLM augmentation is disabled or the backend predates CQ
                  support. Shown as 3 compact Statistic cards so users can
                  see at a glance how many LLM calls each scheme made. */}
              <div style={{ marginTop: 14, marginBottom: 6 }}>
                <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 6 }}>
                  LLM 3-scheme invocation counts / LLM 三方案调用次数：
                </Text>
                <Row gutter={8}>
                  <Col span={8}>
                    <Tooltip title="LLM Reference — gap-filling calls when CQ coverage is insufficient (cq_llm_augment.py). Reads cq_quality_summary.reference_calls; 0 when LLM augmentation is disabled.">
                      <Card size="small" style={{ textAlign: 'center', background: '#f9f0ff' }}>
                        <Statistic
                          title="Reference / 补全"
                          value={cq.reference_calls ?? 0}
                          valueStyle={{ color: '#722ed1', fontWeight: 700, fontSize: 16 }}
                        />
                        <Text type="secondary" style={{ fontSize: 10 }}>
                          cq_llm_augment
                        </Text>
                      </Card>
                    </Tooltip>
                  </Col>
                  <Col span={8}>
                    <Tooltip title="LLM Review — proposed rewrites / fixes for CQ cases flagged by the semantic auditor (cq_review_suggestions.json). Reads cq_quality_summary.review_calls; 0 when LLM augmentation is disabled.">
                      <Card size="small" style={{ textAlign: 'center', background: '#f9f0ff' }}>
                        <Statistic
                          title="Review / 审查"
                          value={cq.review_calls ?? 0}
                          valueStyle={{ color: '#722ed1', fontWeight: 700, fontSize: 16 }}
                        />
                        <Text type="secondary" style={{ fontSize: 10 }}>
                          cq_review_suggestions
                        </Text>
                      </Card>
                    </Tooltip>
                  </Col>
                  <Col span={8}>
                    <Tooltip title="LLM Feedback — proposed CQ→case re-mapping for cases that drifted from their seed CQ (cq_mapping_suggestions.json). Reads cq_quality_summary.feedback_calls; 0 when LLM augmentation is disabled.">
                      <Card size="small" style={{ textAlign: 'center', background: '#f9f0ff' }}>
                        <Statistic
                          title="Feedback / 反馈"
                          value={cq.feedback_calls ?? 0}
                          valueStyle={{ color: '#722ed1', fontWeight: 700, fontSize: 16 }}
                        />
                        <Text type="secondary" style={{ fontSize: 10 }}>
                          cq_mapping_suggestions
                        </Text>
                      </Card>
                    </Tooltip>
                  </Col>
                </Row>
              </div>
              <div style={{ marginTop: 10, fontSize: 11, color: '#8c8c8c' }}>
                Tip / 提示: expand the <Text code>case_generator</Text> row in the Stage
                Map below (click the + icon) to inspect all 8 CQ JSON output contracts.
              </div>
            </div>
          ),
        }]}
      />
    </div>
  );
};

/** PipelineOutcomeCard — shown when the pipeline reached a terminal success
 * state. Answers "the pipeline succeeded, now what?" by showing:
 *
 *   1. **Outcome metrics** (3 stats): cases generated → validated → imported to DB
 *   2. **Drop funnel** (collapsible): where cases were dropped (validation /
 *      import) — surfaces silent failures (e.g., dry_run_failed)
 *   3. **Next Actions** (3 CTAs):
 *      - "Go to Test Suite" (primary) → /suite?project={projectId}
 *      - "Inspect Artifacts" → /harness-console?project={projectId}#artifacts
 *      - "Re-run Pipeline" → triggers re-run (currently just scrolls to top)
 *
 * Design rationale:
 *   - Card is GREEN-themed to reinforce "success" + match the success Alert
 *   - CTAs are large (height=64) so they're impossible to miss
 *   - "Go to Test Suite" is the PRIMARY action — most users want to run cases
 *     after generation
 *   - Discrepancy between import_stage.output_count and db_comparison.actual_import
 *     is surfaced as a Warning — indicates DB write failures
 */
const PipelineOutcomeCard: FC<PipelineOutcomeCardProps> = ({
  report,
  projectId,
  projectName,
  harnessRunId,
}) => {
  const metrics = extractMetrics(report);

  // Build the Test Suite deep link. The /suite page reads ?project={id} from
  // the URL to pre-filter the project dropdown.
  const suiteUrl = projectId ? `/suite?project=${projectId}` : '/suite';

  return (
    <Card
      size="small"
      style={cardStyle}
      styles={{ header: headerStyle, body: { padding: 16 } }}
      title={
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <CheckCircleOutlined style={{ color: '#52c41a', fontSize: 18 }} />
          <span style={{ fontSize: 15, fontWeight: 600 }}>
            Pipeline Outcome &amp; Next Actions
          </span>
          {harnessRunId && (
            <Tag color="green" style={{ fontSize: 11, margin: 0 }}>
              run: {harnessRunId}
            </Tag>
          )}
        </div>
      }
    >
      {/* ── Outcome metrics — 5-stat funnel ────────────────────────────
          Generated → CQ Covered → CQ Rejected → Validated → Imported
          The two CQ columns surface the Competency-Question quality gate
          output (cq_coverage_report.json + cq_rejected_cases.json). When
          CQ assurance is off (cq_quality_summary absent), they read 0 and
          show a "CQ assurance off" hint so the user knows why. */}
      <div style={{ marginBottom: 16 }}>
        <Text type="secondary" style={{ fontSize: 12, marginBottom: 8, display: 'block' }}>
          Case generation funnel — what the pipeline produced / 生成漏斗：
        </Text>
        <Row gutter={12}>
          <Col flex={1}>
            <Card size="small" style={{ textAlign: 'center', background: '#f6ffed' }}>
              <Statistic
                title="Generated / 已生成"
                value={metrics.generated}
                prefix={<FileTextOutlined style={{ color: '#52c41a' }} />}
                valueStyle={{ color: '#52c41a', fontWeight: 700 }}
              />
              <Text type="secondary" style={{ fontSize: 11 }}>
                Stage 5: case_generator
              </Text>
            </Card>
          </Col>
          <Col flex={1}>
            <Tooltip
              title={
                metrics.hasCqData
                  ? 'CQs covered by ≥1 generated case (cq_coverage_report.json → covered_cqs).'
                  : 'CQ assurance did not run on this pipeline — column reads 0. Enable CQ assurance in the backend to populate.'
              }
            >
              <Card size="small" style={{ textAlign: 'center', background: '#f6ffed' }}>
                <Statistic
                  title="CQ Covered / CQ 覆盖"
                  value={metrics.cqCovered}
                  prefix={<AimOutlined style={{ color: '#13c2c2' }} />}
                  valueStyle={{ color: '#13c2c2', fontWeight: 700 }}
                />
                <Text type="secondary" style={{ fontSize: 11 }}>
                  {metrics.hasCqData ? 'cq_coverage_report.json' : 'CQ assurance off'}
                </Text>
              </Card>
            </Tooltip>
          </Col>
          <Col flex={1}>
            <Tooltip
              title={
                metrics.hasCqData
                  ? 'CQ cases rejected by the supervision gate (cq_rejected_cases.json count).'
                  : 'CQ assurance did not run on this pipeline — column reads 0.'
              }
            >
              <Card
                size="small"
                style={{
                  textAlign: 'center',
                  background: metrics.cqRejected > 0 ? '#fff7e6' : '#f6ffed',
                }}
              >
                <Statistic
                  title="CQ Rejected / CQ 驳回"
                  value={metrics.cqRejected}
                  prefix={
                    metrics.cqRejected > 0 ? (
                      <StopOutlined style={{ color: '#fa8c16' }} />
                    ) : (
                      <CheckCircleOutlined style={{ color: '#52c41a' }} />
                    )
                  }
                  valueStyle={{
                    color: metrics.cqRejected > 0 ? '#fa8c16' : '#52c41a',
                    fontWeight: 700,
                  }}
                />
                <Text type="secondary" style={{ fontSize: 11 }}>
                  {metrics.hasCqData ? 'cq_rejected_cases.json' : 'CQ assurance off'}
                </Text>
              </Card>
            </Tooltip>
          </Col>
          <Col flex={1}>
            <Card
              size="small"
              style={{
                textAlign: 'center',
                background: metrics.droppedAtValidation > 0 ? '#fffbe6' : '#f6ffed',
              }}
            >
              <Statistic
                title="Validated / 已校验"
                value={metrics.validated}
                prefix={
                  metrics.droppedAtValidation > 0 ? (
                    <WarningOutlined style={{ color: '#fa8c16' }} />
                  ) : (
                    <CheckCircleOutlined style={{ color: '#52c41a' }} />
                  )
                }
                valueStyle={{
                  color: metrics.droppedAtValidation > 0 ? '#fa8c16' : '#52c41a',
                  fontWeight: 700,
                }}
              />
              <Text type="secondary" style={{ fontSize: 11 }}>
                Stage 6: validation
                {metrics.droppedAtValidation > 0 && (
                  <span style={{ color: '#fa8c16' }}>
                    {' '}
                    (−{metrics.droppedAtValidation} dropped)
                  </span>
                )}
              </Text>
            </Card>
          </Col>
          <Col flex={1}>
            <Card
              size="small"
              style={{
                textAlign: 'center',
                background: metrics.hasDiscrepancy ? '#fff1f0' : '#f6ffed',
              }}
            >
              <Statistic
                title="Imported to DB / 已入库"
                value={metrics.dbActualImport}
                prefix={<DatabaseOutlined style={{ color: '#1677ff' }} />}
                valueStyle={{
                  color: metrics.hasDiscrepancy ? '#ff4d4f' : '#52c41a',
                  fontWeight: 700,
                }}
              />
              <Text type="secondary" style={{ fontSize: 11 }}>
                {metrics.hasDiscrepancy ? (
                  <span style={{ color: '#ff4d4f' }}>
                    DB mismatch! stage={metrics.imported} vs DB={metrics.dbActualImport}
                  </span>
                ) : (
                  'Stage 7: import_postprocess'
                )}
              </Text>
            </Card>
          </Col>
        </Row>
      </div>

      {/* ── Entity Classification stats — Spec Task 8 ────────────────────
          3-stat row showing the 4-layer classification verdict from
          entity_classification.json (Stage 1.5). Source:
          report.cq_quality_summary.{business_entities, technical_entities,
          gray_zone} — optional fields that degrade to 0 when the backend
          predates Stage 1.5. The gray-zone count is highlighted amber when
          > 3 (matches the validation warning threshold in Task 4). */}
      <div style={{ marginBottom: 16 }}>
        <Text type="secondary" style={{ fontSize: 12, marginBottom: 8, display: 'block' }}>
          Entity classification — 4-layer standard (heuristic → LLM → override → cache) / 实体分类：
        </Text>
        <Row gutter={12}>
          <Col flex={1}>
            <Tooltip
              title={
                metrics.hasCqData
                  ? 'Business entities forwarded to semantic_builder for ontology construction (entity_classification.json → business_entities).'
                  : 'CQ assurance did not run on this pipeline — column reads 0. Run the pipeline with Stage 1.5 enabled to populate.'
              }
            >
              <Card size="small" style={{ textAlign: 'center', background: '#f6ffed' }}>
                <Statistic
                  title="Business / 业务实体"
                  value={metrics.businessEntities}
                  prefix={<CheckCircleOutlined style={{ color: '#52c41a' }} />}
                  valueStyle={{ color: '#52c41a', fontWeight: 700 }}
                />
                <Text type="secondary" style={{ fontSize: 11 }}>
                  {metrics.hasCqData ? 'entity_classification.json' : 'Stage 1.5 not run'}
                </Text>
              </Card>
            </Tooltip>
          </Col>
          <Col flex={1}>
            <Tooltip
              title={
                metrics.hasCqData
                  ? 'Technical entities filtered out (e.g. TestCaseTempEntity, SiteAwareSyncLogEntity) — never enter the ontology (entity_classification.json → technical_entities).'
                  : 'CQ assurance did not run on this pipeline — column reads 0.'
              }
            >
              <Card size="small" style={{ textAlign: 'center', background: '#f5f5f5' }}>
                <Statistic
                  title="Technical / 技术实体"
                  value={metrics.technicalEntities}
                  prefix={<StopOutlined style={{ color: '#8c8c8c' }} />}
                  valueStyle={{ color: '#595959', fontWeight: 700 }}
                />
                <Text type="secondary" style={{ fontSize: 11 }}>
                  {metrics.hasCqData ? 'filtered out' : 'Stage 1.5 not run'}
                </Text>
              </Card>
            </Tooltip>
          </Col>
          <Col flex={1}>
            <Tooltip
              title={
                metrics.hasCqData
                  ? 'Gray-zone entities (heuristic inconclusive — defaulted to business when LLM is disabled). Validation emits a warning when gray_zone > 3 (entity_classification.json → gray_zone).'
                  : 'CQ assurance did not run on this pipeline — column reads 0.'
              }
            >
              <Card
                size="small"
                style={{
                  textAlign: 'center',
                  background: metrics.grayZone > 3 ? '#fff7e6' : '#f6ffed',
                }}
              >
                <Statistic
                  title="Gray Zone / 灰区"
                  value={metrics.grayZone}
                  prefix={
                    metrics.grayZone > 3 ? (
                      <WarningOutlined style={{ color: '#fa8c16' }} />
                    ) : (
                      <CheckCircleOutlined style={{ color: '#52c41a' }} />
                    )
                  }
                  valueStyle={{
                    color: metrics.grayZone > 3 ? '#fa8c16' : '#52c41a',
                    fontWeight: 700,
                  }}
                />
                <Text type="secondary" style={{ fontSize: 11 }}>
                  {metrics.hasCqData
                    ? metrics.grayZone > 3
                      ? 'warning: > 3 gray-zone'
                      : 'within tolerance'
                    : 'Stage 1.5 not run'}
                </Text>
              </Card>
            </Tooltip>
          </Col>
        </Row>
      </div>

      {/* ── CQ Quality Report — expandable detail panel ─────────────────
          Surfaces the 4 core KPIs from cq_quality_report.json
          (coverage / executable_rate / pass_rate / answer_rate) as progress
          bars. Uses the same Collapse items API as CoachOnce.tsx.

          Degradation behavior:
          - CQ assurance off (cq_quality_summary absent): render a friendly
            hint Alert instead of the Collapse, so users understand why the
            panel is missing (matches the existing discrepancy / drop-funnel
            conditional-render pattern).
          - pass_rate / answer_rate === "pending" (pre-batch-run): show a
            gray "Pending · 待 batch run" tag instead of a numeric Progress
            bar, preventing NaN from "pending" * 100.

          Expand the case_generator row in the Stage Map to see the full
          output contract for each CQ JSON artifact (the 8 cq_*.json
          entries). */}
      {metrics.hasCqData && report.cq_quality_summary ? (
        <CqQualityReportPanel cq={report.cq_quality_summary} />
      ) : (
        /* CQ assurance off — friendly hint so users understand why the
           detail panel is missing, instead of a silent gap. */
        <Alert
          type="info"
          showIcon
          icon={<AimOutlined />}
          style={{ marginBottom: 16 }}
          message="CQ 质量报告未启用 / CQ Quality Report unavailable"
          description={
            <span style={{ fontSize: 12 }}>
              本次 pipeline 运行未生成 <Text code>cq_quality_summary</Text> 字段，因此 CQ 覆盖度、
              可执行率、通过率、应答率 4 项 KPI 暂不可用。请在后端启用 CQ 质量保证后重新运行 pipeline。
              <br />
              CQ assurance did not run on this pipeline — the 4 KPIs (coverage / executable_rate /
              pass_rate / answer_rate) are unavailable. Re-run the pipeline with CQ assurance enabled.
            </span>
          }
        />
      )}

      {/* ── Discrepancy warning ─────────────────────────────────────────── */}
      {metrics.hasDiscrepancy && (
        <Alert
          type="error"
          showIcon
          icon={<WarningOutlined />}
          style={{ marginBottom: 12 }}
          message="DB import discrepancy detected"
          description={
            <span style={{ fontSize: 12 }}>
              Pipeline stage reported <Text strong>{metrics.imported}</Text> cases imported,
              but DB comparison shows <Text strong>{metrics.dbActualImport}</Text> actual
              imports. This usually means some DB writes failed silently — check the
              backend log for <Text code>case_import_report.json</Text> errors, or
              inspect the <Text code>import_postprocess</Text> stage dropped list.
            </span>
          }
        />
      )}

      {/* ── Drop funnel — surfaces silent failures ─────────────────────── */}
      {(metrics.droppedAtValidation > 0 || metrics.droppedAtImport > 0) && (
        <Alert
          type="warning"
          showIcon
          icon={<WarningOutlined />}
          style={{ marginBottom: 12 }}
          message={`${metrics.droppedAtValidation + metrics.droppedAtImport} case(s) dropped during pipeline`}
          description={
            <div style={{ fontSize: 12, lineHeight: 1.6 }}>
              {metrics.droppedAtValidation > 0 && (
                <div>
                  <Text strong>Validation stage</Text> dropped{' '}
                  <Text strong style={{ color: '#fa8c16' }}>
                    {metrics.droppedAtValidation}
                  </Text>{' '}
                  case(s) — usually due to <Text code>dry_run_failed</Text> (e.g., click
                  target not in element_registry). These cases were NOT imported to DB.
                </div>
              )}
              {metrics.droppedAtImport > 0 && (
                <div>
                  <Text strong>Import stage</Text> dropped{' '}
                  <Text strong style={{ color: '#fa8c16' }}>
                    {metrics.droppedAtImport}
                  </Text>{' '}
                  case(s) — usually due to <Text code>pre_import:dry_run_failed</Text>.
                </div>
              )}
              <div style={{ marginTop: 4 }}>
                Inspect the stage details in the Stage Navigator below (click{' '}
                <Text code>View Details</Text> on the validation/import stage) to see the
                exact drop reasons per case.
              </div>
            </div>
          }
        />
      )}

      {/* ── Next Actions — 3 large CTAs ──────────────────────────────────
          The pipeline just finished — these are the recommended next steps,
          in priority order. Each CTA has a numbered badge (1/2/3) so the
          order is explicit, and a short one-line subtitle describing what
          clicking it will do (instead of abstract labels like "Inspect
          Artifacts" the user gets a concrete "View pipeline outputs"). */}
      <div>
        <div style={{ marginBottom: 10 }}>
          <Text strong style={{ fontSize: 14 }}>
            The pipeline succeeded — here's what to do next:
          </Text>
          <div style={{ marginTop: 4, fontSize: 12, color: '#8c8c8c', lineHeight: 1.5 }}>
            {metrics.dbActualImport} test case(s) were imported to the database and are ready
            to run. Pick an action below, in the recommended order.
          </div>
        </div>
        <Row gutter={12}>
          {/* PRIMARY — Go to Test Suite to run cases */}
          <Col span={10}>
            <Link to={suiteUrl}>
              <Button
                type="primary"
                size="large"
                block
                style={{ ...ctaButtonStyle, background: 'linear-gradient(135deg, #52c41a 0%, #389e0d 100%)' }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <span
                    style={{
                      background: 'rgba(255,255,255,0.25)',
                      borderRadius: '50%',
                      width: 22,
                      height: 22,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      fontSize: 12,
                      fontWeight: 700,
                      color: '#fff',
                    }}
                  >
                    1
                  </span>
                  <RocketOutlined style={{ fontSize: 22 }} />
                </div>
                <span style={{ fontSize: 14, fontWeight: 600 }}>
                  Run the {metrics.dbActualImport} imported test cases
                </span>
                <span style={{ fontSize: 11, opacity: 0.85 }}>
                  Opens Test Suite — click any case, then "Run"
                </span>
              </Button>
            </Link>
          </Col>

          {/* SECONDARY — Inspect Artifacts */}
          <Col span={7}>
            <Link
              to={`/harness-console?project=${projectId ?? projectName}#artifacts`}
            >
              <Button size="large" block style={{ ...ctaButtonStyle, borderColor: '#1677ff' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <span
                    style={{
                      background: '#e6f4ff',
                      color: '#1677ff',
                      borderRadius: '50%',
                      width: 22,
                      height: 22,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      fontSize: 12,
                      fontWeight: 700,
                      border: '1px solid #1677ff',
                    }}
                  >
                    2
                  </span>
                  <FileSearchOutlined style={{ fontSize: 20, color: '#1677ff' }} />
                </div>
                <span style={{ fontSize: 13, fontWeight: 600, color: '#1677ff' }}>
                  View pipeline outputs
                </span>
                <span style={{ fontSize: 11, color: '#8c8c8c' }}>
                  ontology.yaml, cases.json, doc_rules
                </span>
              </Button>
            </Link>
          </Col>

          {/* TERTIARY — Re-run pipeline */}
          <Col span={7}>
            <Tooltip
              title="Scroll up to the 'Start Harness Pipeline' button to re-run with different options (e.g., --llm-augmented)"
              placement="top"
            >
              <Button
                size="large"
                block
                style={{ ...ctaButtonStyle, borderColor: '#722ed1' }}
                onClick={() => {
                  // Scroll to top so the user can see the Start button.
                  window.scrollTo({ top: 0, behavior: 'smooth' });
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <span
                    style={{
                      background: '#f9f0ff',
                      color: '#722ed1',
                      borderRadius: '50%',
                      width: 22,
                      height: 22,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      fontSize: 12,
                      fontWeight: 700,
                      border: '1px solid #722ed1',
                    }}
                  >
                    3
                  </span>
                  <ReloadOutlined style={{ fontSize: 20, color: '#722ed1' }} />
                </div>
                <span style={{ fontSize: 13, fontWeight: 600, color: '#722ed1' }}>
                  Re-run with different options
                </span>
                <span style={{ fontSize: 11, color: '#8c8c8c' }}>
                  e.g. enable AI augmentation
                </span>
              </Button>
            </Tooltip>
          </Col>
        </Row>

        {/* Help text — what each CTA does */}
        <div style={{ marginTop: 10, padding: '10px 12px', background: '#fafafa', borderRadius: 6, fontSize: 12, color: '#595959', lineHeight: 1.7 }}>
          <div>
            <Text strong style={{ fontSize: 12, color: '#389e0d' }}>① Run test cases:</Text>{' '}
            <span>
              The {metrics.dbActualImport} cases generated by this pipeline are now live in
              the database (table <Text code>TestCaseEntity</Text>). Open Test Suite to
              execute them one-by-one or as a suite — each case drives the Playwright MCP
              browser to interact with your app.
            </span>
          </div>
          <div style={{ marginTop: 6 }}>
            <Text strong style={{ fontSize: 12, color: '#1677ff' }}>② View pipeline outputs:</Text>{' '}
            <span>
              Inspect the intermediate files the harness produced —{' '}
              <Text code>ontology.yaml</Text> (entity/flow model),{' '}
              <Text code>generated_cases_v2.json</Text> (raw cases),{' '}
              <Text code>doc_rules.json</Text> (rules extracted from docs). Useful when
              debugging why a case was dropped or what the harness inferred about your
              project.
            </span>
          </div>
          <div style={{ marginTop: 6 }}>
            <Text strong style={{ fontSize: 12, color: '#722ed1' }}>③ Re-run pipeline:</Text>{' '}
            <span>
              Re-generate cases with different options — e.g. enable{' '}
              <Text code>--llm-augmented</Text> to use Azure OpenAI for richer case
              variants, or change source path / credentials and re-scan.
            </span>
          </div>
        </div>
      </div>

      {/* ── Quick links — for power users ──────────────────────────────── */}
      <div style={{ marginTop: 12, paddingTop: 10, borderTop: '1px dashed #f0f0f0' }}>
        <Text type="secondary" style={{ fontSize: 11, marginRight: 8 }}>
          Quick links:
        </Text>
        <Space size={4} wrap>
          <Link to={`/suite?project=${projectId ?? ''}`}>
            <Button type="link" size="small" style={{ padding: 0, fontSize: 12 }}>
              Test Suite
            </Button>
          </Link>
          <Text type="secondary" style={{ fontSize: 11 }}>·</Text>
          <Link to={`/library?project=${projectId ?? ''}`}>
            <Button type="link" size="small" style={{ padding: 0, fontSize: 12 }}>
              Test Case Library
            </Button>
          </Link>
          <Text type="secondary" style={{ fontSize: 11 }}>·</Text>
          <Link to={`/runpass?project=${projectId ?? ''}`}>
            <Button type="link" size="small" style={{ padding: 0, fontSize: 12 }}>
              Run Pass History
            </Button>
          </Link>
          <Text type="secondary" style={{ fontSize: 11 }}>·</Text>
          <Link to={`/problemsSummary?project=${projectId ?? ''}`}>
            <Button type="link" size="small" style={{ padding: 0, fontSize: 12 }}>
              Problem Summary
            </Button>
          </Link>
        </Space>
      </div>
    </Card>
  );
};

export default PipelineOutcomeCard;
