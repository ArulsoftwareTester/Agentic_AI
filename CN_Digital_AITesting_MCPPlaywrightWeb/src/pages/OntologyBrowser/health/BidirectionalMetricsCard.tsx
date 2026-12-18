/**
 * Ontology Health §7 — bidirectional enablement metrics (ontology ↔ LLM).
 * Forward (LLM→ontology): inference acceptance [Awaiting P0-3], auto-discovered
 * element share [Computable now — runtime dom_source/source share].
 * Reverse (ontology→LLM): label hit rate [Computable now — C1C2_BASELINE],
 * hallucinated element rate [Computable now], output interception rate
 * [Awaiting P1-5], frozen-token escapes [Snapshot 9].
 * Every metric carries a computability badge; NO invented numbers.
 */
import React from 'react';
import { Card, Col, Row, Space, Statistic, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { SwapOutlined } from '@ant-design/icons';
import type { RegistryRuntimeStats } from './registryStats';
import {
  C1C2_BASELINE,
  FAILURE_CLASSIFICATION_SNAPSHOT,
  FROZEN_TIMESTAMP_ESCAPES,
} from './evidenceSnapshot';
import type { HallucinatedLabel } from './evidenceSnapshot';
import {
  AwaitingEvidenceBox,
  AwaitingP03Badge,
  AwaitingP15Badge,
  ComputableNowBadge,
  DegradedStatsNote,
  SnapshotBadge,
} from './badges';

const { Text } = Typography;

const MetricBox: React.FC<{ title: React.ReactNode; badge: React.ReactNode; children: React.ReactNode }> = ({
  title,
  badge,
  children,
}) => (
  <div style={{ border: '1px solid #f0f0f0', borderRadius: 8, padding: '10px 12px', height: '100%' }}>
    <Space size={6} wrap align="start">
      <Text strong style={{ fontSize: 13 }}>
        {title}
      </Text>
      {badge}
    </Space>
    <div style={{ marginTop: 6 }}>{children}</div>
  </div>
);

const hallucinatedColumns: ColumnsType<HallucinatedLabel> = [
  { title: 'Page', dataIndex: 'page', width: 180, render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text> },
  { title: 'Label', dataIndex: 'label', render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text> },
  { title: 'Target type', dataIndex: 'targetType', width: 110 },
  { title: 'Steps', dataIndex: 'count', width: 80 },
];

const BidirectionalMetricsCard: React.FC<{ stats: RegistryRuntimeStats | null }> = ({ stats }) => {
  const b = FAILURE_CLASSIFICATION_SNAPSHOT;
  const topMisses = C1C2_BASELINE.hallucinatedLabels.slice(0, 5);

  return (
    <Card
      id="ontology-health-bidirectional"
      size="small"
      style={{ marginBottom: 16 }}
      title={
        <Space>
          <SwapOutlined />
          <span>Bidirectional Enablement Metrics (Ontology ↔ LLM)</span>
        </Space>
      }
    >
      <Text strong style={{ display: 'block', marginBottom: 8 }}>
        Forward · LLM → Ontology (lowers build cost)
      </Text>
      <Row gutter={16} style={{ marginBottom: 12 }}>
        <Col xs={24} md={12}>
          <MetricBox
            title="Inference acceptance rate"
            badge={<AwaitingP03Badge />}
          >
            <AwaitingEvidenceBox
              backlogLabel="P0-3"
              note="Share of ontology infer output retained in the final ontology — no infer-vs-final diff is recorded today."
            />
          </MetricBox>
        </Col>
        <Col xs={24} md={12}>
          <MetricBox
            title="Auto-discovered element share"
            badge={
              stats?.autoDiscovery ? (
                <ComputableNowBadge tooltip={`Computed at runtime from registry field "${stats.autoDiscovery.fieldUsed}"`} />
              ) : (
                <AwaitingP03Badge />
              )
            }
          >
            {stats ? (
              stats.autoDiscovery ? (
                <div>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    Provenance field: <Text code>{stats.autoDiscovery.fieldUsed}</Text> ·
                    runtime computed
                  </Text>
                  <div style={{ marginTop: 4 }}>
                    {stats.autoDiscovery.distribution.map((d) => (
                      <div key={d.key} style={{ marginBottom: 2 }}>
                        <Tag color="blue" style={{ fontSize: 11 }}>
                          {d.key}
                        </Tag>
                        <Text style={{ fontSize: 12 }}>
                          {d.count} ({d.sharePct.toFixed(1)}%)
                        </Text>
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <Text type="secondary" style={{ fontSize: 12 }}>
                  No dom_source/source provenance values in this registry — cannot separate
                  auto-collected from manually curated.
                </Text>
              )
            ) : (
              <DegradedStatsNote />
            )}
          </MetricBox>
        </Col>
      </Row>

      <Text strong style={{ display: 'block', marginBottom: 8 }}>
        Reverse · Ontology → LLM (constrains output)
      </Text>
      <Row gutter={16}>
        <Col xs={24} md={12}>
          <MetricBox
            title="Step label hit rate"
            badge={
              <ComputableNowBadge tooltip="C1C2_BASELINE — generated_cases_v2.json × element_registry.json, computed 2026-09-19" />
            }
          >
            <Row gutter={16}>
              <Col span={12}>
                <Statistic
                  title="Excl. menu/nav"
                  value={C1C2_BASELINE.c1LabelHitRateExcludingMenuNav}
                  precision={2}
                  suffix="%"
                  valueStyle={{ color: '#fa541c' }}
                />
              </Col>
              <Col span={12}>
                <Statistic
                  title="Strict (incl. menu/nav)"
                  value={C1C2_BASELINE.c1LabelHitRate}
                  precision={2}
                  suffix="%"
                />
              </Col>
            </Row>
            <Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 4 }}>
              Denominator: {C1C2_BASELINE.stepsWithTargetLabel}/{C1C2_BASELINE.stepsAnalyzed}{' '}
              steps carry a target label · as-of {C1C2_BASELINE.asOf}
            </Text>
            <Text type="secondary" style={{ fontSize: 11, display: 'block' }}>
              Methodology: {C1C2_BASELINE.methodology}
            </Text>
          </MetricBox>
        </Col>

        <Col xs={24} md={12}>
          <MetricBox
            title="Hallucinated element rate"
            badge={<ComputableNowBadge tooltip="C2 — same baseline computation as C1" />}
          >
            <Row gutter={16}>
              <Col span={12}>
                <Statistic
                  title="Excl. menu/nav"
                  value={C1C2_BASELINE.c2HallucinationRateExcludingMenuNav}
                  precision={2}
                  suffix="%"
                  valueStyle={{ color: '#cf1322' }}
                />
              </Col>
              <Col span={12}>
                <Statistic
                  title="Strict"
                  value={C1C2_BASELINE.c2HallucinationRate}
                  precision={2}
                  suffix="%"
                />
              </Col>
            </Row>
            <Table
              size="small"
              columns={hallucinatedColumns}
              dataSource={topMisses}
              pagination={false}
              rowKey={(r) => `${r.page}-${r.label}`}
              style={{ marginTop: 8 }}
            />
            <Text type="secondary" style={{ fontSize: 11, display: 'block' }}>
              Top 5 of {C1C2_BASELINE.hallucinatedLabels.length} snapshot pairs (covers 121 of 144
              element misses excl. menu/nav). 'Quote Win/Loss Analyzer' (10 steps) is the same miss
              the gate mis-judged as a contradiction — the lower bound of the C-class 22.
            </Text>
          </MetricBox>
        </Col>

        <Col xs={24} md={12} style={{ marginTop: 12 }}>
          <MetricBox
            title="Output interception rate"
            badge={<AwaitingP15Badge />}
          >
            <AwaitingEvidenceBox
              backlogAnchor="ontology-health-backlog-p1-5"
              backlogLabel="P1-5"
              note="Interception data exists only after P1-5 hard validation starts intercepting LLM output."
            />
          </MetricBox>
        </Col>

        <Col xs={24} md={12} style={{ marginTop: 12 }}>
          <MetricBox
            title="Frozen-token escapes"
            badge={<SnapshotBadge asOf={b.asOf} />}
          >
            <Statistic
              title="Escapes into executed batch"
              value={FROZEN_TIMESTAMP_ESCAPES}
              valueStyle={{ color: '#fa8c16' }}
            />
            <Text type="secondary" style={{ fontSize: 12, display: 'block' }}>
              Target 0 after P-Fix-FrozenTimestampVerify; the next full rerun validates the escape
              count.
            </Text>
          </MetricBox>
        </Col>
      </Row>
    </Card>
  );
};

export default BidirectionalMetricsCard;
