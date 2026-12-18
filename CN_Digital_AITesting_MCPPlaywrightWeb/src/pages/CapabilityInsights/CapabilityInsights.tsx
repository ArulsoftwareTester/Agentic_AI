import React, { useEffect, useState, useMemo, useCallback } from 'react';
import {
  Tabs,
  Table,
  Card,
  Tag,
  Progress,
  Button,
  Input,
  Select,
  Space,
  Tooltip,
  message,
  Empty,
  Spin,
  Statistic,
  Row,
  Col,
  Typography,
} from 'antd';
import type { ColumnsType } from 'antd/es/table/interface';
import {
  ReloadOutlined,
  CheckCircleOutlined,
  ArrowUpOutlined,
  ArrowDownOutlined,
  ThunderboltOutlined,
  BookOutlined,
  WarningOutlined,
  CodeSandboxOutlined,
} from '@ant-design/icons';
import styles from './index.module.less';
import type { CapabilityLearnedEntity } from '@/api/capabilityLearned';
import {
  getCapabilityLearnedList,
  strengthenCapability,
  degradeCapability,
} from '@/api/capabilityLearned';
import type { CapabilityGapEntity } from '@/api/capabilityGap';
import {
  getCapabilityGapList,
  resolveCapabilityGap,
} from '@/api/capabilityGap';
import HelperManifestTab from './components/HelperManifestTab';

const { Title, Paragraph, Text } = Typography;

/* ============================================================
 * CapabilityInsights.tsx - Capability Insights page
 *
 * Displays the "semantic definition results" sedimented after stepwise-sedimentation v2.0 recording:
 *   Tab 1: Learned Capabilities (CapabilityLearned table)
 *   Tab 2: Discovered Gaps (CapabilityGap table)
 *   Tab 3: Recording Config (recording.gen.yaml preview, derived from Learned data)
 *   Tab 4: Helper Manifest (P7 helper-function inventory across all project templates, MCP /api2/helper-manifest)
 *
 * Related spec: stepwise-sedimentation/spec.md §3.1 / §7.6
 * ============================================================ */

// ─── Constants ──────────────────────────────────────────────────────

const PROJECT_OPTIONS = [
  { label: 'All Projects', value: '' },
  { label: 'flow', value: 'flow' },
  { label: 'oneforma', value: 'oneforma' },
  { label: 'ups', value: 'ups' },
  { label: 'intune', value: 'intune' },
  { label: 'wcx', value: 'wcx' },
];

const CONTEXT_OPTIONS = [
  { label: 'All Contexts', value: '' },
  { label: 'form', value: 'form' },
  { label: 'table', value: 'table' },
  { label: 'page', value: 'page' },
  { label: 'modal', value: 'modal' },
];

const LEARNED_STATUS_OPTIONS = [
  { label: 'All Status', value: '' },
  { label: 'active', value: 'active' },
  { label: 'stale', value: 'stale' },
];

const GAP_STATUS_OPTIONS = [
  { label: 'All Status', value: '' },
  { label: 'open', value: 'open' },
  { label: 'resolved', value: 'resolved' },
];

const GAP_TYPE_OPTIONS = [
  { label: 'All Types', value: 0 },
  { label: '1 = NoBuilder', value: 1 },
  { label: '2 = BuilderFailure', value: 2 },
  { label: '3 = RecordingDiscovered', value: 3 },
];

const GAP_TYPE_META: Record<number, { label: string; color: string }> = {
  1: { label: 'NoBuilder', color: 'default' },
  2: { label: 'BuilderFailure', color: 'red' },
  3: { label: 'RecordingDiscovered', color: 'blue' },
};

const SOURCE_COLOR: Record<string, string> = {
  recording: 'blue',
  probe: 'orange',
  execution: 'green',
  manual: 'default',
};

// ─── Utility functions ──────────────────────────────────────────────

