/**
 * Ontology Health §1 — strategic positioning card: the ontology flywheel and
 * the meta-verification principle (spec: reflect-ontology-ai-first-dimensions).
 *
 * - Flywheel: project case generation & execution → ontology sedimentation /
 *   accumulation / validation → serves business & AI → next turn.
 * - Meta-verification principle (user insight): the platform owns two evidence
 *   classes (source-code analysis + case execution), so every executed case
 *   SHALL verify the ontology as its SECOND output.
 * - Framework-level generality + in-tab anchor navigation.
 */
import React from 'react';
import { Card, Col, Divider, Row, Space, Tag, Typography } from 'antd';
import { ArrowRightOutlined, SyncOutlined } from '@ant-design/icons';

const { Paragraph, Text } = Typography;

const FLYWHEEL_STAGES = [
  { en: 'Project case generation & execution' },
  { en: 'Ontology sedimentation, accumulation & validation' },
  { en: 'Serves business & AI' },
];

const META_SIGNALS = [
  { signal: 'NOTFOUND', color: 'red', meaning: 'Ontology stale' },
  { signal: 'Heal success', color: 'green', meaning: 'Ontology corrected' },
  { signal: 'Verify PASS', color: 'blue', meaning: 'Element correctness signal' },
  { signal: 'Permission verdict', color: 'purple', meaning: 'Permission layer validation' },
];

const SECTION_LINKS = [
  { href: '#ontology-health-assets', en: 'Asset inventory' },
  { href: '#ontology-health-related', en: 'Related specs/skills' },
  { href: '#ontology-health-dimensions', en: 'Six dimensions' },
  { href: '#ontology-health-backlog', en: 'Backlog' },
  { href: '#ontology-health-rerun', en: 'Rerun impact' },
  { href: '#ontology-health-db', en: 'DB completeness' },
  { href: '#ontology-health-metrics', en: 'Metrics' },
  { href: '#ontology-health-convergence', en: 'Convergence' },
];

const stageStyle: React.CSSProperties = {
  border: '1px solid #91caff',
  background: '#e6f4ff',
  borderRadius: 8,
  padding: '8px 14px',
  maxWidth: 260,
};

const StrategicPositioningCard: React.FC = () => (
  <Card
    id="ontology-health-positioning"
    size="small"
    style={{ marginBottom: 16 }}
    title={
      <Space>
        <SyncOutlined />
        <span>Strategic Positioning</span>
      </Space>
    }
  >
    <Paragraph style={{ marginBottom: 12 }}>
      The ontology is a <Text strong>platform-level asset</Text>: each project's case generation
      and execution continuously sediments, accumulates and validates it; it then feeds back into{' '}
      <Text strong>business</Text> (structured business understanding, permission matrix, core
      flows) and into <Text strong>AI usage</Text> (rigid classification boundaries and
      extraction/generation constraints for the LLM). This report is one calibration turn of that
      flywheel: the six-dimension gaps are the current scale of asset quality, and the P0/P1
      backlog is the improvement list for the next turn.
    </Paragraph>

    {/* Flywheel visual */}
    <Space size={8} wrap style={{ marginBottom: 12 }} align="center">
      {FLYWHEEL_STAGES.map((s, i) => (
        <Space key={s.en} size={8} wrap align="center">
          <div style={stageStyle}>
            <Text strong style={{ display: 'block', fontSize: 13 }}>
              {s.en}
            </Text>
          </div>
          {i < FLYWHEEL_STAGES.length - 1 ? (
            <ArrowRightOutlined style={{ color: '#1677ff' }} />
          ) : (
            <Tag color="blue">↺ next turn</Tag>
          )}
        </Space>
      ))}
    </Space>

    {/* Meta-verification principle */}
    <Card
      type="inner"
      size="small"
      title="Meta-verification principle — cases verify the ontology as their second output"
      style={{ marginBottom: 12 }}
    >
      <Paragraph style={{ marginBottom: 8 }}>
        The platform owns two evidence classes — <Text strong>source-code analysis</Text> and{' '}
        <Text strong>case execution</Text> — so the ontology can be more accurate than manual
        curation. Every executed case therefore verifies the target system <Text strong>and</Text>{' '}
        the ontology at the same time; its execution evidence flows back as ontology correctness
        signals:
      </Paragraph>
      <Row gutter={[16, 8]}>
        {META_SIGNALS.map((s) => (
          <Col key={s.signal} xs={24} md={6}>
            <Space size={4} wrap>
              <Tag color={s.color}>{s.signal}</Tag>
              <ArrowRightOutlined style={{ color: '#8c8c8c' }} />
              <Text style={{ fontSize: 12 }}>{s.meaning}</Text>
            </Space>
          </Col>
        ))}
      </Row>
      <Paragraph style={{ marginTop: 8, marginBottom: 0 }}>
        <Text strong>Sedimenting a correct ontology is the case's SECOND output.</Text>{' '}
      </Paragraph>
    </Card>

    <Paragraph style={{ marginBottom: 0 }}>
      <Tag color="geekblue">Framework-level generality</Tag> Every finding and backlog
      item in this report is defined at the framework layer (schema / pipeline / UI components);
      per-project instantiation goes through <Text code>notes/&lt;project&gt;/harness/</Text> plus
      the OntologyBrowser project selector — <Text code>dealforce</Text> is only the verification
      instance.
    </Paragraph>

    <Divider style={{ margin: '12px 0 8px' }} />
    <Space size={[12, 4]} wrap>
      {SECTION_LINKS.map((l) => (
        <a key={l.href} href={l.href} style={{ fontSize: 12 }}>
          {l.en}
        </a>
      ))}
    </Space>
  </Card>
);

export default StrategicPositioningCard;
