/**
 * Ontology Health §6 — ontology verification metrics (meta-verification
 * visualization): element verification coverage / drift events & heal success
 * rate / permission verdict distribution. The three metrics' data foundation
 * is the P0-3-C evidence table — empty states link to backlog P0-3; drift heal
 * shows the snapshot 12/12 single-round heal with as-of.
 */
import React from 'react';
import { Card, Col, Row, Space, Statistic, Typography } from 'antd';
import { SafetyOutlined } from '@ant-design/icons';
import type { RegistryRuntimeStats } from './registryStats';
import { FAILURE_CLASSIFICATION_SNAPSHOT } from './evidenceSnapshot';
import {
  AwaitingEvidenceBox,
  AwaitingP03Badge,
  ComputableNowBadge,
  DegradedStatsNote,
  SnapshotBadge,
} from './badges';

const { Text } = Typography;

const VerificationMetricsCard: React.FC<{ stats: RegistryRuntimeStats | null }> = ({ stats }) => {
  const b = FAILURE_CLASSIFICATION_SNAPSHOT;
  return (
    <Card
      id="ontology-health-metrics"
      size="small"
      style={{ marginBottom: 16 }}
      title={
        <Space>
          <SafetyOutlined />
          <span>Ontology Verification Metrics (meta-verification)</span>
        </Space>
      }
    >
      <Row gutter={16}>
        <Col xs={24} md={8}>
          <Space size={6} wrap style={{ marginBottom: 4 }}>
            <Text strong style={{ fontSize: 13 }}>
              Element verification coverage
            </Text>
            <AwaitingP03Badge />
          </Space>
          <AwaitingEvidenceBox note="Share of elements covered by ≥1 executed case. Data foundation: the P0-3-C OntologyVerificationEvidenceEntity." />
        </Col>

        <Col xs={24} md={8}>
          <Space size={6} wrap style={{ marginBottom: 4 }}>
            <Text strong style={{ fontSize: 13 }}>
              Drift events &amp; heal success rate
            </Text>
            {stats ? (
              <ComputableNowBadge tooltip="Drift event count computed at runtime from label_drift_history" />
            ) : null}
            <SnapshotBadge asOf="healed 2026-09-18T22:09:31" />
          </Space>
          {stats ? (
            <Space size={16} wrap style={{ marginBottom: 8 }}>
              <Statistic
                title="Drift events"
                value={stats.driftEvents}
                valueStyle={{ color: '#fa8c16' }}
              />
              <Statistic
                title="Single-round heal"
                value={b.aStaleLabelHealed}
                suffix={`/ ${b.aStaleLabelHealed}`}
                valueStyle={{ color: '#52c41a' }}
              />
            </Space>
          ) : (
            <div style={{ marginBottom: 8 }}>
              <DegradedStatsNote />
            </div>
          )}
          <Text type="secondary" style={{ fontSize: 12 }}>
            12/12 = 100% single-round heal success; the continuous heal-rate history awaits P0-3-C.
          </Text>
        </Col>

        <Col xs={24} md={8}>
          <Space size={6} wrap style={{ marginBottom: 4 }}>
            <Text strong style={{ fontSize: 13 }}>
              Permission verdict distribution
            </Text>
            <AwaitingP03Badge />
          </Space>
          <AwaitingEvidenceBox note="Distribution of case-level permission verdicts over the evidence loop." />
        </Col>
      </Row>
    </Card>
  );
};

export default VerificationMetricsCard;