/** Safely parse JSON, return raw string on failure */
function safeParseJson(raw: string | undefined): unknown {
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return raw;
  }
}

/** Format JSON string (2-space indent) */
function prettyJson(raw: string | undefined): string {
  const parsed = safeParseJson(raw);
  if (parsed === null) return '-';
  if (typeof parsed === 'string') return parsed;
  return JSON.stringify(parsed, null, 2);
}

/** Confidence -> progress bar color (>=0.7 green, <0.5 red, middle orange) */
function confidenceColor(c: number | undefined): string {
  const v = Number(c ?? 0);
  if (v >= 0.7) return '#52c41a';
  if (v < 0.5) return '#ff4d4f';
  return '#faad14';
}

/** Confidence -> progress bar status */
function confidenceStatus(c: number | undefined): 'success' | 'exception' | 'active' {
  const v = Number(c ?? 0);
  if (v >= 0.7) return 'success';
  if (v < 0.5) return 'exception';
  return 'active';
}

/** Derive recording.gen.yaml preview text from Learned list */
function buildYamlPreview(rows: CapabilityLearnedEntity[]): string {
  if (rows.length === 0) return '# No recorded selector data yet';
  const lines: string[] = ['# recording.gen.yaml (derived from CapabilityLearned table)', 'selectors:'];
  rows.forEach((r, i) => {
    lines.push(`  - # item ${i + 1}`);
    lines.push(`    selector: "${r.Selector || '-'}"`);
    lines.push(`    project: ${r.Project || '-'}`);
    lines.push(`    context: ${r.Context || '-'}`);
    lines.push(`    action: ${r.Action || '-'}`);
    lines.push(`    target_type: ${r.TargetType || '-'}`);
    lines.push(`    occurrence_count: ${r.OccurrenceCount ?? 0}`);
    lines.push(`    hit_count: ${r.HitCount ?? 0}`);
    lines.push(`    confidence: ${Number(r.Confidence ?? 0).toFixed(2)}`);
    lines.push(`    last_seen: "${r.LastUsedAt ? new Date(r.LastUsedAt).toISOString() : '-'}"`);
    lines.push(`    source: ${r.Source || '-'}`);
  });
  return lines.join('\n');
}

// ─── Tab 1: Learned Capabilities ────────────────────────────────────

interface LearnedTabProps {
  projectFilter: string;
}

