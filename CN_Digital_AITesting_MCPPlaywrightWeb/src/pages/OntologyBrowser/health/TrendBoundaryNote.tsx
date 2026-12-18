/**
 * Ontology Health §9 — trend area v1 boundary note. Rendered ONCE in the
 * metrics area: current value + as-of stamp only; no historical comparison in
 * this delivery — trend history auto-activates after P0-3-C lands.
 */
import React from 'react';
import { Alert, Typography } from 'antd';
import { FieldTimeOutlined } from '@ant-design/icons';

const { Text } = Typography;

const TrendBoundaryNote: React.FC = () => (
  <Alert
    type="info"
    showIcon
    icon={<FieldTimeOutlined />}
    style={{ marginBottom: 16 }}
    message="Trend area v1 boundary"
    description={
      <>
        <Text strong>Trend history awaiting P0-3 evidence table</Text>
        <br />
        Every metric on this tab shows the current value + as-of stamp only — no historical
        comparison in this delivery. Historical comparison auto-activates once P0-3-C lands, and
        gap conclusions converge visibly turn over turn.
      </>
    }
  />
);

export default TrendBoundaryNote;
