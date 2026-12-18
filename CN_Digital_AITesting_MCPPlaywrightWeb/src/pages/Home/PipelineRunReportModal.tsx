import { useState, useEffect, type FC, type CSSProperties } from 'react';
import { Modal, Table, Tag, Card, Spin, Empty, Typography, Row, Col, Statistic, Alert, Button, message, Space } from 'antd';
import { FileTextOutlined, CopyOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { getPipelineRunReport, readHarnessArtifact } from '@/api/projectApi';
import type {
  PipelineRunReport,
  PipelineStage,
  ActiveRepairSummary,
  SampleRepairedCase,
  TemplateAstWarningSummary,
  ManifestDuplicateWarningSummary,
  FailureClassificationSummary,
  SchemaAlignment,
} from '@/components/PipelineRunReport';

const { Title, Text } = Typography;

interface PipelineRunReportModalProps {
  visible: boolean;
  projectId: string | null;
  onClose: () => void;
}

// --- Style helpers ---
const sectionCardStyle: CSSProperties = { marginBottom: 0 };
const listStyle: CSSProperties = { margin: 0, paddingLeft: 20 };
const groupStyle: CSSProperties = { marginBottom: 12 };

/** Formats a duration in ms as "Xs" or "Xms". */
function formatDuration(ms: number | null | undefined): string {
  if (ms == null) return '-';
  if (ms >= 1000) return `${(ms / 1000).toFixed(1)}s`;
  return `${ms}ms`;
}

/** Maps a stage status to an antd Tag color. */
function statusColor(status: string): 'green' | 'orange' | 'red' | undefined {
  switch (status) {
    case 'success':
      return 'green';
    case 'partial':
      return 'orange';
    case 'failed':
      return 'red';
    default:
      return undefined;
  }
}

/** Unwraps the API response (same logic as the block). */
function unwrapReport(res: unknown): PipelineRunReport | null {
  if (!res || typeof res !== 'object') return null;
  const outer = (res as { data?: unknown }).data ?? res;
  if (!outer || typeof outer !== 'object') return null;
  if ('Data' in outer) {
    const inner = (outer as { Data?: PipelineRunReport }).Data;
    return inner ?? null;
  }
  if ('stages' in outer || 'db_comparison' in outer) {
    return outer as PipelineRunReport;
  }
  return null;
}

const PipelineRunReportModal: FC<PipelineRunReportModalProps> = ({ visible, projectId, onClose }) => {
  const [loading, setLoading] = useState(false);
  const [report, setReport] = useState<PipelineRunReport | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Phase 4 Task 4.2: Artifact drill-down state
  const [artifactModalVisible, setArtifactModalVisible] = useState(false);
  const [artifactLoading, setArtifactLoading] = useState(false);
  const [artifactContent, setArtifactContent] = useState<unknown>(null);
  const [artifactName, setArtifactName] = useState('');
  const [artifactMeta, setArtifactMeta] = useState<{ truncated?: boolean; sizeBytes?: number; contentType?: string }>({});

  /** Phase 4 Task 4.2: Click an artifact name to drill into its JSON content. */
  const handleArtifactClick = async (artifactFileName: string) => {
    if (!projectName || projectName === 'Unknown') return;
    setArtifactName(artifactFileName);
    setArtifactModalVisible(true);
    setArtifactLoading(true);
    setArtifactContent(null);
    setArtifactMeta({});
    try {
      const res = await readHarnessArtifact(projectName, artifactFileName);
      const data = (res as any)?.data ?? res;
      const inner = (data as any)?.Data ?? data;
      if (inner && typeof inner === 'object' && 'content' in inner) {
        setArtifactContent(inner.content);
        setArtifactMeta({
          truncated: inner.truncated,
          sizeBytes: inner.size_bytes,
          contentType: inner.content_type,
        });
      } else {
        setArtifactContent(inner);
      }
    } catch {
      setArtifactContent({ error: 'Failed to load artifact' });
    } finally {
      setArtifactLoading(false);
    }
  };

  useEffect(() => {
    if (!visible || !projectId) return;
    let cancelled = false;
    const fetchReport = async () => {
      setLoading(true);
      setLoadError(null);
      try {
        // Bounded fetch — the C# report endpoint takes ~5s (54KB payload);
        // 30s ceiling guarantees the spinner can never hang forever.
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 30000);
        const res = await getPipelineRunReport(projectId, { signal: controller.signal });
        clearTimeout(timeoutId);
        if (cancelled) return;
        setReport(unwrapReport(res));
      } catch {
        if (!cancelled) {
          setReport(null);
          setLoadError('Failed to load the pipeline run report (timeout or backend error). Please retry.');
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    fetchReport();
    return () => {
      cancelled = true;
    };
  }, [visible, projectId]);

  // --- Derived data ---
  const stages: PipelineStage[] = report?.stages ?? [];
  const projectName = report?.project ?? projectId ?? 'Unknown';
  const timestamp = report?.run_timestamp ?? report?.generated_at ?? '';
  const dbComparison = report?.db_comparison;
  const consistencyAudit = report?.consistency_audit;
  const activeRepairSummary: ActiveRepairSummary | undefined = report?.active_repair_summary;
  const templateAstWarnings: TemplateAstWarningSummary | undefined =
    report?.template_ast_warnings;
  const manifestDuplicateWarnings: ManifestDuplicateWarningSummary | undefined =
    report?.manifest_duplicate_warnings;
  const failureClassification: FailureClassificationSummary | undefined =
    report?.failure_classification;
  const llmFallbackStandardization = report?.llm_fallback_standardization;
  const promptChanges = report?.prompt_changes;
  const schemaAlignment: SchemaAlignment | undefined =
    consistencyAudit?.schema_alignment;
  const incrementalSkipSummary = report?.incremental_skip_summary;

  // C3: Stages skipped with non-trivial reason (e.g. runtime_census credentials_missing)
  const skippedStagesWithReason = stages.filter(
    (s) => s.status === 'skipped' && s.skipped_reason && s.skipped_reason.trim() !== '',
  );

  const successStages = stages.filter((s) => s.status === 'success');
  const partialStages = stages.filter((s) => s.status === 'partial');
  const failedStages = stages.filter((s) => s.status === 'failed');
  const notDoneStages = stages.filter((s) => s.status === 'skipped' || s.status === 'failed');
  const stagesWithDrops = stages.filter((s) => s.dropped && s.dropped.length > 0);

  const importWarning =
    dbComparison != null && dbComparison.actual_import < dbComparison.expected_import;

  // --- Table columns ---
  const columns: ColumnsType<PipelineStage> = [
    {
      title: 'Stage',
      dataIndex: 'stage_name',
      key: 'stage',
      width: 180,
    },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (status: string) => {
        const color = statusColor(status);
        return color ? <Tag color={color}>{status}</Tag> : <Tag>{status}</Tag>;
      },
    },
    {
      title: 'In',
      dataIndex: 'input_count',
      key: 'in',
      width: 60,
    },
    {
      title: 'Out',
      dataIndex: 'output_count',
      key: 'out',
      width: 60,
    },
    {
      title: 'Dropped',
      key: 'dropped',
      width: 80,
      render: (_: unknown, record: PipelineStage) => record.dropped?.length ?? 0,
    },
    {
      title: 'Duration',
      dataIndex: 'duration_ms',
      key: 'duration',
      width: 100,
      render: (ms: number) => formatDuration(ms),
    },
    {
      title: 'Skipped/Errors',
      key: 'issues',
      render: (_: unknown, record: PipelineStage) => {
        if (record.skipped_reason) return record.skipped_reason;
        if (record.errors && record.errors.length > 0) return `${record.errors.length} error(s)`;
        return '-';
      },
    },
  ];

  // --- Modal title ---
  const modalTitle = `Pipeline Run Report \u2014 ${projectName} ${timestamp}`.trim();

  return (
    <Modal
      open={visible}
      onCancel={onClose}
      footer={null}
      width="90%"
      style={{ top: 20 }}
      bodyStyle={{ maxHeight: '80vh', overflowY: 'auto' }}
      title={modalTitle}
      destroyOnClose
    >
      {loading ? (
        <div style={{ textAlign: 'center', padding: 48 }}>
          <Spin size="large" />
          <div style={{ marginTop: 12, color: '#888', fontSize: 13 }}>
            Loading pipeline run report… (backend read takes a few seconds)
          </div>
        </div>
      ) : loadError && !report ? (
        <Alert
          type="error"
          showIcon
          message="Report failed to load"
          description={
            <Space direction="vertical">
              <span>{loadError}</span>
              <Button
                size="small"
                type="primary"
                onClick={() => {
                  // Re-trigger the fetch effect by re-setting report/loading via a
                  // manual fetch — simplest reliable retry: reload effect state.
                  setLoadError(null);
                  setLoading(true);
                  const controller = new AbortController();
                  const timeoutId = setTimeout(() => controller.abort(), 30000);
                  getPipelineRunReport(projectId, { signal: controller.signal })
                    .then((res) => setReport(unwrapReport(res)))
                    .catch(() => setLoadError('Retry failed. Please close and reopen the modal.'))
                    .finally(() => {
                      clearTimeout(timeoutId);
                      setLoading(false);
                    });
                }}
              >
                Retry
              </Button>
            </Space>
          }
        />
      ) : !report ? (
        <Empty description="No pipeline run report available." />
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {/* C2: Schema drift warning banner */}
          {schemaAlignment && schemaAlignment.drift_risk === 'high' && (
            <Alert
              type="error"
              showIcon
              message="Schema drift detected"
              description={
                'intent_models.py export_json_schema() hash != intent_hint.schema.json file hash. ' +
                'Runtime C# consumers may receive stale field definitions. ' +
                'Run: python scripts/generate_schema_artifacts.py to regenerate the schema file.'
              }
            />
          )}

          {/* C3: Stage skip warnings */}
          {skippedStagesWithReason.length > 0 && (
            <Alert
              type="warning"
              showIcon
              message={`${skippedStagesWithReason.length} stage(s) skipped with non-trivial reason`}
              description={
                <ul style={{ margin: 0, paddingLeft: 20 }}>
                  {skippedStagesWithReason.map((s) => (
                    <li key={s.stage_name} style={{ marginBottom: 4 }}>
                      <Tag color="default">skipped</Tag>
                      <strong>{s.stage_name}</strong>: {s.skipped_reason}
                      {s.impact ? ` — ${s.impact}` : ''}
                    </li>
                  ))}
                </ul>
              }
            />
          )}

          {/* Section 1: What Was Done - Stage Table */}
          <Card title="1. What Was Done \u2014 Stage Table" size="small" style={sectionCardStyle}>
            <Table<PipelineStage>
              dataSource={stages}
              columns={columns}
              rowKey="stage_name"
              pagination={false}
              size="small"
              scroll={{ x: 'max-content' }}
            />
          </Card>

          {/* Section 2: What Was NOT Done */}
          <Card title="2. What Was NOT Done" size="small" style={sectionCardStyle}>
            {notDoneStages.length === 0 ? (
              <Text type="secondary">All stages completed successfully.</Text>
            ) : (
              <ul style={listStyle}>
                {notDoneStages.map((s) => (
                  <li key={s.stage_name} style={{ marginBottom: 6 }}>
                    {s.status === 'skipped' ? (
                      <Text>
                        <Tag color="default">skipped</Tag>
                        <strong>{s.stage_name}</strong>: skipped ({s.skipped_reason ?? 'N/A'})
                        {' \u2014 '}
                        {s.impact ?? 'N/A'}
                      </Text>
                    ) : (
                      <Text>
                        <Tag color="red">failed</Tag>
                        <strong>{s.stage_name}</strong>: failed
                        {' \u2014 '}
                        {s.errors?.[0]?.error ?? 'Unknown error'}
                      </Text>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Card>

          {/* Section 3: Success vs Failure */}
          <Card title="3. Success vs Failure" size="small" style={sectionCardStyle}>
            <div style={groupStyle}>
              <Title level={5} style={{ marginBottom: 6 }}>
                {'\u2705 Success'} ({successStages.length})
              </Title>
              {successStages.length === 0 ? (
                <Text type="secondary">None</Text>
              ) : (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                  {successStages.map((s) => (
                    <Tag key={s.stage_name} color="green">
                      {s.stage_name}
                    </Tag>
                  ))}
                </div>
              )}
            </div>
            <div style={groupStyle}>
              <Title level={5} style={{ marginBottom: 6 }}>
                {'\u26A0\uFE0F Partial'} ({partialStages.length})
              </Title>
              {partialStages.length === 0 ? (
                <Text type="secondary">None</Text>
              ) : (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                  {partialStages.map((s) => (
                    <Tag key={s.stage_name} color="orange">
                      {s.stage_name} (dropped: {s.dropped.length})
                    </Tag>
                  ))}
                </div>
              )}
            </div>
            <div>
              <Title level={5} style={{ marginBottom: 6 }}>
                {'\u274C Failed'} ({failedStages.length})
              </Title>
              {failedStages.length === 0 ? (
                <Text type="secondary">None</Text>
              ) : (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                  {failedStages.map((s) => (
                    <Tag key={s.stage_name} color="red">
                      {s.stage_name}
                    </Tag>
                  ))}
                </div>
              )}
            </div>
          </Card>

          {/* Section 4: Impact */}
          <Card title="4. Impact" size="small" style={sectionCardStyle}>
            {stagesWithDrops.length === 0 ? (
              <Text type="secondary">No dropped items across any stage.</Text>
            ) : (
              <ul style={listStyle}>
                {stagesWithDrops.map((s) => {
                  const first = s.dropped[0];
                  let impactDesc = '';
                  if (first && typeof first === 'object' && 'impact' in first) {
                    impactDesc = String(
                      (first as Record<string, unknown>).impact ?? s.impact ?? '',
                    );
                  } else if (typeof first === 'string') {
                    impactDesc = first;
                  } else {
                    impactDesc = s.impact ?? '';
                  }
                  const more =
                    s.dropped.length > 1 ? ` (+${s.dropped.length - 1} more)` : '';
                  return (
                    <li key={s.stage_name} style={{ marginBottom: 6 }}>
                      <Text>
                        <strong>{s.stage_name}</strong> dropped {s.dropped.length}: {impactDesc}
                        {more}
                      </Text>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>

          {/* Section 5: Expected vs Actual DB */}
          <Card title="5. Expected vs Actual DB" size="small" style={sectionCardStyle}>
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
                gap: 16,
              }}
            >
              <div>
                <Text type="secondary">Expected generated</Text>
                <Title level={4} style={{ margin: 0 }}>
                  {dbComparison?.expected_to_db ?? 0}
                </Title>
              </div>
              <div>
                <Text type="secondary">Actual DB</Text>
                <Title level={4} style={{ margin: 0 }}>
                  {dbComparison?.actual_to_db ?? 0}
                </Title>
              </div>
              <div>
                <Text type="secondary">Expected import</Text>
                <Title level={4} style={{ margin: 0 }}>
                  {dbComparison?.expected_import ?? 0}
                </Title>
              </div>
              <div>
                <Text type="secondary">Actual import</Text>
                <Title
                  level={4}
                  style={{ margin: 0, color: importWarning ? '#dc2626' : undefined }}
                >
                  {dbComparison?.actual_import ?? 0}
                </Title>
                {importWarning && (
                  <Text type="danger" style={{ fontSize: 12 }}>
                    {'\u26A0\uFE0F Import count below expected'}
                  </Text>
                )}
              </div>
            </div>
          </Card>

          {/* Section 6: Harness ↔ Executor Consistency Audit */}
          <Card title={'6. Harness \u2194 Executor Consistency Audit'} size="small" style={sectionCardStyle}>
            {!consistencyAudit ? (
              <Text type="secondary">Consistency audit not available for this report.</Text>
            ) : (
              <>
                {/* Summary tiles */}
                <Row gutter={16} style={{ marginBottom: 16 }}>
                  <Col span={4}>
                    <Statistic
                      title="Aligned"
                      value={consistencyAudit.summary.aligned || 0}
                      valueStyle={{ color: '#3f8600' }}
                    />
                  </Col>
                  <Col span={4}>
                    <Statistic
                      title="Partial"
                      value={consistencyAudit.summary.partial || 0}
                      valueStyle={{ color: '#faad14' }}
                    />
                  </Col>
                  <Col span={4}>
                    <Statistic
                      title="Aligned-Via-Alternate"
                      value={consistencyAudit.summary.aligned_via_alternate || 0}
                      valueStyle={{ color: '#1677ff' }}
                    />
                  </Col>
                  <Col span={4}>
                    <Statistic
                      title="Harness-Internal"
                      value={consistencyAudit.summary.harness_internal || 0}
                      valueStyle={{ color: '#8c8c8c' }}
                    />
                  </Col>
                  <Col span={4}>
                    <Statistic
                      title="True Gaps"
                      value={consistencyAudit.summary.generated_not_consumed || 0}
                      valueStyle={{ color: '#ff4d4f' }}
                    />
                  </Col>
                  <Col span={4}>
                    <Statistic
                      title="Consumed-Not-Generated"
                      value={consistencyAudit.summary.consumed_not_generated || 0}
                      valueStyle={{ color: '#ff4d4f' }}
                    />
                  </Col>
                </Row>

                {/* Principle banner */}
                <Alert
                  type="info"
                  message="Independence Principle"
                  description="Runtime works INDEPENDENTLY of harness (执行过程不一定先执行 harness). Aligned-via-alternate = runtime has its own source. Harness-internal = intermediate product. Only 'True Gaps' are real gaps."
                  style={{ marginBottom: 16 }}
                />

                {/* Schema drift alert */}
                {consistencyAudit.schema_alignment &&
                  consistencyAudit.schema_alignment.drift_risk !== 'low' && (
                    <Alert
                      type="warning"
                      message={`Schema Drift Risk: ${consistencyAudit.schema_alignment.drift_risk}`}
                      description={
                        consistencyAudit.schema_alignment.remediation_hint ||
                        'Pydantic schema and JSON schema file are out of sync. Run scripts/generate_schema_artifacts.py to regenerate.'
                      }
                      style={{ marginBottom: 16 }}
                    />
                  )}

                {/* Artifact table */}
                <Table
                  dataSource={consistencyAudit.artifacts || []}
                  rowKey="name"
                  size="small"
                  pagination={{ pageSize: 10 }}
                  columns={[
                    {
                      title: 'Artifact',
                      dataIndex: 'name',
                      key: 'name',
                      width: 250,
                      render: (name: string) => (
                        <Button
                          type="link"
                          size="small"
                          style={{ padding: 0, height: 'auto', fontSize: 12 }}
                          icon={<FileTextOutlined />}
                          onClick={() => handleArtifactClick(name)}
                        >
                          {name}
                        </Button>
                      ),
                    },
                    { title: 'Stage', dataIndex: 'stage', key: 'stage', width: 150 },
                    { title: 'Consumer', dataIndex: 'consumer', key: 'consumer', ellipsis: true },
                    {
                      title: 'Status',
                      dataIndex: 'status',
                      key: 'status',
                      width: 200,
                      render: (status: string) => {
                        const colors: Record<string, string> = {
                          aligned: 'green',
                          partial: 'orange',
                          'aligned-via-alternate': 'blue',
                          'harness-internal': 'default',
                          'generated-not-consumed': 'red',
                          'consumed-not-generated': 'red',
                        };
                        return <Tag color={colors[status] || 'default'}>{status}</Tag>;
                      },
                    },
                    {
                      title: 'Runtime Source',
                      dataIndex: 'runtime_source',
                      key: 'runtime_source',
                      ellipsis: true,
                      render: (src?: string) =>
                        src ? <Text type="secondary" style={{ fontSize: 12 }}>{src}</Text> : '-',
                    },
                  ]}
                />
              </>
            )}
          </Card>

          {/* Section 7: Active Repair Summary */}
          {activeRepairSummary &&
            (activeRepairSummary.total_cases_repaired > 0 ||
              activeRepairSummary.total_cases_dropped_after_repair_fail > 0) && (
              <Card title="7. Active Repair Summary" size="small" style={sectionCardStyle}>
                {/* Header: Repaired / Unrepairable / Success Rate */}
                {(() => {
                  const repaired = activeRepairSummary.total_cases_repaired;
                  const unrepairable =
                    activeRepairSummary.total_cases_dropped_after_repair_fail;
                  const rate = activeRepairSummary.repair_success_rate;
                  const ratePct = `${(rate * 100).toFixed(1)}%`;
                  const rateColor =
                    rate >= 1.0 ? '#52c41a' : rate > 0 ? '#faad14' : '#ff4d4f';
                  return (
                    <Row gutter={16} style={{ marginBottom: 16 }}>
                      <Col span={8}>
                        <Statistic
                          title="Repaired"
                          value={repaired}
                          valueStyle={{ color: '#52c41a' }}
                        />
                      </Col>
                      <Col span={8}>
                        <Statistic
                          title="Unrepairable"
                          value={unrepairable}
                          valueStyle={{ color: unrepairable > 0 ? '#ff4d4f' : undefined }}
                        />
                      </Col>
                      <Col span={8}>
                        <Statistic
                          title="Success Rate"
                          value={ratePct}
                          valueStyle={{ color: rateColor }}
                        />
                      </Col>
                    </Row>
                  );
                })()}

                {/* By-repair-action breakdown */}
                <Title level={5} style={{ marginBottom: 8 }}>
                  By Repair Action
                </Title>
                <Row gutter={16} style={{ marginBottom: 16 }}>
                  <Col span={8}>
                    <Statistic
                      title="A: Rescan Semantic Snapshot"
                      value={activeRepairSummary.by_repair_action?.A_rescan_semantic_snapshot ?? 0}
                    />
                  </Col>
                  <Col span={8}>
                    <Statistic
                      title="B: Template Branch Added"
                      value={activeRepairSummary.by_repair_action?.B_template_branch_added ?? 0}
                    />
                  </Col>
                  <Col span={8}>
                    <Statistic
                      title="C: Prompt Rewrite Rule Added"
                      value={activeRepairSummary.by_repair_action?.C_prompt_rewrite_rule_added ?? 0}
                    />
                  </Col>
                </Row>

                {/* By-pattern breakdown */}
                <Title level={5} style={{ marginBottom: 8 }}>
                  By Pattern
                </Title>
                <Row gutter={16} style={{ marginBottom: 16 }}>
                  <Col span={5}>
                    <Statistic
                      title="Positional Row"
                      value={activeRepairSummary.by_pattern?.positional_row ?? 0}
                    />
                  </Col>
                  <Col span={5}>
                    <Statistic
                      title="Positional Column"
                      value={activeRepairSummary.by_pattern?.positional_column ?? 0}
                    />
                  </Col>
                  <Col span={5}>
                    <Statistic
                      title="Positional Tab"
                      value={activeRepairSummary.by_pattern?.positional_tab ?? 0}
                    />
                  </Col>
                  <Col span={5}>
                    <Statistic
                      title="Container Ref"
                      value={activeRepairSummary.by_pattern?.container_ref ?? 0}
                    />
                  </Col>
                  <Col span={4}>
                    <Statistic
                      title="Dynamic Element"
                      value={activeRepairSummary.by_pattern?.dynamic_element ?? 0}
                    />
                  </Col>
                </Row>

                {/* Sample repaired cases table (top 5) */}
                <Title level={5} style={{ marginBottom: 8 }}>
                  Sample Repaired Cases (Top 5)
                </Title>
                <Table<SampleRepairedCase>
                  dataSource={(activeRepairSummary.sample_repaired_cases ?? []).slice(0, 5)}
                  rowKey="scenario_id"
                  size="small"
                  pagination={false}
                  columns={[
                    { title: 'Scenario ID', dataIndex: 'scenario_id', key: 'scenario_id', width: 110 },
                    { title: 'Page', dataIndex: 'page', key: 'page', width: 140 },
                    {
                      title: 'Label Before \u2192 After',
                      key: 'label_transition',
                      render: (_: unknown, record: SampleRepairedCase) => {
                        const before = record.label_before ?? '(none)';
                        const after = record.label_after ?? '(none)';
                        const rowSpec = record.row_spec ? ` [${record.row_spec}]` : '';
                        return (
                          <Text style={{ fontSize: 12 }}>
                            <Text type="secondary">{before}</Text>
                            {' \u2192 '}
                            <Text strong>{after}</Text>
                            <Text type="secondary">{rowSpec}</Text>
                          </Text>
                        );
                      },
                    },
                    {
                      title: 'Repair Actions',
                      dataIndex: 'repair_actions_taken',
                      key: 'repair_actions_taken',
                      render: (actions: string[]) =>
                        actions && actions.length > 0 ? actions.join(', ') : '-',
                    },
                  ]}
                />
              </Card>
            )}

          {/* Section 9: Template AST Audit (Check 13) */}
          {templateAstWarnings && templateAstWarnings.executors_audited > 0 && (
            <Card
              title={'9. Template AST Audit (Check 13) — Per-Executor Defects'}
              size="small"
              style={sectionCardStyle}
            >
              <Alert
                type="info"
                message="What this audit catches"
                description={
                  'AST analysis of every project executor\u2019s _SAMPLE_CODE_TEMPLATE against ' +
                  'shared_ui_helpers.py.tpl. Detects 3 classes of NameError-prone defects ' +
                  'BEFORE any case runs (millisecond-fast static analysis): ' +
                  'SHARED_HELPER_NOT_PREPENDED, UNDEFINED_REFERENCE, PLACEHOLDER_RESIDUE. ' +
                  'Root cause of runGuid=b94efd7c Step3 "name \'_resolve_value_and_column\' is not defined".'
                }
                style={{ marginBottom: 16 }}
              />

              {/* Summary tiles: Audited / Passed / Failed / Errors */}
              {(() => {
                const audited = templateAstWarnings.executors_audited ?? 0;
                const passed = templateAstWarnings.executors_passed ?? 0;
                const failed = templateAstWarnings.executors_failed ?? 0;
                const errs = templateAstWarnings.total_errors ?? 0;
                return (
                  <Row gutter={16} style={{ marginBottom: 16 }}>
                    <Col span={6}>
                      <Statistic title="Audited" value={audited} />
                    </Col>
                    <Col span={6}>
                      <Statistic
                        title="Passed"
                        value={passed}
                        valueStyle={{ color: '#52c41a' }}
                      />
                    </Col>
                    <Col span={6}>
                      <Statistic
                        title="Failed"
                        value={failed}
                        valueStyle={{ color: failed > 0 ? '#ff4d4f' : undefined }}
                      />
                    </Col>
                    <Col span={6}>
                      <Statistic
                        title="Errors"
                        value={errs}
                        valueStyle={{ color: errs > 0 ? '#ff4d4f' : '#52c41a' }}
                      />
                    </Col>
                  </Row>
                );
              })()}

              {/* By-category breakdown */}
              {templateAstWarnings.by_category &&
                Object.keys(templateAstWarnings.by_category).length > 0 && (
                  <>
                    <Title level={5} style={{ marginBottom: 8 }}>
                      By Warning Category
                    </Title>
                    <Row gutter={16} style={{ marginBottom: 16 }}>
                      {Object.entries(templateAstWarnings.by_category)
                        .sort((a, b) => b[1] - a[1])
                        .map(([cat, count]) => {
                          const isErrorCat =
                            cat === 'SHARED_HELPER_NOT_PREPENDED' ||
                            cat === 'UNDEFINED_REFERENCE' ||
                            cat === 'PLACEHOLDER_RESIDUE' ||
                            cat === 'SYNTAX_ERROR' ||
                            cat === 'LOAD_FAILED';
                          const color = count > 0 && isErrorCat ? '#ff4d4f' : undefined;
                          return (
                            <Col key={cat} span={6} style={{ marginBottom: 8 }}>
                              <Statistic
                                title={cat}
                                value={count}
                                valueStyle={color ? { color } : undefined}
                              />
                            </Col>
                          );
                        })}
                    </Row>
                  </>
                )}

              {/* By-project breakdown */}
              {templateAstWarnings.by_project &&
                Object.keys(templateAstWarnings.by_project).length > 0 && (
                  <>
                    <Title level={5} style={{ marginBottom: 8 }}>
                      By Project
                    </Title>
                    <Table
                      dataSource={Object.entries(templateAstWarnings.by_project).map(
                        ([name, counts]) => ({
                          key: name,
                          name,
                          ...counts,
                        }),
                      )}
                      size="small"
                      pagination={false}
                      columns={[
                        { title: 'Project', dataIndex: 'name', key: 'name', width: 200 },
                        {
                          title: 'Total',
                          dataIndex: 'total',
                          key: 'total',
                          width: 80,
                        },
                        {
                          title: 'Passed',
                          dataIndex: 'passed',
                          key: 'passed',
                          width: 80,
                          render: (v: number) => (
                            <Text style={{ color: '#52c41a' }}>{v}</Text>
                          ),
                        },
                        {
                          title: 'Failed',
                          dataIndex: 'failed',
                          key: 'failed',
                          width: 80,
                          render: (v: number) =>
                            v > 0 ? (
                              <Text style={{ color: '#ff4d4f' }}>{v}</Text>
                            ) : (
                              <Text type="secondary">0</Text>
                            ),
                        },
                        {
                          title: 'Errors',
                          dataIndex: 'errors',
                          key: 'errors',
                          width: 80,
                          render: (v: number) =>
                            v > 0 ? (
                              <Text style={{ color: '#ff4d4f' }}>{v}</Text>
                            ) : (
                              <Text type="secondary">0</Text>
                            ),
                        },
                      ]}
                    />
                  </>
                )}

              {/* Sample errors (top 10) */}
              {templateAstWarnings.sample_errors &&
                templateAstWarnings.sample_errors.length > 0 && (
                  <>
                    <Title level={5} style={{ marginTop: 16, marginBottom: 8 }}>
                      Sample Errors (Top {templateAstWarnings.sample_errors.length})
                    </Title>
                    <Table
                      dataSource={templateAstWarnings.sample_errors.map((e, i) => ({
                        key: i,
                        ...e,
                      }))}
                      size="small"
                      pagination={false}
                      columns={[
                        {
                          title: 'Project / Executor',
                          key: 'project_executor',
                          width: 240,
                          render: (_: unknown, record: TemplateAstWarningSummary['sample_errors'][number]) => (
                            <Text strong style={{ fontSize: 12 }}>
                              {record.project}/{record.executor}
                            </Text>
                          ),
                        },
                        {
                          title: 'Category',
                          dataIndex: 'category',
                          key: 'category',
                          width: 220,
                          render: (cat: string) => (
                            <Tag color="red">{cat}</Tag>
                          ),
                        },
                        {
                          title: 'Detail',
                          dataIndex: 'detail',
                          key: 'detail',
                          ellipsis: true,
                          render: (detail: string) => (
                            <Text type="secondary" style={{ fontSize: 12 }}>
                              {detail || '-'}
                            </Text>
                          ),
                        },
                      ]}
                    />
                  </>
                )}
            </Card>
          )}

          {/* Section 10: Manifest Duplicate Warnings (Check 14) */}
          {manifestDuplicateWarnings &&
            (manifestDuplicateWarnings.duplicates_count > 0 ||
              manifestDuplicateWarnings.baseline_established) && (
              <Card
                title={'10. Manifest Duplicate Audit (Check 14) — Anti-Proliferation Gatekeeper'}
                size="small"
                style={sectionCardStyle}
              >
                <Alert
                  type={manifestDuplicateWarnings.passed ? 'success' : 'warning'}
                  message={
                    manifestDuplicateWarnings.passed
                      ? 'Ratchet holds — no new duplicates introduced'
                      : `${manifestDuplicateWarnings.new_duplicates_count + manifestDuplicateWarnings.new_dead_code_count} new item(s) above baseline`
                  }
                  description={
                    'Ratchet pattern: existing duplicates are acknowledged tech debt (baseline). ' +
                    'NEW duplicates trigger warnings to prevent future projects from ' +
                    'introducing copy-paste helper duplication. When v9 shared-layer consolidation ' +
                    'reduces duplicates, update the baseline via ' +
                    '_init_manifest_baseline.py to ratchet down.'
                  }
                  style={{ marginBottom: 16 }}
                />

                {/* Summary tiles */}
                {(() => {
                  const dups = manifestDuplicateWarnings.duplicates_count ?? 0;
                  const dead = manifestDuplicateWarnings.dead_code_count ?? 0;
                  const newDups = manifestDuplicateWarnings.new_duplicates_count ?? 0;
                  const newDead = manifestDuplicateWarnings.new_dead_code_count ?? 0;
                  return (
                    <Row gutter={16} style={{ marginBottom: 16 }}>
                      <Col span={6}>
                        <Statistic title="Baseline Duplicates" value={dups} />
                      </Col>
                      <Col span={6}>
                        <Statistic title="Baseline Dead Code" value={dead} />
                      </Col>
                      <Col span={6}>
                        <Statistic
                          title="NEW Duplicates"
                          value={newDups}
                          valueStyle={{ color: newDups > 0 ? '#ff4d4f' : '#52c41a' }}
                        />
                      </Col>
                      <Col span={6}>
                        <Statistic
                          title="NEW Dead Code"
                          value={newDead}
                          valueStyle={{ color: newDead > 0 ? '#ff4d4f' : '#52c41a' }}
                        />
                      </Col>
                    </Row>
                  );
                })()}

                {!manifestDuplicateWarnings.baseline_established && (
                  <Alert
                    type="info"
                    message="Baseline not established"
                    description={
                      'Run scripts/semantic_harness/_99_audit/_init_manifest_baseline.py ' +
                      'to establish the current duplicates as the accepted baseline. ' +
                      'Until then, ALL duplicates are treated as new.'
                    }
                    style={{ marginBottom: 16 }}
                  />
                )}

                {/* NEW duplicates table */}
                {manifestDuplicateWarnings.new_duplicates &&
                  manifestDuplicateWarnings.new_duplicates.length > 0 && (
                    <>
                      <Title level={5} style={{ marginBottom: 8 }}>
                        NEW Duplicate Helpers ({manifestDuplicateWarnings.new_duplicates.length})
                      </Title>
                      <Table
                        dataSource={manifestDuplicateWarnings.new_duplicates.map((d, i) => ({
                          key: i,
                          ...d,
                        }))}
                        size="small"
                        pagination={false}
                        style={{ marginBottom: 16 }}
                        columns={[
                          {
                            title: 'Helper',
                            dataIndex: 'helper_name',
                            key: 'helper_name',
                            width: 240,
                            render: (v: string) => <Text strong>{v}</Text>,
                          },
                          {
                            title: 'Defined In',
                            dataIndex: 'defined_in',
                            key: 'defined_in',
                            render: (v: string[]) =>
                              v?.map((p) => (
                                <Tag key={p} color="orange">
                                  {p}
                                </Tag>
                              )),
                          },
                        ]}
                      />
                    </>
                  )}

                {/* NEW dead code table */}
                {manifestDuplicateWarnings.new_dead_code &&
                  manifestDuplicateWarnings.new_dead_code.length > 0 && (
                    <>
                      <Title level={5} style={{ marginBottom: 8 }}>
                        NEW Dead Code ({manifestDuplicateWarnings.new_dead_code.length})
                      </Title>
                      <Table
                        dataSource={manifestDuplicateWarnings.new_dead_code.map((d, i) => ({
                          key: i,
                          ...d,
                        }))}
                        size="small"
                        pagination={false}
                        columns={[
                          {
                            title: 'Helper',
                            dataIndex: 'helper_name',
                            key: 'helper_name',
                            width: 240,
                            render: (v: string) => <Text strong>{v}</Text>,
                          },
                          {
                            title: 'Detail',
                            dataIndex: 'detail',
                            key: 'detail',
                            ellipsis: true,
                          },
                        ]}
                      />
                    </>
                  )}

                {manifestDuplicateWarnings.new_duplicates_count === 0 &&
                  manifestDuplicateWarnings.new_dead_code_count === 0 && (
                    <Text type="secondary">
                      No new duplicates or dead code — ratchet holds. The existing{' '}
                      {manifestDuplicateWarnings.duplicates_count} baseline duplicates are
                      targeted for v9 shared-layer consolidation.
                    </Text>
                  )}
              </Card>
            )}

          {/* Section 11: Failure Classification + Heal Suggestions (harness fix system) */}
          {failureClassification && failureClassification.total_failures > 0 && (
            <Card
              title={'11. Failure Classification \u2014 Harness Fix System (A-E + routing_error)'}
              size="small"
              style={sectionCardStyle}
            >
              <Alert
                type="info"
                message="What this section shows"
                description={
                  'Aggregates failure_classification_report.json (produced by feedback_classifier) ' +
                  'into a per-class breakdown. Class A-E maps to fix layers: ' +
                  'A=case_desc, B=semantic, C=locator/routing, D=env/timeout, E=unknown. ' +
                  'Class 9 (routing_error, letter C) is the NEW classification added ' +
                  '2026-08-11 — it must NOT be patched at template/locator layer; the fix ' +
                  'target is nl_tools_registry.py _is_form_action. See ' +
                  'executor_routing_knowledge.py for ACTION_AMBIGUITY_ZONE + ROUTING_RULES.'
                }
                style={{ marginBottom: 16 }}
              />

              {/* Summary tiles: Total / per-class counts */}
              {(() => {
                const total = failureClassification.total_failures ?? 0;
                const byLetter = failureClassification.by_letter ?? { A: 0, B: 0, C: 0, D: 0, E: 0 };
                return (
                  <Row gutter={16} style={{ marginBottom: 16 }}>
                    <Col span={4}>
                      <Statistic title="Total Failures" value={total} />
                    </Col>
                    <Col span={4}>
                      <Statistic
                        title="A (case_desc)"
                        value={byLetter.A ?? 0}
                        valueStyle={{ color: '#fa8c16' }}
                      />
                    </Col>
                    <Col span={4}>
                      <Statistic
                        title="B (semantic)"
                        value={byLetter.B ?? 0}
                        valueStyle={{ color: '#1677ff' }}
                      />
                    </Col>
                    <Col span={4}>
                      <Statistic
                        title="C (locator/routing)"
                        value={byLetter.C ?? 0}
                        valueStyle={{ color: '#722ed1' }}
                      />
                    </Col>
                    <Col span={4}>
                      <Statistic
                        title="D (env/timeout)"
                        value={byLetter.D ?? 0}
                        valueStyle={{ color: '#52c41a' }}
                      />
                    </Col>
                    <Col span={4}>
                      <Statistic
                        title="E (unknown)"
                        value={byLetter.E ?? 0}
                        valueStyle={{ color: '#ff4d4f' }}
                      />
                    </Col>
                  </Row>
                );
              })()}

              {/* Routing error callout (when present) */}
              {(failureClassification.routing_error_count ?? 0) > 0 && (
                <Alert
                  type="error"
                  showIcon
                  style={{ marginBottom: 16 }}
                  message={`routing_error detected: ${failureClassification.routing_error_count} case(s)`}
                  description={
                    'Root cause is in nl_tools_registry.py _is_form_action — the action+target_type ' +
                    'was misrouted to the wrong executor. Do NOT patch templates/locators; that ' +
                    'would mask the routing bug. Consult executor_routing_knowledge.py ' +
                    'FIX_DECISION_TREE for the concrete fix target. These cases are queued in ' +
                    'review_queue.json with healed=false and a concrete fix suggestion in `detail`.'
                  }
                />
              )}

              {/* By-class breakdown table */}
              {failureClassification.by_class &&
                Object.keys(failureClassification.by_class).length > 0 && (
                  <>
                    <Title level={5} style={{ marginBottom: 8 }}>
                      By Classification Name
                    </Title>
                    <Table
                      dataSource={Object.entries(failureClassification.by_class).map(
                        ([name, count]) => ({ key: name, name, count }),
                      )}
                      size="small"
                      pagination={false}
                      style={{ marginBottom: 16 }}
                      columns={[
                        {
                          title: 'Classification',
                          dataIndex: 'name',
                          key: 'name',
                          render: (v: string) => {
                            const color =
                              v === 'routing_error'
                                ? 'red'
                                : v === 'button_not_found'
                                  ? 'orange'
                                  : v === 'timeout_waiting'
                                    ? 'gold'
                                    : v === 'wrong_project_routing'
                                      ? 'magenta'
                                      : v === 'page_didnt_load'
                                        ? 'volcano'
                                        : 'default';
                            return <Tag color={color}>{v}</Tag>;
                          },
                        },
                        {
                          title: 'Count',
                          dataIndex: 'count',
                          key: 'count',
                          width: 100,
                          render: (v: number) => <Text strong>{v}</Text>,
                        },
                      ]}
                    />
                  </>
                )}

              {/* By-fix-target breakdown */}
              {failureClassification.by_fix_target &&
                Object.keys(failureClassification.by_fix_target).length > 0 && (
                  <>
                    <Title level={5} style={{ marginBottom: 8 }}>
                      By Fix Target (where to apply the fix)
                    </Title>
                    <Table
                      dataSource={Object.entries(failureClassification.by_fix_target).map(
                        ([target, count]) => ({ key: target, target, count }),
                      )}
                      size="small"
                      pagination={false}
                      style={{ marginBottom: 16 }}
                      columns={[
                        {
                          title: 'Fix Target',
                          dataIndex: 'target',
                          key: 'target',
                          render: (v: string) => <Text code>{v}</Text>,
                        },
                        {
                          title: 'Count',
                          dataIndex: 'count',
                          key: 'count',
                          width: 100,
                          render: (v: number) => <Text strong>{v}</Text>,
                        },
                      ]}
                    />
                  </>
                )}

              {/* Top suggested fixes */}
              {failureClassification.top_suggested_fixes &&
                failureClassification.top_suggested_fixes.length > 0 && (
                  <>
                    <Title level={5} style={{ marginBottom: 8 }}>
                      Top Suggested Fixes
                    </Title>
                    <Table
                      dataSource={failureClassification.top_suggested_fixes.map((s, i) => ({
                        key: i,
                        ...s,
                      }))}
                      size="small"
                      pagination={{ pageSize: 5 }}
                      columns={[
                        {
                          title: 'Classification',
                          dataIndex: 'classification_name',
                          key: 'classification_name',
                          width: 180,
                          render: (v: string) => <Tag color="purple">{v}</Tag>,
                        },
                        {
                          title: 'Count',
                          dataIndex: 'count',
                          key: 'count',
                          width: 80,
                          render: (v: number) => <Text strong>{v}</Text>,
                        },
                        {
                          title: 'Suggested Action',
                          dataIndex: 'suggested_action',
                          key: 'suggested_action',
                          ellipsis: true,
                          render: (v: string) => (
                            <Text type="secondary" style={{ fontSize: 12 }}>
                              {v}
                            </Text>
                          ),
                        },
                      ]}
                    />
                  </>
                )}
            </Card>
          )}

          {/* Section 12: LLM Fallback Prompt Standardization (Task 6) */}
          {llmFallbackStandardization && llmFallbackStandardization.total_changes > 0 && (
            <Card
              title={'12. LLM Fallback Prompt Standardization \u2014 Task 6 (8-Scenario Coverage)'}
              size="small"
              style={sectionCardStyle}
            >
              <Alert
                type="info"
                showIcon
                style={{ marginBottom: 16 }}
                message="What this section shows"
                description={
                  'Steps with intent_hint.llm_fallback_eligible=True are standardized into a ' +
                  'structured format for better LLM parsing at runtime. The original vague text ' +
                  '(e.g., "Verify the dashboard looks correct") is replaced with a structured ' +
                  'prompt (e.g., "Verify [dashboard] meets: [condition]. Expected: [value]."). ' +
                  'Each change is also reported to the CapabilityGap table (GapType=8) for ' +
                  'developer visibility. Spec: llm-fallback-classifier-rule-resync Task 6.'
                }
              />

              {/* Summary tiles */}
              <Row gutter={16} style={{ marginBottom: 16 }}>
                <Col span={6}>
                  <Statistic
                    title="Total Steps"
                    value={llmFallbackStandardization.total_changes}
                  />
                </Col>
                <Col span={6}>
                  <Statistic
                    title="Changed"
                    value={llmFallbackStandardization.changed_prompts}
                    valueStyle={{ color: '#1677ff' }}
                  />
                </Col>
                <Col span={6}>
                  <Statistic
                    title="Unchanged"
                    value={llmFallbackStandardization.unchanged_prompts}
                    valueStyle={{ color: '#8c8c8c' }}
                  />
                </Col>
                <Col span={6}>
                  <Statistic
                    title="Scenarios Covered"
                    value={Object.keys(llmFallbackStandardization.reason_counts || {}).length}
                    valueStyle={{ color: '#52c41a' }}
                    suffix="/ 8"
                  />
                </Col>
              </Row>

              {/* Reason distribution */}
              {llmFallbackStandardization.reason_counts &&
                Object.keys(llmFallbackStandardization.reason_counts).length > 0 && (
                  <div style={{ marginBottom: 16 }}>
                    <Text strong>Reason Distribution:</Text>
                    <div style={{ marginTop: 8 }}>
                      <Space wrap>
                        {Object.entries(llmFallbackStandardization.reason_counts).map(
                          ([reason, count]) => (
                            <Tag key={reason} color="blue">
                              {reason}: {count}
                            </Tag>
                          ),
                        )}
                      </Space>
                    </div>
                  </div>
                )}

              {/* Per-step change table */}
              {promptChanges && promptChanges.length > 0 && (
                <Table
                  size="small"
                  pagination={{ pageSize: 10 }}
                  dataSource={promptChanges.map((c, i) => ({ ...c, key: i }))}
                  columns={[
                    {
                      title: 'Case',
                      dataIndex: 'case_name',
                      key: 'case_name',
                      width: 200,
                      ellipsis: true,
                    },
                    {
                      title: 'Step',
                      dataIndex: 'step_no',
                      key: 'step_no',
                      width: 60,
                    },
                    {
                      title: 'Reason',
                      dataIndex: 'reason',
                      key: 'reason',
                      width: 180,
                      render: (reason: string) => (
                        <Tag color="purple">{reason}</Tag>
                      ),
                    },
                    {
                      title: 'Original Action',
                      dataIndex: 'original_action',
                      key: 'original_action',
                      ellipsis: true,
                      render: (text: string) => (
                        <Text type="secondary" style={{ fontSize: 12 }}>
                          {text}
                        </Text>
                      ),
                    },
                    {
                      title: 'Standardized Action',
                      dataIndex: 'standardized_action',
                      key: 'standardized_action',
                      ellipsis: true,
                      render: (text: string, record: { changed: boolean }) =>
                        record.changed ? (
                          <Text style={{ fontSize: 12, color: '#1677ff' }}>{text}</Text>
                        ) : (
                          <Text type="secondary" style={{ fontSize: 12 }}>
                            (unchanged)
                          </Text>
                        ),
                    },
                    {
                      title: 'Changed',
                      dataIndex: 'changed',
                      key: 'changed',
                      width: 80,
                      render: (changed: boolean) =>
                        changed ? (
                          <Tag color="green">Yes</Tag>
                        ) : (
                          <Tag color="default">No</Tag>
                        ),
                    },
                  ]}
                />
              )}
            </Card>
          )}

          {/* Section 13: Incremental Skip Summary (Task 15.6) */}
          {incrementalSkipSummary && incrementalSkipSummary.total_cases > 0 && (
            <Card
              title={'13. Incremental Skip Summary \u2014 Task 15.6 (StaleOnly Filter)'}
              size="small"
              style={sectionCardStyle}
            >
              <Alert
                type="info"
                showIcon
                style={{ marginBottom: 16 }}
                message="What this section shows"
                description={
                  'When the harness is invoked with StaleOnly=true (or any filter that ' +
                  'causes cases to be skipped as "fresh"), this section reports how many ' +
                  'cases were skipped (already up to date) vs standardized (stale / never ' +
                  'harnessed). Fresh cases have BaseModifyTime <= IntentHintObtainedAt — ' +
                  'they were not modified since the last harness run, so re-standardizing ' +
                  'them would be redundant. Stale cases were either edited after the last ' +
                  'run or never harnessed. Use this to verify incremental runs only touch ' +
                  'the cases that actually need re-standardization.'
                }
              />

              {/* Summary tiles: Total / Skipped Fresh / Standardized Stale */}
              <Row gutter={16} style={{ marginBottom: 16 }}>
                <Col span={8}>
                  <Statistic
                    title="Total Cases in Suite"
                    value={incrementalSkipSummary.total_cases}
                  />
                </Col>
                <Col span={8}>
                  <Statistic
                    title="Skipped (Fresh)"
                    value={incrementalSkipSummary.skipped_fresh}
                    valueStyle={{
                      color: incrementalSkipSummary.skipped_fresh > 0 ? '#faad14' : undefined,
                    }}
                    suffix={
                      incrementalSkipSummary.total_cases > 0
                        ? ` (${(
                            (incrementalSkipSummary.skipped_fresh /
                              incrementalSkipSummary.total_cases) *
                            100
                          ).toFixed(0)}%)`
                        : ''
                    }
                  />
                </Col>
                <Col span={8}>
                  <Statistic
                    title="Standardized (Stale)"
                    value={incrementalSkipSummary.standardized_stale}
                    valueStyle={{ color: '#52c41a' }}
                    suffix={
                      incrementalSkipSummary.total_cases > 0
                        ? ` (${(
                            (incrementalSkipSummary.standardized_stale /
                              incrementalSkipSummary.total_cases) *
                            100
                          ).toFixed(0)}%)`
                        : ''
                    }
                  />
                </Col>
              </Row>

              {/* Metadata: strategy + evaluation timestamp */}
              {(incrementalSkipSummary.strategy || incrementalSkipSummary.evaluated_at) && (
                <div style={{ marginBottom: 8 }}>
                  {incrementalSkipSummary.strategy && (
                    <Tag color="blue" style={{ marginBottom: 4 }}>
                      Strategy: {incrementalSkipSummary.strategy}
                    </Tag>
                  )}
                  {incrementalSkipSummary.evaluated_at && (
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      Evaluated at: {incrementalSkipSummary.evaluated_at}
                    </Text>
                  )}
                </div>
              )}

              {/* Health verdict */}
              {incrementalSkipSummary.standardized_stale === 0 &&
                incrementalSkipSummary.skipped_fresh > 0 && (
                  <Alert
                    type="success"
                    showIcon
                    message="All cases fresh — no standardization needed"
                    description={
                      'Every case in this suite has BaseModifyTime <= IntentHintObtainedAt, ' +
                      'meaning none were edited since the last harness run. The StaleOnly ' +
                      'filter correctly skipped all of them. If you expected cases to be ' +
                      're-standardized, verify the cases were actually modified (check ' +
                      'BaseModifyTime in the DB) or run without StaleOnly to force ' +
                      're-standardization.'
                    }
                  />
                )}
              {incrementalSkipSummary.standardized_stale > 0 &&
                incrementalSkipSummary.skipped_fresh === 0 && (
                  <Alert
                    type="warning"
                    showIcon
                    message="All cases stale — consider full re-harness"
                    description={
                      'Every case in this suite was either edited after the last harness ' +
                      'run or never harnessed. While StaleOnly correctly standardized all ' +
                      'of them, the absence of any fresh case suggests the suite has not ' +
                      'been harnessed recently. Consider running a full Harness Suite ' +
                      '(without StaleOnly) to establish a fresh baseline.'
                    }
                  />
                )}
            </Card>
          )}
        </div>
      )}

      {/* Phase 4 Task 4.2: Artifact drill-down modal */}
      <Modal
        open={artifactModalVisible}
        onCancel={() => setArtifactModalVisible(false)}
        footer={null}
        width="80%"
        style={{ top: 40 }}
        bodyStyle={{ maxHeight: '70vh', overflowY: 'auto' }}
        title={
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <FileTextOutlined />
            <span>{artifactName}</span>
            {artifactMeta.sizeBytes != null && (
              <Tag style={{ marginLeft: 8 }}>
                {(artifactMeta.sizeBytes / 1024).toFixed(1)} KB
              </Tag>
            )}
            {artifactMeta.truncated && (
              <Tag color="orange">truncated</Tag>
            )}
            <Button
              size="small"
              icon={<CopyOutlined />}
              onClick={() => {
                navigator.clipboard.writeText(JSON.stringify(artifactContent, null, 2));
                message.success('Copied to clipboard');
              }}
            >
              Copy
            </Button>
          </div>
        }
        destroyOnClose
      >
        {artifactLoading ? (
          <div style={{ textAlign: 'center', padding: 48 }}>
            <Spin size="large" />
          </div>
        ) : (
          <pre
            style={{
              background: '#f5f5f5',
              padding: 16,
              borderRadius: 8,
              fontSize: 12,
              lineHeight: 1.5,
              overflow: 'auto',
              maxHeight: '60vh',
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-word',
            }}
          >
            {typeof artifactContent === 'string'
              ? artifactContent
              : JSON.stringify(artifactContent, null, 2)}
          </pre>
        )}
        {artifactMeta.truncated && (
          <Alert
            type="warning"
            message="Content truncated"
            description={`File is ${(artifactMeta.sizeBytes || 0 / 1024).toFixed(1)} KB — showing first 50 KB. Use the Copy button to copy the truncated content, or read the full file from disk.`}
            style={{ marginTop: 12 }}
          />
        )}
      </Modal>
    </Modal>
  );
};

export default PipelineRunReportModal;
