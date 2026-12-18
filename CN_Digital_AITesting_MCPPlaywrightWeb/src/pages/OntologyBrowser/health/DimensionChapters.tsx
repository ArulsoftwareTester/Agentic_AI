/**
 * Ontology Health §3 — the six-dimension reflection chapters (THE core body).
 * One card per dimension of the user's AI-ontology framework; each renders
 * "Current mechanism / Measured evidence / Gap conclusion" lifted from
 * spec.md's evidence table. Registry statistics are
 * woven in at runtime; failure-class / identity-degradation evidence comes
 * from ./evidenceSnapshot.ts with as-of stamps.
 */
import React from 'react';
import { Card, Col, Row, Space, Statistic, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  ApartmentOutlined,
  BulbOutlined,
  ClusterOutlined,
  PartitionOutlined,
  StopOutlined,
  SwapOutlined,
} from '@ant-design/icons';
import type { RegistryRuntimeStats, ShareItem } from './registryStats';
import {
  C1C2_BASELINE,
  FAILURE_CLASSIFICATION_SNAPSHOT,
  FROZEN_TIMESTAMP_ESCAPES,
  IDENTITY_DEGRADATION_EXAMPLES,
} from './evidenceSnapshot';
import type { IdentityDegradationExample } from './evidenceSnapshot';
import { DegradedStatsNote, SnapshotBadge } from './badges';

const { Text } = Typography;

const pct = (v: number) => `${v.toFixed(1)}%`;

// ─── Small building blocks ─────────────────────────────────────────────────

const BlockLabel: React.FC<{ text: string }> = ({ text }) => (
  <Text strong type="secondary" style={{ fontSize: 12, display: 'block' }}>
    {text}
  </Text>
);

const Chapter: React.FC<{
  id: string;
  icon: React.ReactNode;
  title: string;
  mechanism: React.ReactNode;
  evidence: React.ReactNode;
  gap: React.ReactNode;
}> = ({ id, icon, title, mechanism, evidence, gap }) => (
  <Card
    id={id}
    size="small"
    style={{ marginBottom: 16 }}
    title={
      <Space>
        {icon}
        <span>{title}</span>
      </Space>
    }
  >
    <Space direction="vertical" size={10} style={{ width: '100%' }}>
      <div>
        <BlockLabel text="Current mechanism" />
        <div style={{ fontSize: 13 }}>{mechanism}</div>
      </div>
      <div>
        <BlockLabel text="Measured evidence" />
        <div style={{ fontSize: 13 }}>{evidence}</div>
      </div>
      <div>
        <BlockLabel text="Gap conclusion" />
        <div style={{ fontSize: 13 }}>{gap}</div>
      </div>
    </Space>
  </Card>
);

// ─── Dimension 1 evidence: element_type distribution mini-table ────────────

const typeColumns: ColumnsType<ShareItem> = [
  {
    title: 'Type',
    dataIndex: 'key',
    key: 'key',
    width: 130,
    render: (v: string) => <Tag color="blue">{v}</Tag>,
  },
  { title: 'Entries', dataIndex: 'count', key: 'count', width: 90 },
  {
    title: 'Share',
    dataIndex: 'sharePct',
    key: 'sharePct',
    render: (v: number) => <Text style={{ fontSize: 12 }}>{pct(v)}</Text>,
  },
];

