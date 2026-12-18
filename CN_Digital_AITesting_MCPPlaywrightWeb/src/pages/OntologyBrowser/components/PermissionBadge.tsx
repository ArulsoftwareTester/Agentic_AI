/**
 * Permission badges for the OntologyBrowser write-permission display layer
 * (permission-matrix Phase P0). Fluent-consistent antd Tags with labels,
 * matching the OntologyBrowser/CqInventory visual language.
 *
 * - PermissionStateBadge: page capability state (matrix pages / entity rows).
 * - FlowVerdictBadge: derived flow write verdict ("n/a" renders nothing).
 * - PermissionBadgeWithEvidence: state badge + click-to-expand evidence
 *   popover (artifact path + timestamp + notes).
 */
import React from 'react';
import { Popover, Space, Tag, Typography } from 'antd';
import type { PermissionEvidence } from '@/api/ontology';
import { PAGE_STATE_META, VERDICT_META } from './permissionUtils';

const { Text } = Typography;

export const PermissionStateBadge: React.FC<{ state?: string }> = ({ state }) => {
  const meta = PAGE_STATE_META[String(state || 'unknown')] || PAGE_STATE_META.unknown;
  return (
    <Tag color={meta.color} style={{ fontSize: 11 }}>
      {meta.icon} {meta.label}
    </Tag>
  );
};

export const FlowVerdictBadge: React.FC<{ verdict?: string }> = ({ verdict }) => {
  const key = String(verdict || '');
  if (!key || key === 'n/a') return null; // n/a = no write semantics — hide per spec
  const meta = VERDICT_META[key] || VERDICT_META.unknown;
  return (
    <Tag color={meta.color} style={{ fontSize: 11 }}>
      {meta.icon} {meta.label}
    </Tag>
  );
};

const EvidenceContent: React.FC<{
  pageName?: string;
  evidence?: PermissionEvidence | null;
}> = ({ pageName, evidence }) => {
  const artifact = String(evidence?.artifact || '').trim();
  const timestamp = String(evidence?.timestamp || '').trim();
  const notes = String(evidence?.notes || '').trim();
  if (!artifact && !timestamp && !notes) {
    return (
      <div style={{ maxWidth: 320 }}>
        <Text type="secondary" style={{ fontSize: 12 }}>
          No evidence recorded yet — Phase P1 probe pending.
        </Text>
      </div>
    );
  }
  return (
    <div style={{ maxWidth: 360 }}>
      <Space direction="vertical" size={4}>
        {pageName && <Text code style={{ fontSize: 12 }}>{pageName}</Text>}
        {artifact && (
          <Text style={{ fontSize: 12 }} copyable={{ text: artifact }}>
            Artifact: <Text code style={{ fontSize: 11 }}>{artifact}</Text>
          </Text>
        )}
        {timestamp && (
          <Text style={{ fontSize: 12 }}>
            Probed at: <Text code style={{ fontSize: 11 }}>{timestamp}</Text>
          </Text>
        )}
        {notes && (
          <Text type="secondary" style={{ fontSize: 12 }}>
            Notes: {notes}
          </Text>
        )}
      </Space>
    </div>
  );
};

/** State badge wrapped in a click popover showing the probe evidence. */
export const PermissionBadgeWithEvidence: React.FC<{
  state?: string;
  evidence?: PermissionEvidence | null;
  pageName?: string;
}> = ({ state, evidence, pageName }) => (
  <Popover
    title="Probe Evidence"
    trigger="click"
    content={<EvidenceContent pageName={pageName} evidence={evidence} />}
  >
    <span style={{ cursor: 'pointer' }}>
      <PermissionStateBadge state={state} />
    </span>
  </Popover>
);