const LearnedTab: React.FC<LearnedTabProps> = ({ projectFilter }) => {
  const [loading, setLoading] = useState(false);
  const [list, setList] = useState<CapabilityLearnedEntity[]>([]);
  const [contextFilter, setContextFilter] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [keyword, setKeyword] = useState<string>('');
  const [actionLoadingId, setActionLoadingId] = useState<number | null>(null);

  const loadList = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getCapabilityLearnedList(projectFilter || undefined, statusFilter || undefined);
      if (res?.Tag === 1) {
        setList(res.Data || []);
      } else {
        message.error(res?.Message || 'Failed to load learned capabilities');
      }
    } catch (e: unknown) {
      const err = e as { message?: string };
      message.error(err?.message || 'Failed to load learned capabilities');
    } finally {
      setLoading(false);
    }
  }, [projectFilter, statusFilter]);

  useEffect(() => {
    loadList();
  }, [loadList]);

  const handleStrengthen = async (id: number) => {
    setActionLoadingId(id);
    try {
      const res = await strengthenCapability(id);
      if (res?.Tag === 1) {
        message.success('Strengthened (Confidence↑, HitCount++)');
        loadList();
      } else {
        message.error(res?.Message || 'Failed to strengthen');
      }
    } catch (e: unknown) {
      const err = e as { message?: string };
      message.error(err?.message || 'Failed to strengthen');
    } finally {
      setActionLoadingId(null);
    }
  };

  const handleDegrade = async (id: number) => {
    setActionLoadingId(id);
    try {
      const res = await degradeCapability(id);
      if (res?.Tag === 1) {
        message.success('Degraded (Confidence↓)');
        loadList();
      } else {
        message.error(res?.Message || 'Failed to degrade');
      }
    } catch (e: unknown) {
      const err = e as { message?: string };
      message.error(err?.message || 'Failed to degrade');
    } finally {
      setActionLoadingId(null);
    }
  };

  /** Frontend secondary filter: context + keyword (fuzzy match on Action/Selector/TargetType) */
  const filteredList = useMemo(() => {
    return list.filter((r) => {
      if (contextFilter && r.Context !== contextFilter) return false;
      if (keyword.trim()) {
        const kw = keyword.trim().toLowerCase();
        const hay = `${r.Action || ''} ${r.Selector || ''} ${r.TargetType || ''} ${r.Context || ''}`.toLowerCase();
        if (!hay.includes(kw)) return false;
      }
      return true;
    });
  }, [list, contextFilter, keyword]);

  const stats = useMemo(() => {
    const total = list.length;
    const active = list.filter((r) => r.Status === 'active').length;
    const stale = list.filter((r) => r.Status === 'stale').length;
    const totalHits = list.reduce((s, r) => s + (r.HitCount || 0), 0);
    return { total, active, stale, totalHits };
  }, [list]);

  const columns: ColumnsType<CapabilityLearnedEntity> = [
    {
      title: 'Project',
      dataIndex: 'Project',
      width: 100,
      render: (v: string) => <Tag color="blue">{v || '-'}</Tag>,
    },
    { title: 'Context', dataIndex: 'Context', width: 100 },
    {
      title: 'Action',
      dataIndex: 'Action',
      width: 100,
      render: (v: string) => (v ? <Tag color="geekblue">{v}</Tag> : '-'),
    },
    { title: 'TargetType', dataIndex: 'TargetType', width: 110 },
    {
      title: 'Selector',
      dataIndex: 'Selector',
      width: 220,
      ellipsis: true,
      render: (v: string) =>
        v ? (
          <Tooltip title={v}>
            <Text code style={{ fontSize: 12 }}>
              {v}
            </Text>
          </Tooltip>
        ) : (
          '-'
        ),
    },
    {
      title: 'Confidence',
      dataIndex: 'Confidence',
      width: 140,
      sorter: (a, b) => Number(a.Confidence ?? 0) - Number(b.Confidence ?? 0),
      render: (v: number) => (
        <Progress
          percent={Math.round(Number(v ?? 0) * 100)}
          size="small"
          status={confidenceStatus(v)}
          format={(p) => <span style={{ color: confidenceColor(v) }}>{p}%</span>}
        />
      ),
    },
    {
      title: 'HitCount',
      dataIndex: 'HitCount',
      width: 90,
      sorter: (a, b) => (a.HitCount ?? 0) - (b.HitCount ?? 0),
      defaultSortOrder: 'descend',
      render: (v: number) => <strong style={{ color: '#1890ff' }}>{v || 0}</strong>,
    },
    {
      title: 'Source',
      dataIndex: 'Source',
      width: 110,
      render: (v: string) => <Tag color={SOURCE_COLOR[v] || 'default'}>{v || '-'}</Tag>,
    },
    {
      title: 'LastUsedAt',
      dataIndex: 'LastUsedAt',
      width: 160,
      render: (v: string) => (v ? new Date(v).toLocaleString() : '-'),
    },
    {
      title: 'Status',
      dataIndex: 'Status',
      width: 90,
      render: (v: string) => <Tag color={v === 'stale' ? 'red' : 'green'}>{v || 'active'}</Tag>,
    },
    {
      title: 'Actions',
      width: 140,
      fixed: 'right',
      render: (_: unknown, record: CapabilityLearnedEntity) => (
        <Space size="small">
          <Tooltip title="Strengthen (Confidence↑ + HitCount++)">
            <Button
              size="small"
              type="primary"
              ghost
              icon={<ArrowUpOutlined />}
              loading={actionLoadingId === record.Id}
              onClick={() => record.Id && handleStrengthen(record.Id)}
            />
          </Tooltip>
          <Tooltip title="Degrade (Confidence↓)">
            <Button
              size="small"
              danger
              ghost
              icon={<ArrowDownOutlined />}
              loading={actionLoadingId === record.Id}
              onClick={() => record.Id && handleDegrade(record.Id)}
            />
          </Tooltip>
        </Space>
      ),
    },
  ];

  return (
    <div>
      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}>
          <Card size="small">
            <Statistic title="Total Learned" value={stats.total} />
          </Card>
        </Col>
        <Col span={6}>
          <Card size="small">
            <Statistic title="Active" value={stats.active} valueStyle={{ color: '#52c41a' }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card size="small">
            <Statistic title="Stale" value={stats.stale} valueStyle={{ color: '#ff4d4f' }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card size="small">
            <Statistic title="Total Hits" value={stats.totalHits} valueStyle={{ color: '#1890ff' }} />
          </Card>
        </Col>
      </Row>

      <Space style={{ marginBottom: 12 }} wrap>
        <Select
          value={contextFilter}
          onChange={setContextFilter}
          options={CONTEXT_OPTIONS}
          style={{ width: 160 }}
          size="small"
        />
        <Select
          value={statusFilter}
          onChange={setStatusFilter}
          options={LEARNED_STATUS_OPTIONS}
          style={{ width: 140 }}
          size="small"
        />
        <Input.Search
          placeholder="Search action / selector / target"
          allowClear
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          style={{ width: 260 }}
          size="small"
        />
        <Button size="small" type="primary" icon={<ReloadOutlined />} onClick={loadList}>
          Refresh
        </Button>
      </Space>

      <Table
        columns={columns}
        dataSource={filteredList}
        rowKey="Id"
        loading={loading}
        size="small"
        pagination={{ pageSize: 20, showSizeChanger: true }}
        scroll={{ x: 1400 }}
        locale={{ emptyText: <Empty description="No learned capabilities yet" /> }}
        expandable={{
          expandedRowRender: (record: CapabilityLearnedEntity) => (
            <div style={{ padding: '8px 16px', background: '#fafafa' }}>
              <Row gutter={16}>
                <Col span={12}>
                  <strong>IntentHintJson:</strong>
                  <pre className={styles.jsonBlock}>{prettyJson(record.IntentHintJson)}</pre>
                </Col>
                <Col span={12}>
                  <strong>ElementFeatures:</strong>
                  <pre className={styles.jsonBlock}>{prettyJson(record.ElementFeatures)}</pre>
                  {record.TemplateSnippet && (
                    <>
                      <strong style={{ marginTop: 8, display: 'block' }}>TemplateSnippet:</strong>
                      <pre className={styles.jsonBlock} style={{ borderLeftColor: '#722ed1' }}>
                        {record.TemplateSnippet}
                      </pre>
                    </>
                  )}
                </Col>
              </Row>
            </div>
          ),
          rowExpandable: (record: CapabilityLearnedEntity) =>
            !!(record.IntentHintJson || record.ElementFeatures || record.TemplateSnippet),
        }}
      />
    </div>
  );
};

