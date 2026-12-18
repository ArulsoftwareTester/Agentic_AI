/**
 * Ontology Health — shared badge & empty-state primitives.
 *
 * Visual language reused from PermissionHealthCard / PermissionBadge:
 * Fluent-consistent antd Tags with concise English labels.
 * Every metric in the Health tab carries a computability badge:
 *   green  Computable now  — computed from real data available today
 *   orange Awaiting P0-3   — data foundation is the P0-3-C evidence table
 *   orange Awaiting P1-5   — goes live with P1-5 hard validation
 *   blue   Snapshot        — frozen session-snapshot constant + as-of stamp
 */
import React from 'react';
import { Space, Tag, Tooltip, Typography } from 'antd';
import type { ReactNode } from 'react';

const { Text } = Typography;

/** Green — the metric is computed from real data available today. */
export const ComputableNowBadge: React.FC<{ tooltip?: string }> = ({ tooltip }) => {
  const tag = <Tag color="green">Computable now</Tag>;
  return tooltip ? <Tooltip title={tooltip}>{tag}</Tooltip> : tag;
};

/** Orange — the metric's data foundation is the P0-3-C evidence table. */
export const AwaitingP03Badge: React.FC = () => (
  <Tooltip title="Data foundation is the P0-3-C ontology verification evidence table — see backlog P0-3.">
    <Tag color="orange">Awaiting P0-3</Tag>
  </Tooltip>
);

/** Orange — the metric goes live when P1-5 hard validation intercepts LLM output. */
export const AwaitingP15Badge: React.FC = () => (
  <Tooltip title="Goes live when P1-5 LLM output hard validation starts intercepting defects — see backlog P1-5.">
    <Tag color="orange">Awaiting P1-5</Tag>
  </Tooltip>
);

/** Blue — frozen session-snapshot constant with an explicit as-of stamp. */
export const SnapshotBadge: React.FC<{ asOf?: string }> = ({ asOf }) => (
  <Tag color="blue">Snapshot{asOf ? ` · ${asOf}` : ''}</Tag>
);

/** Purple — every backlog item is only chartered here; each lands via its own spec. */
export const FutureSpecBadge: React.FC = () => (
  <Tag color="purple">Future independent spec</Tag>
);

/** Convergence status badge for the C1–C6 table. */
export type ConvergenceStatus = 'on-track' | 'off-track' | 'awaiting-evidence';

const CONVERGENCE_META: Record<ConvergenceStatus, { color: string; label: string }> = {
  'on-track': { color: 'green', label: 'On track' },
  'off-track': { color: 'red', label: 'Off track' },
  'awaiting-evidence': { color: 'default', label: 'Awaiting evidence' },
};

export const ConvergenceStatusBadge: React.FC<{ status: ConvergenceStatus }> = ({ status }) => {
  const meta = CONVERGENCE_META[status];
  return <Tag color={meta.color}>{meta.label}</Tag>;
};

/** Dashed empty-state box shown wherever a metric awaits the P0-3 evidence table. */
export const AwaitingEvidenceBox: React.FC<{
  note?: ReactNode;
  backlogAnchor?: string;
  backlogLabel?: string;
}> = ({ note, backlogAnchor = 'ontology-health-backlog', backlogLabel = 'P0-3' }) => (
  <div
    style={{
      border: '1px dashed #d9d9d9',
      borderRadius: 8,
      padding: '10px 14px',
      background: '#fafafa',
    }}
  >
    <Space direction="vertical" size={2}>
      <Text type="secondary">Awaiting P0-3 evidence table</Text>
      {note ? (
        <Text type="secondary" style={{ fontSize: 12 }}>
          {note}
        </Text>
      ) : null}
      <a href={`#${backlogAnchor}`} style={{ fontSize: 12 }}>
        See backlog {backlogLabel} →
      </a>
    </Space>
  </div>
);

/** Degraded note shown in place of runtime stats when the registry fetch failed/empty. */
export const DegradedStatsNote: React.FC = () => (
  <Text type="secondary" style={{ fontSize: 12 }}>
    Runtime registry stats unavailable — snapshot evidence still applies.
  </Text>
);
