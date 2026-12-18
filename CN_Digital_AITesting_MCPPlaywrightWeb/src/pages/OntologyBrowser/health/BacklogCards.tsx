/**
 * Ontology Health §4 — P0/P1 improvement backlog cards (spec table, chartered
 * ONLY — every item lands via its own future spec). Each card carries: scale
 * badge, dependency line (P1-3 hard blocked by P0-1; P0-2 ordered after P0-1;
 * P0-3 ②-C synergizes with P0-2), case/coverage impact (P1-4 = +22), and an
 * evidence link (P0-1→B15, P0-2→drift 12, P1-4→C22, P1-5→D9).
 */
import React from 'react';
import { Card, Col, Row, Space, Tag, Typography } from 'antd';
import { FutureSpecBadge } from './badges';

const { Text } = Typography;

interface BacklogItem {
  code: string;
  anchor: string;
  title: string;
  what: React.ReactNode;
  evidence: React.ReactNode;
  benefit: React.ReactNode;
  scale: string;
  scaleColor: string;
  dependency: React.ReactNode;
  impact: React.ReactNode;
  extra?: React.ReactNode;
}

const Field: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <div style={{ marginTop: 6 }}>
    <Text strong type="secondary" style={{ fontSize: 12, display: 'block' }}>
      {label}
    </Text>
    <div style={{ fontSize: 13 }}>{children}</div>
  </div>
);

