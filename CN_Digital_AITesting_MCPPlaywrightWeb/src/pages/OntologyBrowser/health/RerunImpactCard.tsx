/**
 * Ontology Health §5a — rerun impact card (spec scenario "explicit rerun
 * impact"): this delivery triggers NO harness rerun; case count & coverage
 * unchanged; delta_run is an OPTIONAL thin launcher; P1-4 lands +22 recovered
 * cases.
 */
import React from 'react';
import { Card, Col, Row, Space, Statistic, Tag, Typography } from 'antd';
import { ThunderboltOutlined } from '@ant-design/icons';

const { Text } = Typography;

const bulletStyle: React.CSSProperties = { fontSize: 13 };

const RerunImpactCard: React.FC = () => (
  <Card
    id="ontology-health-rerun"
    size="small"
    style={{ marginBottom: 16 }}
    title={
      <Space>
        <ThunderboltOutlined />
        <span>Rerun Impact</span>
      </Space>
    }
  >
    <Row gutter={16} style={{ marginBottom: 12 }}>
      <Col xs={24} md={8}>
        <Statistic
          title="Harness reruns triggered"
          value={0}
          valueStyle={{ color: '#52c41a' }}
        />
      </Col>
      <Col xs={24} md={8}>
        <Statistic title="Case count" value="unchanged" valueStyle={{ color: '#52c41a' }} />
      </Col>
      <Col xs={24} md={8}>
        <Statistic title="Code coverage" value="unchanged" valueStyle={{ color: '#52c41a' }} />
      </Col>
    </Row>
    <ul style={{ margin: 0, paddingLeft: 20 }}>
      <li style={bulletStyle}>
        This delivery (Ontology Health tab + Elements tab + this report + backlog + the delta_run
        thin launcher) does not touch generation/execution pipeline internals.
      </li>
      <li style={bulletStyle}>
        delta_run is an <Text strong>OPTIONAL</Text> thin launcher: after ontology evolution you MAY
        rerun only the affected parts instead of a full pipeline — never mandatory; defaults to
        dry-run and requires explicit user confirmation.
      </li>
      <li style={bulletStyle}>
        This apply phase does not auto-execute any rerun.
      </li>
    </ul>
    <Space size={4} wrap style={{ marginTop: 8 }}>
      <Tag color="green">P1-4 lands +22 recovered cases → coverage ↑ (the only direct coverage gain)</Tag>
    </Space>
  </Card>
);

export default RerunImpactCard;