// ─── Tab 2: Discovered Gaps ─────────────────────────────────────────

interface GapTabProps {
  projectFilter: string;
}

const GapTab: React.FC<GapTabProps> = ({ projectFilter }) => {
  const [loading, setLoading] = useState(false);
  const [list, setList] = useState<CapabilityGapEntity[]>([]);
  const [gapTypeFilter, setGapTypeFilter] = useState<number>(0);
  const [statusFilter, setStatusFilter] = useState<string>('open');
  const [resolvingId, setResolvingId] = useState<number | null>(null);

  const loadList = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getCapabilityGapList(projectFilter || undefined, statusFilter || undefined);
      if (res?.Tag === 1) {
        setList(res.Data || []);
      } else {
        message.error(res?.Message || 'Failed to load capability gaps');
      }
    } catch (e: unknown) {
      const err = e as { message?: string };
      message.error(err?.message || 'Failed to load capability gaps');
    } finally {
      setLoading(false);
    }
  }, [projectFilter, statusFilter]);

  useEffect(() => {
    loadList();
  }, [loadList]);

  const handleResolve = async (id: number) => {
    setResolvingId(id);
    try {
      const res = await resolveCapabilityGap(id);
      if (res?.Tag === 1) {
        message.success('Marked as resolved');
        loadList();
      } else {
        message.error(res?.Message || 'Failed to resolve');
      }
    } catch (e: unknown) {
      const err = e as { message?: string };
      message.error(err?.message || 'Failed to resolve');
    } finally {
      setResolvingId(null);
    }
  };

  const filteredList = useMemo(() => {
    if (gapTypeFilter === 0) return list;
    return list.filter((r) => r.GapType === gapTypeFilter);
  }, [list, gapTypeFilter]);

  const stats = useMemo(() => {
    const total = list.length;
    const open = list.filter((r) => r.Status === 'open').length;
    const resolved = list.filter((r) => r.Status === 'resolved').length;
    const occurrences = list.reduce((s, r) => s + (r.OccurrenceCount || 0), 0);
    return { total, open, resolved, occurrences };
  }, [list]);

  const columns: ColumnsType<CapabilityGapEntity> = [
    {
      title: 'Project',
      dataIndex: 'Project',
      width: 100,
      render: (v: string) => <Tag color="blue">{v || '-'}</Tag>,
    },
    { title: 'Context', dataIndex: 'Context', width: 110 },
    {
      title: 'Action',
      dataIndex: 'Action',
      width: 100,
      render: (v: string) => (v ? <Tag color="red">{v}</Tag> : '-'),
    },
    { title: 'TargetType', dataIndex: 'TargetType', width: 110 },
    {
      title: 'GapType',
      dataIndex: 'GapType',
      width: 170,
      render: (v: number) => {
        const meta = GAP_TYPE_META[v];
        return meta ? <Tag color={meta.color}>{v} = {meta.label}</Tag> : <Tag>{v}</Tag>;
      },
    },
    {
      title: 'ErrorPattern',
      dataIndex: 'ErrorPattern',
      width: 200,
      ellipsis: true,
      render: (v: string) =>
        v ? (
          <Tooltip title={v}>
            <span style={{ color: '#8c8c8c' }}>{v}</span>
          </Tooltip>
        ) : (
          '-'
        ),
    },
    {
      title: 'Count',
      dataIndex: 'OccurrenceCount',
      width: 80,
      sorter: (a, b) => (a.OccurrenceCount ?? 0) - (b.OccurrenceCount ?? 0),
      defaultSortOrder: 'descend',
      render: (v: number) => <strong style={{ color: '#ff4d4f' }}>{v || 0}</strong>,
    },
    {
      title: 'Status',
      dataIndex: 'Status',
      width: 100,
      render: (v: string) => <Tag color={v === 'resolved' ? 'green' : 'red'}>{v || 'open'}</Tag>,
    },
    {
      title: 'Actions',
      width: 110,
      fixed: 'right',
      render: (_: unknown, record: CapabilityGapEntity) =>
        record.Status === 'resolved' ? (
          <Tag color="green">resolved</Tag>
        ) : (
          <Button
            size="small"
            type="primary"
            ghost
            icon={<CheckCircleOutlined />}
            loading={resolvingId === record.Id}
            onClick={() => record.Id && handleResolve(record.Id)}
          >
            Resolve
          </Button>
        ),
    },
  ];

  return (
    <div>
      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}>
          <Card size="small">
            <Statistic title="Total Gaps" value={stats.total} />
          </Card>
        </Col>
        <Col span={6}>
          <Card size="small">
            <Statistic title="Open" value={stats.open} valueStyle={{ color: '#ff4d4f' }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card size="small">
            <Statistic title="Resolved" value={stats.resolved} valueStyle={{ color: '#52c41a' }} />
          </Card>
        </Col>
        <Col span={6}>
          <Card size="small">
            <Statistic title="Occurrences" value={stats.occurrences} valueStyle={{ color: '#faad14' }} />
          </Card>
        </Col>
      </Row>

      <Space style={{ marginBottom: 12 }} wrap>
        <Select
          value={gapTypeFilter}
          onChange={setGapTypeFilter}
          options={GAP_TYPE_OPTIONS}
          style={{ width: 200 }}
          size="small"
        />
        <Select
          value={statusFilter}
          onChange={setStatusFilter}
          options={GAP_STATUS_OPTIONS}
          style={{ width: 140 }}
          size="small"
        />
        <Button size="small" type="primary" icon={<ReloadOutlined />} onClick={loadList}>
          Refresh
        </Button>
      </Space>

      <Table
        columns={columns}
        dataSource={filteredList}
        rowKey="Id"
        loading={loading}
        size="small"
        pagination={{ pageSize: 20, showSizeChanger: true }}
        scroll={{ x: 1200 }}
        locale={{ emptyText: <Empty description="No capability gaps detected" /> }}
      />
    </div>
  );
};