const DimensionChapters: React.FC<{ stats: RegistryRuntimeStats | null }> = ({ stats }) => {
  const b = FAILURE_CLASSIFICATION_SNAPSHOT;

  const constraintsEvidence = stats ? (
    <Space direction="vertical" size={4} style={{ width: '100%' }}>
      <Space size={16} wrap>
        <Statistic
          title="Preconditions filled"
          value={stats.preconditionsFilled}
          suffix={`/ ${stats.totalEntries}`}
          valueStyle={{ color: stats.preconditionsFilled === 0 ? '#cf1322' : '#52c41a' }}
        />
        <Statistic
          title="Validators"
          value={stats.validatorsEntries}
          suffix={`entries / ${stats.validatorRules} rules`}
        />
      </Space>
      <Text type="secondary" style={{ fontSize: 12 }}>
        {stats.validatorRules > 0 && stats.validatorRulesRequired === stats.validatorRules
          ? `All ${stats.validatorRules} validator rules are the single \`required\` rule`
          : `${stats.validatorRulesRequired} of ${stats.validatorRules} rules are \`required\``}
        {' '}· runtime computed
      </Text>
      <Space size={4} wrap>
        <Tag color="gold">B-class {b.bDisabledPrecondition} failures · as-of {b.asOf}</Tag>
        <Text type="secondary" style={{ fontSize: 12 }}>
          'Save Task' ×11 + 'Create Deal &amp; Proceed to Scoring' ×4 — buttons DISABLED with unmet
          preconditions
        </Text>
      </Space>
    </Space>
  ) : (
    <DegradedStatsNote />
  );

  return (
    <div id="ontology-health-dimensions">
      {/* Dimension 1 — rule system: classes / attributes / constraints */}
      <Chapter
        id="ontology-health-dim-1"
        icon={<ApartmentOutlined />}
        title="Dimension 1 · Rule system — classes / attributes / constraints"
        mechanism={
          'The rule system requires three element kinds — classes, attributes, constraints. The element-level ontology carries a rich attribute schema, but classes are a flat 4-value element_type (container is a field, not a type — no hierarchy) and the constraints fields are hollow.'
        }
        evidence={
          <Row gutter={16}>
            <Col xs={24} md={8}>
              <Text strong style={{ fontSize: 12 }}>
                a. Classes — element_type distribution (runtime)
              </Text>
              {stats ? (
                <Table
                  size="small"
                  columns={typeColumns}
                  dataSource={stats.typeDistribution}
                  pagination={false}
                  rowKey="key"
                  style={{ marginTop: 4 }}
                />
              ) : (
                <div style={{ marginTop: 4 }}>
                  <DegradedStatsNote />
                </div>
              )}
            </Col>
            <Col xs={24} md={6}>
              <Text strong style={{ fontSize: 12 }}>
                b. Attributes
              </Text>
              <div style={{ marginTop: 4 }}>
                <Tag color="green">Sound</Tag>
              </div>
              <Text type="secondary" style={{ fontSize: 12 }}>
                label / type / selector / container_anchor / field_name … — 27-field schema.
              </Text>
            </Col>
            <Col xs={24} md={10}>
              <Text strong style={{ fontSize: 12 }}>
                c. Constraints
              </Text>
              <div style={{ marginTop: 4 }}>{constraintsEvidence}</div>
            </Col>
          </Row>
        }
        gap={
          <>
            Classes have no rigid boundary (flat typing; classification falls back to (page,label)
            literal similarity) and the constraints layer is an empty shell —{' '}
            <Text strong>only the attribute layer is sound</Text>. B-class failures are the direct
            consequence of the hollow preconditions field.{' '}
            <a href="#ontology-health-backlog">P0-1 →</a>
          </>
        }
      />

      {/* Dimension 2 — rigid classification boundary */}
      <Chapter
        id="ontology-health-dim-2"
        icon={<PartitionOutlined />}
        title="Dimension 2 · Rigid classification boundary — similar form, different class"
        mechanism={
          'Element identity degrades to the (page, label) literal pair — the machine judges by surface-form similarity.'
        }
        evidence={
          <Space direction="vertical" size={8} style={{ width: '100%' }}>
            <Space size={16} wrap>
              <Statistic
                title="Label drift sites"
                value={stats ? stats.driftEvents : undefined}
                suffix={stats ? `events / ${stats.driftEntries} entries` : undefined}
                valueStyle={{ color: '#fa8c16' }}
              />
              {!stats && <DegradedStatsNote />}
              <SnapshotBadge asOf={b.asOf} />
            </Space>
            <Table
              size="small"
              pagination={false}
              rowKey={(r) => `${r.correct}-${r.drifted}`}
              dataSource={IDENTITY_DEGRADATION_EXAMPLES}
              columns={
                [
                  {
                    title: 'Registry label to reference',
                    dataIndex: 'correct',
                    render: (v: string) => <Text code>{v}</Text>,
                  },
                  {
                    title: 'Drifted surface form',
                    dataIndex: 'drifted',
                    render: (v: string) => (
                      <Text code type="danger">
                        {v}
                      </Text>
                    ),
                  },
                  {
                    title: 'Why identity degrades',
                    dataIndex: 'note',
                    render: (v: string) => (
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        {v}
                      </Text>
                    ),
                  },
                ] as ColumnsType<IdentityDegradationExample>
              }
            />
            <Text type="secondary" style={{ fontSize: 12 }}>
              Iron proof: live typo "ppportunity" (entry ad78545d062a) was healed INTO the
              registry as-is — the heal mechanism itself baked a spelling drift into the ontology.
            </Text>
          </Space>
        }
        gap={
          <>
            Exactly the primitive form of "a machine judging through literal similarity" — no rigid
            class boundary; identity drift and label drift are entangled (P0-2 demotes label to a
            display attribute).{' '}
            <a href="#ontology-health-backlog">P0-2 →</a>
          </>
        }
      />

      {/* Dimension 3 — implicit fact inference */}
      <Chapter
        id="ontology-health-dim-3"
        icon={<BulbOutlined />}
        title="Dimension 3 · Implicit fact inference"
        mechanism={
          'No derivation layer exists: preconditions such as "wait until the button is enabled" are never auto-generated; intent hints are inferred from LLM text alone.'
        }
        evidence={
          stats ? (
            <Space size={16} wrap>
              <Statistic
                title="Preconditions filled"
                value={stats.preconditionsFilled}
                suffix={`/ ${stats.totalEntries}`}
                valueStyle={{ color: '#cf1322' }}
              />
              <Text type="secondary" style={{ fontSize: 12 }}>
                = nothing to derive from · runtime computed
              </Text>
              <Tag color="red">P1-3 hard blocked by P0-1</Tag>
            </Space>
          ) : (
            <DegradedStatsNote />
          )
        }
        gap={
          <>
            Without a structured constraints layer there is nothing to infer from — the derivation
            layer must be built on P0-1's preconditions.{' '}
            <a href="#ontology-health-backlog">P0-1 → P1-3 →</a>
          </>
        }
      />

      {/* Dimension 4 — contradiction interception */}
      <Chapter
        id="ontology-health-dim-4"
        icon={<StopOutlined />}
        title="Dimension 4 · Contradiction interception"
        mechanism={
          'The supervision gate is the only contradiction interceptor — but it shares the same source with the generator (the same registry).'
        }
        evidence={
          <Space size={16} wrap>
            <Statistic
              title="C-class false rejections"
              value={b.cGateFalseReject}
              valueStyle={{ color: '#cf1322' }}
            />
            <SnapshotBadge asOf={b.asOf} />
            <Text type="secondary" style={{ fontSize: 12 }}>
              empty root_cause; 'Quote Win/Loss Analyzer' absent from the registry was judged a
              contradiction.
            </Text>
          </Space>
        }
        gap={
          <>
            With no second source, "true contradiction" and "same-source error" are
            indistinguishable — P1-4 adds the live census as an independent validation source.{' '}
            <a href="#ontology-health-backlog">P1-4 →</a>
          </>
        }
      />

      {/* Dimension 5 — skeleton and flesh */}
      <Chapter
        id="ontology-health-dim-5"
        icon={<ClusterOutlined />}
        title="Dimension 5 · Skeleton and flesh"
        mechanism={
          'element_registry (the skeleton) and test_points / SOP (the flesh) are disconnected: label drift is healed only post-hoc by the live census probe writing back into live_ui_overrides.'
        }
        evidence={
          <Space size={16} wrap>
            <Statistic
              title="Drift events"
              value={stats ? stats.driftEvents : undefined}
              valueStyle={{ color: '#fa8c16' }}
            />
            <Statistic
              title="Single-round heal"
              value={b.aStaleLabelHealed}
              suffix={`/ ${b.aStaleLabelHealed}`}
              valueStyle={{ color: '#52c41a' }}
            />
            <SnapshotBadge asOf="healed 2026-09-18T22:09:31" />
            {!stats && <DegradedStatsNote />}
          </Space>
        }
        gap={
          <>
            No ex-ante synchronization mechanism — drift escapes into execution first (A-class
            stale-label failures) and is repaired afterwards.
          </>
        }
      />

      {/* Dimension 6 — bidirectional enablement with LLM */}
      <Chapter
        id="ontology-health-dim-6"
        icon={<SwapOutlined />}
        title="Dimension 6 · Bidirectional enablement with LLM"
        mechanism={
          'Forward direction is sound — LLM generation lowers ontology build cost. The reverse constraint is weak: LLM output lacks an ontology hard-validation loop.'
        }
        evidence={
          <Space size={16} wrap>
            <Statistic
              title="Frozen-token escapes"
              value={FROZEN_TIMESTAMP_ESCAPES}
              valueStyle={{ color: '#fa8c16' }}
            />
            <SnapshotBadge asOf={b.asOf} />
            <Text type="secondary" style={{ fontSize: 12 }}>
              {'{timestamp}'} defects bypassed ontology validation and were patched post-hoc by
              P-Fix-FrozenTimestampVerify. Label hit rate today:{' '}
              <Text strong>{C1C2_BASELINE.c1LabelHitRateExcludingMenuNav}%</Text> excl. menu/nav ·{' '}
              <Text strong>{C1C2_BASELINE.c1LabelHitRate}%</Text> strict (as-of{' '}
              {C1C2_BASELINE.asOf}).
            </Text>
          </Space>
        }
        gap={
          <>
            The reverse loop needs generation-time hard validation (P1-5) and measurable
            verification (P0-3) — quantified in the bidirectional metrics section.{' '}
            <a href="#ontology-health-bidirectional">Metrics →</a>
          </>
        }
      />
    </div>
  );
};

export default DimensionChapters;
