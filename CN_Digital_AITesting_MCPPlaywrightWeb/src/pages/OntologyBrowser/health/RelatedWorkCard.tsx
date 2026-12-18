/**
 * Ontology Health §2b — real relationship to existing specs / skills.
 * Checklist requirement: report the four REAL integration points and state
 * that the "v2 consumption-loop" spec does NOT exist (premise falsified).
 */
import React from 'react';
import { Card, Space, Tag, Typography } from 'antd';
import { LinkOutlined } from '@ant-design/icons';

const { Paragraph, Text } = Typography;

const ITEMS: { kind: string; name: string; note: string }[] = [
  {
    kind: 'skill',
    name: 'ontology-freshness-audit',
    note: 'Turns (page,label) drift into a generation gate (threshold 10%); P0-2 changes its identity key — migration path in the backlog.',
  },
  {
    kind: 'skill',
    name: 'live-ui-drift-probe',
    note: 'Live probe write-back into live_ui_overrides/data/<project>.json — the data basis for P1-4\u2019s second source already exists.',
  },
  {
    kind: 'skill',
    name: 'census-reliability-audit',
    note: 'Per-page visibility / reliability audit; P0-1 constraint collection reuses its census artifacts.',
  },
  {
    kind: 'spec',
    name: 'harness-runtime-executability-precheck (§15.3/§15.4)',
    note: 'Referenced by the OntologyBrowser CQ Inventory tab; the element-executability gate must coordinate with P0-2\u2019s label-demotion migration.',
  },
];

const RelatedWorkCard: React.FC = () => (
  <Card
    id="ontology-health-related"
    size="small"
    style={{ marginBottom: 16 }}
    title={
      <Space>
        <LinkOutlined />
        <span>Real Relationship to Existing Specs / Skills</span>
      </Space>
    }
  >
    {ITEMS.map((it) => (
      <Paragraph key={it.name} style={{ marginBottom: 8 }}>
        <Tag color="geekblue">{it.kind}</Tag>
        <Text code>{it.name}</Text>
        <br />
        <Text style={{ fontSize: 13 }}>{it.note}</Text>
      </Paragraph>
    ))}
    <Paragraph type="secondary" style={{ marginBottom: 0, fontSize: 12 }}>
      Scope note: a search across .trae/specs (180+ change-ids) found NO "v2
      consumption-loop" spec and no R0–R5 items — that v2-review premise was falsified; only the
      four integration points above are real.
    </Paragraph>
  </Card>
);

export default RelatedWorkCard;