// ─── Tab 3: Recording Config (recording.gen.yaml preview) ──────────

interface YamlTabProps {
  projectFilter: string;
}

const YamlTab: React.FC<YamlTabProps> = ({ projectFilter }) => {
  const [loading, setLoading] = useState(false);
  const [list, setList] = useState<CapabilityLearnedEntity[]>([]);

  const loadList = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getCapabilityLearnedList(projectFilter || undefined, undefined);
      if (res?.Tag === 1) {
        setList(res.Data || []);
      } else {
        message.error(res?.Message || 'Failed to load learned capabilities');
      }
    } catch (e: unknown) {
      const err = e as { message?: string };
      message.error(err?.message || 'Failed to load learned capabilities');
    } finally {
      setLoading(false);
    }
  }, [projectFilter]);

  useEffect(() => {
    loadList();
  }, [loadList]);

  /** Sort by occurrence_count descending, prioritize high-frequency selectors */
  const sortedList = useMemo(() => {
    return [...list].sort((a, b) => (b.OccurrenceCount ?? 0) - (a.OccurrenceCount ?? 0));
  }, [list]);

  const yamlText = useMemo(() => buildYamlPreview(sortedList), [sortedList]);

  const yamlColumns: ColumnsType<CapabilityLearnedEntity> = [
    {
      title: 'Selector',
      dataIndex: 'Selector',
      width: 260,
      ellipsis: true,
      render: (v: string) =>
        v ? (
          <Tooltip title={v}>
            <Text code style={{ fontSize: 12 }}>
              {v}
            </Text>
          </Tooltip>
        ) : (
          '-'
        ),
    },
    { title: 'Project', dataIndex: 'Project', width: 100, render: (v: string) => <Tag color="blue">{v || '-'}</Tag> },
    { title: 'Context', dataIndex: 'Context', width: 90 },
    { title: 'Action', dataIndex: 'Action', width: 90, render: (v: string) => (v ? <Tag color="geekblue">{v}</Tag> : '-') },
    {
      title: 'OccurrenceCount',
      dataIndex: 'OccurrenceCount',
      width: 140,
      sorter: (a, b) => (a.OccurrenceCount ?? 0) - (b.OccurrenceCount ?? 0),
      defaultSortOrder: 'descend',
      render: (v: number) => <strong style={{ color: '#faad14' }}>{v || 0}</strong>,
    },
    {
      title: 'Confidence',
      dataIndex: 'Confidence',
      width: 140,
      render: (v: number) => (
        <Progress
          percent={Math.round(Number(v ?? 0) * 100)}
          size="small"
          status={confidenceStatus(v)}
          format={(p) => <span style={{ color: confidenceColor(v) }}>{p}%</span>}
        />
      ),
    },
    {
      title: 'LastSeen',
      dataIndex: 'LastUsedAt',
      width: 160,
      render: (v: string) => (v ? new Date(v).toLocaleString() : '-'),
    },
  ];

  return (
    <div>
      <Space style={{ marginBottom: 12 }}>
        <Button size="small" type="primary" icon={<ReloadOutlined />} onClick={loadList}>
          Refresh
        </Button>
        <Text type="secondary" style={{ fontSize: 12 }}>
          Derived from CapabilityLearned table (recording.gen.yaml has no standalone API; the frontend generates the preview from sedimented selector data)
        </Text>
      </Space>

      {loading ? (
        <div style={{ textAlign: 'center', padding: 60 }}>
          <Spin />
        </div>
      ) : sortedList.length === 0 ? (
        <Empty description="No recorded selectors yet" />
      ) : (
        <Row gutter={16}>
          <Col span={12}>
            <Card
              size="small"
              title={
                <span>
                  <BookOutlined /> YAML Preview ({sortedList.length} selectors)
                </span>
              }
            >
              <pre className={styles.yamlBlock}>{yamlText}</pre>
            </Card>
          </Col>
          <Col span={12}>
            <Card
              size="small"
              title={
                <span>
                  <ThunderboltOutlined /> Selector List
                </span>
              }
            >
              <Table
                columns={yamlColumns}
                dataSource={sortedList}
                rowKey="Id"
                size="small"
                pagination={{ pageSize: 15 }}
                scroll={{ x: 1000 }}
                locale={{ emptyText: <Empty description="No selectors" /> }}
              />
            </Card>
          </Col>
        </Row>
      )}
    </div>
  );
};

