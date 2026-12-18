/**
 * Ontology Health §2 — ontology asset inventory: Layer 1 nine business-semantic
 * asset classes + Layer 2 four element-level artifacts + consumption loops +
 * the two-layer structural finding (spec: reflect-ontology-ai-first-dimensions).
 * Layer 2 counts are RUNTIME-computed (registry stats / census summary props).
 */
import React from 'react';
import { Alert, Card, Space, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { DatabaseOutlined } from '@ant-design/icons';
import type { CensusSummary, RegistryRuntimeStats } from './registryStats';
import { DegradedStatsNote } from './badges';

const { Paragraph, Text } = Typography;

interface AssetRow {
  key: string;
  n: number;
  name: React.ReactNode;
  note: React.ReactNode;
}

const LAYER1_ROWS: AssetRow[] = [
  { key: 'l1-1', n: 1, name: <Text strong>EntityHierarchy</Text>, note: 'EntityDefinition: name / parent / id_field / label_field + page references' },
  { key: 'l1-2', n: 2, name: <Text strong>Triples</Text>, note: 'subject–predicate–object; RelationType controlled' },
  { key: 'l1-3', n: 3, name: <Text strong>PageDependency</Text>, note: 'page-to-page dependency edges' },
  { key: 'l1-4', n: 4, name: <Text strong>CoreFlow</Text>, note: 'primary business flows' },
  { key: 'l1-5', n: 5, name: <Text strong>CrossObjectFlow</Text>, note: 'steps + write verdict (denied_403 | noop | unknown | allowed | n/a) + PermissionEvidence' },
  { key: 'l1-6', n: 6, name: <Text strong>TestDataNaming</Text>, note: 'naming conventions for generated test data' },
  { key: 'l1-7', n: 7, name: <Text strong>Permission Matrix</Text>, note: 'RoleCapabilityCell / WritePermissionPage; FlowVerdict + PermissionEvidence' },
  { key: 'l1-8', n: 8, name: <Text strong>Glossary</Text>, note: 'terminology CRUD' },
  { key: 'l1-9', n: 9, name: <Text strong>CQ Inventory</Text>, note: 'harness-runtime-executability-precheck §15.3 / §15.4' },
];

const CONSUMPTION_LOOPS = [
  'Generator (scenario templates / case_generator_v2)',
  'Supervision gate',
  'Precheck',
  'ontology-freshness-audit',
  'census-reliability-audit',
  'live-ui-drift-probe',
  'verify_engine',
];

const assetColumns: ColumnsType<AssetRow> = [
  { title: '#', dataIndex: 'n', key: 'n', width: 40 },
  { title: 'Asset', dataIndex: 'name', key: 'name', width: 280 },
  { title: 'Notes', dataIndex: 'note', key: 'note' },
];

const AssetInventoryCard: React.FC<{ stats: RegistryRuntimeStats | null; census: CensusSummary | null }> = ({
  stats,
  census,
}) => {
  const registryLine = stats ? (
    <Space size={[6, 4]} wrap>
      <Tag color="blue">
        {stats.totalEntries} entries · {stats.pageCount} pages
      </Tag>
      <Tag>27-field schema</Tag>
      <Tag color={stats.duplicateElementIds === 0 ? 'green' : 'red'}>
        element_id duplicates: {stats.duplicateElementIds}
      </Tag>
    </Space>
  ) : (
    <DegradedStatsNote />
  );

  const censusLine = census ? (
    <Tag color="blue">
      runtime: {census.pagesProbed} pages probed · avg visibility{' '}
      {census.avgVisiblePct}% · unreliable {census.unreliablePages}
    </Tag>
  ) : (
    <Tag>census artifacts not generated</Tag>
  );

  const layer2Rows: AssetRow[] = [
    {
      key: 'l2-10',
      n: 10,
      name: <Text strong code>element_registry.json</Text>,
      note: registryLine,
    },
    {
      key: 'l2-11',
      n: 11,
      name: <Text strong code>test_points.json</Text>,
      note: 'Test points, label-associated',
    },
    {
      key: 'l2-12',
      n: 12,
      name: <Text strong code>live_ui_overrides/data/&lt;project&gt;.json</Text>,
      note: (
        <Space size={4} wrap>
          <Text>Drift live write-back</Text>
          <Tag color="orange">NOT mirrored to DB</Tag>
          <a href="#ontology-health-db" style={{ fontSize: 12 }}>
            → P0-3-A
          </a>
        </Space>
      ),
    },
    {
      key: 'l2-13',
      n: 13,
      name: <Text strong>census artifacts</Text>,
      note: censusLine,
    },
  ];

  return (
    <Card
      id="ontology-health-assets"
      size="small"
      style={{ marginBottom: 16 }}
      title={
        <Space>
          <DatabaseOutlined />
          <span>Ontology Asset Inventory</span>
        </Space>
      }
    >
      <Paragraph style={{ marginBottom: 8 }}>
        The ontology is not one file — it is <Text strong>two asset layers + a set of consumption
        loops</Text>.
      </Paragraph>

      <Text strong style={{ display: 'block', marginBottom: 4 }}>
        Layer 1 · Business-semantic ontology (per-project; read/written via api/ontology
        load|save|infer, rendered in OntologyBrowser)
      </Text>
      <Table
        size="small"
        columns={assetColumns}
        dataSource={LAYER1_ROWS}
        pagination={false}
        style={{ marginBottom: 16 }}
      />

      <Text strong style={{ display: 'block', marginBottom: 4 }}>
        Layer 2 · Element-level ontology (notes/&lt;project&gt;/harness/)
      </Text>
      <Table
        size="small"
        columns={assetColumns}
        dataSource={layer2Rows}
        pagination={false}
        style={{ marginBottom: 16 }}
      />

      <Text strong style={{ display: 'block', marginBottom: 4 }}>
        Consumption loops
      </Text>
      <Space size={[6, 6]} wrap style={{ marginBottom: 16 }}>
        {CONSUMPTION_LOOPS.map((l) => (
          <Tag key={l} color="geekblue">
            {l}
          </Tag>
        ))}
      </Space>

      <Alert
        type="warning"
        showIcon
        message="Two-layer structural finding"
        description={
          <div>
            <Paragraph style={{ marginBottom: 6 }}>
              Constraints and identity are <Text strong>broken across the two layers</Text>:
            </Paragraph>
            <ul style={{ margin: '0 0 6px', paddingLeft: 20 }}>
              <li>
                Layer 1 has "classes" (entities / triples) and "constraints" (permission matrix +
                verdict) — but Layer 2 elements carry <Text strong>no entity reference field</Text>{' '}
                (no entity/triple ownership among the registry's 27 fields) and{' '}
                <Text strong>preconditions are all empty</Text>.
              </li>
              <li>
                Layer 2 has attributes and identity but lacks class membership & constraints;
                Layer 1 has classes and constraints but lacks element grounding.
              </li>
            </ul>
            <Paragraph style={{ marginBottom: 0 }}>
              <Text strong>Conclusion</Text>: a root cause of the six-dimension gaps is the two
              layers being unaligned — P0-2 identity unification should attach elements to entities
              (class membership), and the P0-1 constraints layer should connect Layer 1 entity
              constraints & permission evidence (a permission verdict can already derive
              preconditions like "this role can write this page").{' '}
              <a href="#ontology-health-backlog">See backlog P0-1 / P0-2 →</a>
            </Paragraph>
          </div>
        }
      />
    </Card>
  );
};

export default AssetInventoryCard;