const BACKLOG: BacklogItem[] = [
  {
    code: 'P0-1',
    anchor: 'ontology-health-backlog-p0-1',
    title: 'Constraints layer structuring',
    what: 'Census collects enabled_if / visible_when and fills the registry preconditions field; the generator derives implicit waits from them.',
    evidence: (
      <Space size={4} wrap>
        <Tag color="gold">B15</Tag>
        <Text>15 B-class failures — the direct source of this gap</Text>
      </Space>
    ),
    benefit: 'Directly eliminates the whole B-class',
    scale: 'Medium (M)',
    scaleColor: 'gold',
    dependency: <Text>None</Text>,
    impact: 'Case count unchanged; B-class failures eliminated',
  },
  {
    code: 'P0-2',
    anchor: 'ontology-health-backlog-p0-2',
    title: 'Element identity unification',
    what: (
      <>
        Promote <Text code>element_id</Text> to the unique primary key; demote label to a display
        attribute; <Text strong>attach elements to entities</Text> (entity-ownership field —
        repairs the two-layer "class" gap); migration = registry-first lookup + label fallback.
        Includes the ontology-freshness-audit identity-key migration: transition period runs
        parallel dual keys (element_id primary + (page,label) fallback), the audit outputs both
        columns, switch after zero regression.
      </>
    ),
    evidence: (
      <Space size={4} wrap>
        <Tag color="orange">drift 12</Tag>
        <Text>Misresolution pairs in Dimension 2</Text>
      </Space>
    ),
    benefit: 'Drift no longer causes identity drift',
    scale: 'Large (L)',
    scaleColor: 'volcano',
    dependency: <Text>None — ordered after P0-1</Text>,
    impact: 'Case count unchanged; A-class drift failures reduced',
  },
  {
    code: 'P1-3',
    anchor: 'ontology-health-backlog-p1-3',
    title: 'Derivation layer',
    what: 'Auto-generate implicit precondition steps from structured constraints.',
    evidence: <Text>Depends on P0-1 outputs</Text>,
    benefit: 'Structural reinforcement',
    scale: 'Medium (M)',
    scaleColor: 'gold',
    dependency: <Tag color="red">HARD blocked by P0-1</Tag>,
    impact: 'Case count unchanged; steps per case + (implicit preconditions)',
  },
  {
    code: 'P1-4',
    anchor: 'ontology-health-backlog-p1-4',
    title: 'Second-source contradiction interception',
    what: 'The gate additionally uses the live census as an independent validation source (the live-ui-drift-probe data basis already exists).',
    evidence: (
      <Space size={4} wrap>
        <Tag color="red">C22</Tag>
        <Text>Same-source false rejections, empty root_cause</Text>
      </Space>
    ),
    benefit: 'Eliminates same-source false positives',
    scale: 'Medium (M)',
    scaleColor: 'gold',
    dependency: <Text>None</Text>,
    impact: (
      <Space size={4} wrap>
        <Tag color="green">+22 recovered cases</Tag>
        <Text>→ coverage ↑</Text>
      </Space>
    ),
  },
  {
    code: 'P1-5',
    anchor: 'ontology-health-backlog-p1-5',
    title: 'LLM output ontology hard-validation',
    what: 'Post-generation schema validation: a label must hit the registry or be flagged new_element; selector types are controlled (batch_standardizer already has the validation hook).',
    evidence: (
      <Space size={4} wrap>
        <Tag color="blue">D9</Tag>
        <Text>Frozen-timestamp defects fixed post-hoc → intercept ex-ante</Text>
      </Space>
    ),
    benefit: 'Moves P-Fix-class fixes earlier',
    scale: 'Small-Medium (S-M)',
    scaleColor: 'cyan',
    dependency: <Text>None</Text>,
    impact: 'Possibly −unqualified cases (quality over quantity)',
  },
  {
    code: 'P0-3',
    anchor: 'ontology-health-backlog-p0-3',
    title: 'Meta-verification loop + DB completeness',
    what: 'The user insight: the platform owns both source-code analysis and case execution, so every case SHALL verify the ontology as its second output.',
    evidence: (
      <Space size={4} wrap>
        <Tag color="red">99</Tag>
        <Text>Meta-meaning of all 99 failures; DB has no ontology↔execution evidence table</Text>
      </Space>
    ),
    benefit:
      'Ontology accuracy becomes measurable, improvable and refereed; "sedimenting a correct ontology" becomes the case\u2019s second output.',
    scale: 'Large (L) · parts ① and ② each Medium',
    scaleColor: 'volcano',
    dependency: (
      <Text>
        No hard prerequisite; ②-C synergizes with P0-2's element_id primary key
      </Text>
    ),
    impact: 'Case count unchanged; ontology accuracy ↑ → generation quality ↑',
    extra: (
      <div
        style={{
          marginTop: 8,
          border: '1px solid #f0f0f0',
          borderRadius: 8,
          padding: '10px 14px',
          background: '#fafafa',
        }}
      >
        <Text strong style={{ fontSize: 12, display: 'block' }}>
          ① Execution evidence backflow
        </Text>
        <Text style={{ fontSize: 13 }}>
          NOTFOUND → ontology stale · heal → corrected · verify PASS → element correctness signal ·
          permission verdict → permission validation.
        </Text>
        <Text strong style={{ fontSize: 12, display: 'block', marginTop: 6 }}>
          ② DB completion in three steps
        </Text>
        <Text style={{ fontSize: 13 }}>
          A) mirror permission_matrix / live_ui_overrides into HarnessCanonicalFile (fill the gaps){' '}
          → C) new <Text code>OntologyVerificationEvidenceEntity</Text>{' '}
          (element_id / ontology_version / case_id / verdict) backing the evidence loop → B) full
          structured relation tables deferred on-demand.
        </Text>
        <Text strong style={{ fontSize: 12, display: 'block', marginTop: 6 }}>
          ③ Convergence &amp; arbitration
        </Text>
        <Text style={{ fontSize: 13 }}>
          Six target thresholds + four arbitration rules — defined and displayed{' '}
          <a href="#ontology-health-convergence">below</a>.
        </Text>
        <Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 6 }}>
          Scope note: THIS spec ships definition &amp; display only (convergence criteria +
          arbitration rules below); evidence-table implementation belongs to P0-3's own spec.
        </Text>
      </div>
    ),
  },
];

const BacklogCard: React.FC<{ item: BacklogItem; span: number }> = ({ item, span }) => (
  <Col xs={24} lg={span}>
    <Card
      id={item.anchor}
      size="small"
      style={{ marginBottom: 16, height: '100%' }}
      title={
        <Space size={6} wrap>
          <Tag color="geekblue">{item.code}</Tag>
          <span>{item.title}</span>
        </Space>
      }
      extra={
        <Space size={4} wrap>
          <Tag color={item.scaleColor}>Scale: {item.scale}</Tag>
          <FutureSpecBadge />
        </Space>
      }
    >
      <Field label="What">{item.what}</Field>
      <Field label="Evidence">{item.evidence}</Field>
      <Field label="Expected benefit">{item.benefit}</Field>
      <Field label="Dependency">{item.dependency}</Field>
      <Field label="Case / coverage impact">{item.impact}</Field>
      {item.extra}
    </Card>
  </Col>
);

const BacklogCards: React.FC = () => (
  <Row gutter={16} id="ontology-health-backlog">
    {BACKLOG.map((item) => (
      <BacklogCard key={item.code} item={item} span={item.code === 'P0-3' ? 24 : 12} />
    ))}
  </Row>
);

export default BacklogCards;
