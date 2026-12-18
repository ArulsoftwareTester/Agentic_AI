/**
 * Ontology Health §8 — convergence criteria (C1–C6) + conflict arbitration
 * rules. Statuses: C1/C2/C3/C6 off-track (real measured baselines), C4
 * awaiting-evidence (gray), C5 on-track (12/12 heal). This tab ships the
 * definition & display only — arbitration queue implementation belongs to
 * P0-3's own spec (placeholder empty state below).
 */
import React from 'react';
import { Card, Space, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { AimOutlined } from '@ant-design/icons';
import type { RegistryRuntimeStats } from './registryStats';
import { C1C2_BASELINE, FAILURE_CLASSIFICATION_SNAPSHOT } from './evidenceSnapshot';
import { AwaitingEvidenceBox, ConvergenceStatusBadge } from './badges';
import type { ConvergenceStatus } from './badges';

const { Text } = Typography;

interface CriterionRow {
  key: string;
  no: string;
  metric: React.ReactNode;
  target: React.ReactNode;
  current: React.ReactNode;
  status: ConvergenceStatus;
}

const ARBITRATION_RULES = [
  {
    title: 'Live-source priority',
    text: 'Census/live probe confirms the element exists while execution reports NOTFOUND → execution-side issue (waiting / selector); the ontology is NOT changed.',
  },
  {
    title: 'Dual-live agreement → auto-heal within baseline',
    text: 'Live probe AND census independently confirm the label changed on an existing baseline element (label-level fix) → auto-heal and record label_drift_history. Out-of-baseline changes (new/removed elements, structural changes) are NOT auto-written — that is a human decision.',
  },
  {
    title: 'Single source → manual arbitration queue',
    text: 'Only execution evidence (no live confirmation) or contradictory live verdicts → arbitration backlog (depends on the P0-3-C evidence table).',
  },
  {
    title: 'Every heal is rollback-able',
    text: 'Each heal carries label_drift_history + P0-3-C evidence link (case_id / as-of); wrong heals are recoverable from history.',
  },
];

const ConvergenceCard: React.FC<{ stats: RegistryRuntimeStats | null }> = ({ stats }) => {
  const b = FAILURE_CLASSIFICATION_SNAPSHOT;

  const rows: CriterionRow[] = [
    {
      key: 'c1',
      no: 'C1',
      metric: 'Step label hit rate',
      target: '≥ 95%',
      current: (
        <div>
          <Text strong style={{ fontSize: 15 }}>
            {C1C2_BASELINE.c1LabelHitRateExcludingMenuNav}%
          </Text>{' '}
          <Text type="secondary">(excl. menu/nav)</Text>
          <br />
          <Text type="secondary" style={{ fontSize: 12 }}>
            strict {C1C2_BASELINE.c1LabelHitRate}% · as-of {C1C2_BASELINE.asOf}
          </Text>
        </div>
      ),
      status: 'off-track',
    },
    {
      key: 'c2',
      no: 'C2',
      metric: 'Hallucinated element rate',
      target: '< 2%',
      current: (
        <div>
          <Text strong style={{ fontSize: 15 }}>
            {C1C2_BASELINE.c2HallucinationRateExcludingMenuNav}%
          </Text>{' '}
          <Text type="secondary">(excl. menu/nav)</Text>
          <br />
          <Text type="secondary" style={{ fontSize: 12 }}>
            strict {C1C2_BASELINE.c2HallucinationRate}% · as-of {C1C2_BASELINE.asOf}
          </Text>
        </div>
      ),
      status: 'off-track',
    },
    {
      key: 'c3',
      no: 'C3',
      metric: 'Preconditions fill rate',
      target: '≥ 80%',
      current: stats ? (
        <div>
          <Text strong style={{ fontSize: 15 }}>
            {stats.preconditionsFilled}/{stats.totalEntries}
          </Text>{' '}
          <Text type="secondary">runtime</Text>
        </div>
      ) : (
        <Text type="secondary" style={{ fontSize: 12 }}>
          spec baseline 0/120 (runtime stats unavailable)
        </Text>
      ),
      status: 'off-track',
    },
    {
      key: 'c4',
      no: 'C4',
      metric: 'Element verification coverage',
      target: '≥ 90%',
      current: (
        <Text type="secondary">awaiting P0-3-C</Text>
      ),
      status: 'awaiting-evidence',
    },
    {
      key: 'c5',
      no: 'C5',
      metric: 'Drift heal success rate',
      target: '≥ 95%',
      current: (
        <div>
          <Text strong style={{ fontSize: 15 }}>
            {b.aStaleLabelHealed}/{b.aStaleLabelHealed}
          </Text>{' '}
          <Text type="secondary">(single-round = 100%)</Text>
        </div>
      ),
      status: 'on-track',
    },
    {
      key: 'c6',
      no: 'C6',
      metric: 'Gate false-positive rejections',
      target: '0',
      current: (
        <div>
          <Text strong style={{ fontSize: 15 }}>
            {b.cGateFalseReject}
          </Text>{' '}
          <Text type="secondary">(C-class, empty root_cause)</Text>
          <br />
          <Text type="secondary" style={{ fontSize: 12 }}>
            as-of {b.asOf}
          </Text>
        </div>
      ),
      status: 'off-track',
    },
  ];

  const columns: ColumnsType<CriterionRow> = [
    { title: '#', dataIndex: 'no', key: 'no', width: 50 },
    { title: 'Metric', dataIndex: 'metric', key: 'metric' },
    { title: 'Target', dataIndex: 'target', key: 'target', width: 90 },
    { title: 'Current', dataIndex: 'current', key: 'current' },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 150,
      render: (s: ConvergenceStatus) => <ConvergenceStatusBadge status={s} />,
    },
  ];

  return (
    <Card
      id="ontology-health-convergence"
      size="small"
      style={{ marginBottom: 16 }}
      title={
        <Space>
          <AimOutlined />
          <span>Convergence Criteria &amp; Conflict Arbitration</span>
        </Space>
      }
    >
      <Table
        size="small"
        columns={columns}
        dataSource={rows}
        pagination={false}
        style={{ marginBottom: 16 }}
      />

      <Text strong style={{ display: 'block', marginBottom: 4 }}>
        Conflict arbitration rules
      </Text>
      <ol style={{ margin: '0 0 8px', paddingLeft: 20, fontSize: 13 }}>
        {ARBITRATION_RULES.map((r) => (
          <li key={r.title} style={{ marginBottom: 4 }}>
            <Text strong>{r.title}</Text> — {r.text}
          </li>
        ))}
      </ol>
      <Tag color="purple">Definition &amp; display only — implementation belongs to P0-3</Tag>

      <div style={{ marginTop: 12 }}>
        <AwaitingEvidenceBox
          backlogAnchor="ontology-health-backlog-p0-3"
          backlogLabel="P0-3"
          note="Arbitration area placeholder — explicitly NOT a queue implementation. After P0-3 lands, this area connects the real evidence flow per rules 1–4 (NOTFOUND + dual-live refutation → execution-side attribution; contradictory live sources → arbitration entries)."
        />
      </div>
    </Card>
  );
};

export default ConvergenceCard;
