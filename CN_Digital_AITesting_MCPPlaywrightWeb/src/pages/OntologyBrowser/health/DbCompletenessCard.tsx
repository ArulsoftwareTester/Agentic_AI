/**
 * Ontology Health §5b — DB structure completeness conclusion (spec: "DB
 * structure completeness conclusion"): content-mirror model, mirrored vs
 * not-mirrored files, satellite tables, three structural gaps, recommended
 * order A→C→B.
 */
import React from 'react';
import { Alert, Card, Col, Row, Space, Tag, Typography } from 'antd';
import { DatabaseOutlined } from '@ant-design/icons';

const { Paragraph, Text } = Typography;

const MIRRORED = [
  'ontology.yaml',
  'element_registry.json',
  'test_points.json',
  'triples.json',
  'operation_registry.json',
  'entity_classification.json',
  'ontology_rebuilt.json',
  'ontology_gap_report.json',
  'doc_rules.json',
];

const NOT_MIRRORED = ['permission_matrix JSON (permission_matrix/data/<project>.json)', 'live_ui_overrides JSON'];

const SATELLITES = [
  'TerminologyEntity',
  'TermKnowledgeEntity',
  'DomCensusSnapshotEntity',
  'UiDriftReportEntity',
  'ElementAliasDictionaryEntity',
  'IntentEntity / IntentMappingEntity',
  'CapabilityGapEntity / CapabilityLearnedEntity',
];

const DbCompletenessCard: React.FC = () => (
  <Card
    id="ontology-health-db"
    size="small"
    style={{ marginBottom: 16 }}
    title={
      <Space>
        <DatabaseOutlined />
        <span>DB Structure Completeness</span>
      </Space>
    }
  >
    <Paragraph style={{ marginBottom: 12 }}>
      Content-mirror model — <Text code>HarnessCanonicalFileEntity</Text> (ProjectId +
      FileName + Content nvarchar(max) + Version + Source + Checksum; unique index (ProjectId,
      FileName)). <Text strong>DB is the truth, local files are the cache.</Text>
    </Paragraph>

    <Row gutter={16} style={{ marginBottom: 12 }}>
      <Col xs={24} md={8}>
        <Text strong style={{ fontSize: 12, display: 'block', marginBottom: 4 }}>
          Mirrored
        </Text>
        <Space size={[4, 4]} wrap>
          {MIRRORED.map((f) => (
            <Tag key={f} color="green">
              {f}
            </Tag>
          ))}
          <Text type="secondary" style={{ fontSize: 11 }}>
            … (artifact_persister PERSIST_FILE_NAMES)
          </Text>
        </Space>
      </Col>
      <Col xs={24} md={8}>
        <Text strong style={{ fontSize: 12, display: 'block', marginBottom: 4 }}>
          NOT mirrored
        </Text>
        <Space size={[4, 4]} wrap>
          {NOT_MIRRORED.map((f) => (
            <Tag key={f} color="red">
              {f}
            </Tag>
          ))}
          <Text type="secondary" style={{ fontSize: 11 }}>
            → filled by P0-3-②A
          </Text>
        </Space>
      </Col>
      <Col xs={24} md={8}>
        <Text strong style={{ fontSize: 12, display: 'block', marginBottom: 4 }}>
          Structured satellite tables
        </Text>
        <Space size={[4, 4]} wrap>
          {SATELLITES.map((f) => (
            <Tag key={f} color="geekblue">
              {f}
            </Tag>
          ))}
        </Space>
      </Col>
    </Row>

    <Alert
      type="warning"
      showIcon
      style={{ marginBottom: 12 }}
      message="Three structural gaps"
      description={
        <ul style={{ margin: 0, paddingLeft: 20, fontSize: 13 }}>
          <li>
            Ontology content is not SQL-queryable / JOINable — OntologyBrowser parses the yaml blob
            in the frontend.
          </li>
          <li>
            <Text strong>No ontology ↔ case-execution evidence table</Text> — the "case verifies
            ontology" loop has no data foundation (P0-3-②C fills this).
          </li>
          <li>
            Version is a counter only — no historical diff capability.
          </li>
        </ul>
      }
    />

    <Text strong style={{ fontSize: 12, display: 'block', marginBottom: 4 }}>
      Recommended order
    </Text>
    <Space size={8} wrap>
      <Tag color="blue">A · Fill mirror gaps (day-level)</Tag>
      <Text type="secondary">→</Text>
      <Tag color="green">C · Evidence table (meta-verification foundation, P0-3-②C)</Tag>
      <Text type="secondary">→</Text>
      <Tag>B · Full structuring (on-demand)</Tag>
    </Space>
  </Card>
);

export default DbCompletenessCard;