// ─── Main page ──────────────────────────────────────────────────────

const CapabilityInsights: React.FC = () => {
  const [activeTab, setActiveTab] = useState('learned');
  const [projectFilter, setProjectFilter] = useState<string>('');

  return (
    <div className={styles.container}>
      <div className={styles.header}>
        <Title level={4} style={{ marginBottom: 4 }}>
          <ThunderboltOutlined style={{ color: '#722ed1' }} /> Capability Insights
        </Title>
        <Paragraph type="secondary" style={{ marginBottom: 12 }}>
          Sedimented semantic definition results: learned capabilities, discovered gaps, recording config.
          <Text type="secondary" style={{ marginLeft: 8 }}>
            (Related spec: stepwise-sedimentation/spec.md §3.1 / §7.6)
          </Text>
        </Paragraph>
        <Space>
          <Text type="secondary">Project:</Text>
          <Select
            value={projectFilter}
            onChange={setProjectFilter}
            options={PROJECT_OPTIONS}
            style={{ width: 200 }}
            size="small"
          />
        </Space>
      </div>

      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        type="card"
        items={[
          {
            key: 'learned',
            label: (
              <span>
                <CheckCircleOutlined /> Learned Capabilities
              </span>
            ),
            children: <LearnedTab projectFilter={projectFilter} />,
          },
          {
            key: 'gap',
            label: (
              <span>
                <WarningOutlined /> Discovered Gaps
              </span>
            ),
            children: <GapTab projectFilter={projectFilter} />,
          },
          {
            key: 'yaml',
            label: (
              <span>
                <BookOutlined /> Recording Config (recording.gen.yaml)
              </span>
            ),
            children: <YamlTab projectFilter={projectFilter} />,
          },
          {
            key: 'manifest',
            label: (
              <span>
                <CodeSandboxOutlined /> Helper Manifest
              </span>
            ),
            children: <HelperManifestTab />,
          },
        ]}
      />
    </div>
  );
};

export default CapabilityInsights;
