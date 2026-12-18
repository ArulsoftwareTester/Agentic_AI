import React, { useEffect, useMemo, useState, useCallback } from 'react';
import {
  Button,
  Card,
  Col,
  Empty,
  Input,
  Row,
  Select,
  Space,
  Spin,
  Statistic,
  Table,
  Tag,
  Tooltip,
  Typography,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table/interface';
import {
  ReloadOutlined,
  CheckCircleOutlined,
  BranchesOutlined,
  DisconnectOutlined,
  CopyOutlined,
  WarningOutlined,
  ThunderboltOutlined,
  StopOutlined,
} from '@ant-design/icons';
import {
  getHelperManifest,
  refreshHelperManifest,
  type HelperManifestEntry,
  type HelperManifestResponse,
} from '@/api/helperManifest';

const { Text, Paragraph } = Typography;

/* ============================================================
 * HelperManifestTab.tsx - P7 Helper Manifest tab
 *
 * Displays the helper-function inventory across all project templates.
 *   - Stats row: total / shared / overridden / orphan / templates / duplicates / dead
 *   - Filter tabs: All / Shared / Overridden / Orphan / Duplicates / Dead
 *   - Search + project filter + sort
 *   - Expandable rows showing defined_in / used_by / duplicated_in
 *
 * Data source: MCP /api2/helper-manifest (regenerated on each MCP startup).
 * ============================================================ */

type FilterKey = 'all' | 'shared' | 'overridden' | 'orphan' | 'duplicate' | 'dead';
type SortKey = 'name' | 'usage' | 'projects';

interface DerivedHelper extends HelperManifestEntry {
  isShared: boolean;
  isOrphan: boolean;
  isDuplicate: boolean;
  projectCount: number;
}

const FILTER_TABS: { key: FilterKey; label: string; icon: React.ReactNode }[] = [
  { key: 'all', label: 'All', icon: <ThunderboltOutlined /> },
  { key: 'shared', label: 'Shared', icon: <CheckCircleOutlined /> },
  { key: 'overridden', label: 'Overridden', icon: <BranchesOutlined /> },
  { key: 'orphan', label: 'Orphan', icon: <DisconnectOutlined /> },
  { key: 'duplicate', label: 'Duplicates', icon: <CopyOutlined /> },
  { key: 'dead', label: 'Dead', icon: <StopOutlined /> },
];

const SORT_OPTIONS = [
  { label: 'Sort: Name (A-Z)', value: 'name' as SortKey },
  { label: 'Sort: Usage (desc)', value: 'usage' as SortKey },
  { label: 'Sort: Projects (desc)', value: 'projects' as SortKey },
];

const TAG_COLOR: Record<string, string> = {
  shared: 'green',
  overridden: 'orange',
  orphan: 'red',
  duplicate: 'purple',
  dead: 'magenta',
  projects: 'cyan',
};

function extractProjectKey(file: string): string {
  // e.g., "oneforma._legacy_compat" -> "oneforma"
  return file.split('.')[0];
}

function renderFileChips(files: string[]): React.ReactNode {
  if (!files || files.length === 0) {
    return <Text type="secondary" italic>—</Text>;
  }
  return (
    <Space size={[4, 4]} wrap>
      {files.map((f) => (
        <Tag key={f} color={TAG_COLOR.projects} style={{ fontFamily: 'monospace' }}>
          {f}
        </Tag>
      ))}
    </Space>
  );
}

const HelperManifestTab: React.FC = () => {
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [data, setData] = useState<HelperManifestResponse | null>(null);
  const [filter, setFilter] = useState<FilterKey>('all');
  const [project, setProject] = useState<string>('all');
  const [sort, setSort] = useState<SortKey>('name');
  const [search, setSearch] = useState('');
  const [expandedRowKeys, setExpandedRowKeys] = useState<React.Key[]>([]);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getHelperManifest();
      setData(res);
    } catch (e: unknown) {
      const err = e as { message?: string };
      message.error(err?.message || 'Failed to load helper manifest from MCP');
    } finally {
      setLoading(false);
    }
  }, []);

  /** Re-scan templates on MCP and reload. Different from loadData: this calls
   * POST /api2/helper-manifest/refresh which rewrites helper_manifest.json on
   * disk (picks up template edits without restarting MCP). */
  const handleRefresh = useCallback(async () => {
    setRefreshing(true);
    try {
      const res = await refreshHelperManifest();
      setData(res);
      message.success(`Manifest refreshed (${res?.stats?.total_helpers ?? 0} helpers, ${res?.stats?.total_duplicates ?? 0} duplicates)`);
    } catch (e: unknown) {
      const err = e as { message?: string };
      message.error(err?.message || 'Failed to refresh manifest (is MCP running on 8002?)');
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  /** Derive flags from raw manifest entries. */
  const derivedHelpers: DerivedHelper[] = useMemo(() => {
    if (!data?.manifest?.helpers) return [];
    return data.manifest.helpers.map((h) => {
      const allFiles = (h.defined_in || []).concat(h.used_by || [], h.duplicated_in || []);
      const projects = new Set(allFiles.map(extractProjectKey));
      return {
        ...h,
        isShared: (h.used_by || []).length >= 2,
        isOrphan: (h.used_by || []).length === 0,
        isDuplicate: (h.duplicated_in || []).length > 0,
        projectCount: projects.size,
      };
    });
  }, [data]);

  /** Project list derived from data. */
  const projectOptions = useMemo(() => {
    const set = new Set<string>();
    derivedHelpers.forEach((h) => {
      (h.defined_in || []).forEach((f) => set.add(extractProjectKey(f)));
      (h.used_by || []).forEach((f) => set.add(extractProjectKey(f)));
      (h.duplicated_in || []).forEach((f) => set.add(extractProjectKey(f)));
    });
    return [
      { label: `All projects (${set.size})`, value: 'all' },
      ...Array.from(set).sort().map((p) => ({ label: p, value: p })),
    ];
  }, [derivedHelpers]);

  /** Filter + sort pipeline. */
  const filteredList = useMemo(() => {
    let list = derivedHelpers.slice();
    if (filter === 'shared') list = list.filter((h) => h.isShared);
    else if (filter === 'overridden') list = list.filter((h) => h.has_override);
    else if (filter === 'orphan') list = list.filter((h) => h.isOrphan);
    else if (filter === 'duplicate') list = list.filter((h) => h.isDuplicate);
    else if (filter === 'dead') list = list.filter((h) => h.dead_code);

    if (project !== 'all') {
      list = list.filter((h) =>
        (h.defined_in || []).some((f) => extractProjectKey(f) === project) ||
        (h.used_by || []).some((f) => extractProjectKey(f) === project) ||
        (h.duplicated_in || []).some((f) => extractProjectKey(f) === project)
      );
    }

    if (search.trim()) {
      const q = search.trim().toLowerCase();
      list = list.filter((h) =>
        h.name.toLowerCase().includes(q) ||
        (h.defined_in || []).some((f) => f.toLowerCase().includes(q)) ||
        (h.used_by || []).some((f) => f.toLowerCase().includes(q))
      );
    }

    if (sort === 'name') list.sort((a, b) => a.name.localeCompare(b.name));
    else if (sort === 'usage') list.sort((a, b) => (b.used_by?.length || 0) - (a.used_by?.length || 0));
    else if (sort === 'projects') list.sort((a, b) => b.projectCount - a.projectCount);

    return list;
  }, [derivedHelpers, filter, project, search, sort]);

  /** Counts for filter tabs. */
  const counts = useMemo(() => {
    return {
      all: derivedHelpers.length,
      shared: derivedHelpers.filter((h) => h.isShared).length,
      overridden: derivedHelpers.filter((h) => h.has_override).length,
      orphan: derivedHelpers.filter((h) => h.isOrphan).length,
      duplicate: derivedHelpers.filter((h) => h.isDuplicate).length,
      dead: derivedHelpers.filter((h) => h.dead_code).length,
    } as Record<FilterKey, number>;
  }, [derivedHelpers]);

  const stats = data?.stats;

  const columns: ColumnsType<DerivedHelper> = [
    {
      title: 'Name',
      dataIndex: 'name',
      key: 'name',
      width: 280,
      render: (name: string) => (
        <Text code style={{ fontFamily: 'monospace' }}>{name}</Text>
      ),
    },
    {
      title: 'Defined in',
      dataIndex: 'defined_in',
      key: 'defined_in',
      render: (files: string[]) => renderFileChips(files),
    },
    {
      title: 'Used by',
      dataIndex: 'used_by',
      key: 'used_by',
      render: (files: string[]) => renderFileChips(files),
    },
    {
      title: 'Flags',
      key: 'flags',
      width: 220,
      render: (_, record) => {
        const tags: React.ReactNode[] = [];
        if (record.isShared) tags.push(<Tag key="sh" color={TAG_COLOR.shared}>SHARED</Tag>);
        if (record.has_override) tags.push(<Tag key="ov" color={TAG_COLOR.overridden}>OVERRIDE</Tag>);
        if (record.isOrphan) tags.push(<Tag key="or" color={TAG_COLOR.orphan}>ORPHAN</Tag>);
        if (record.isDuplicate) tags.push(<Tag key="du" color={TAG_COLOR.duplicate}>DUPLICATE</Tag>);
        if (record.dead_code) tags.push(<Tag key="dc" color={TAG_COLOR.dead}>DEAD</Tag>);
        return <Space size={[4, 4]} wrap>{tags}</Space>;
      },
    },
    {
      title: 'Projects',
      key: 'projectCount',
      width: 90,
      align: 'center',
      sorter: (a, b) => a.projectCount - b.projectCount,
      render: (_v: number, record) => (
        <Tooltip title={`${new Set((record.defined_in || []).concat(record.used_by || []).map(extractProjectKey)).size} projects`}>
          <Tag color={TAG_COLOR.projects}>{record.projectCount}</Tag>
        </Tooltip>
      ),
    },
  ];

  const expandedRowRender = (record: DerivedHelper) => (
    <div style={{ padding: '12px 24px', background: '#fafafa' }}>
      <Row gutter={16}>
        <Col span={8}>
          <Paragraph style={{ marginBottom: 4 }}>
            <Text strong>Defined in</Text> ({(record.defined_in || []).length})
          </Paragraph>
          {renderFileChips(record.defined_in)}
        </Col>
        <Col span={8}>
          <Paragraph style={{ marginBottom: 4 }}>
            <Text strong>Used by</Text> ({(record.used_by || []).length})
          </Paragraph>
          {renderFileChips(record.used_by)}
        </Col>
        <Col span={8}>
          <Paragraph style={{ marginBottom: 4 }}>
            <Text strong>Duplicated in</Text> ({(record.duplicated_in || []).length})
          </Paragraph>
          {renderFileChips(record.duplicated_in)}
        </Col>
      </Row>
      {(record.signature || record.docstring || record.loc) && (
        <Row gutter={16} style={{ marginTop: 8 }}>
          {record.signature && (
            <Col span={12}>
              <Text type="secondary" style={{ fontSize: 12 }}>Signature: </Text>
              <Text code style={{ fontFamily: 'monospace', fontSize: 12 }}>{record.signature}</Text>
            </Col>
          )}
          {record.loc != null && (
            <Col>
              <Text type="secondary" style={{ fontSize: 12 }}>LOC: {record.loc}</Text>
            </Col>
          )}
        </Row>
      )}
      {record.docstring && (
        <Paragraph style={{ marginTop: 8, marginBottom: 0 }}>
          <Text type="secondary" style={{ fontSize: 12 }}>Docstring: </Text>
          <Text italic style={{ fontSize: 12 }}>{record.docstring}</Text>
        </Paragraph>
      )}
    </div>
  );

  return (
    <div style={{ paddingTop: 12 }}>
      {/* Stats row */}
      <Row gutter={12} style={{ marginBottom: 16 }}>
        <Col span={6}>
          <Card size="small" style={{ borderLeft: '3px solid #722ed1' }}>
            <Statistic
              title={<><ThunderboltOutlined /> Total Helpers</>}
              value={stats?.total_helpers ?? '—'}
            />
          </Card>
        </Col>
        <Col span={6}>
          <Card size="small" style={{ borderLeft: '3px solid #52c41a' }}>
            <Statistic
              title={<><CheckCircleOutlined /> Shared (≥2 projects)</>}
              value={stats?.shared_helpers ?? '—'}
            />
          </Card>
        </Col>
        <Col span={6}>
          <Card size="small" style={{ borderLeft: '3px solid #fa8c16' }}>
            <Statistic
              title={<><BranchesOutlined /> Overridden</>}
              value={stats?.overridden_helpers ?? '—'}
            />
          </Card>
        </Col>
        <Col span={6}>
          <Card size="small" style={{ borderLeft: '3px solid #f5222d' }}>
            <Statistic
              title={<><DisconnectOutlined /> Orphan (unused)</>}
              value={stats?.orphan_helpers ?? '—'}
            />
          </Card>
        </Col>
      </Row>
      <Row gutter={12} style={{ marginBottom: 16 }}>
        <Col span={8}>
          <Card size="small" style={{ borderLeft: '3px solid #13c2c2' }}>
            <Statistic
              title={<><ThunderboltOutlined /> Templates</>}
              value={stats?.total_templates ?? '—'}
            />
          </Card>
        </Col>
        <Col span={8}>
          <Card size="small" style={{ borderLeft: '3px solid #eb2f96' }}>
            <Statistic
              title={<><CopyOutlined /> Duplicate Groups</>}
              value={stats?.total_duplicates ?? '—'}
            />
          </Card>
        </Col>
        <Col span={8}>
          <Card size="small" style={{ borderLeft: '3px solid #fa541c' }}>
            <Statistic
              title={<><WarningOutlined /> Dead Code Candidates</>}
              value={stats?.total_dead_code ?? '—'}
            />
          </Card>
        </Col>
      </Row>

      {/* Control bar */}
      <div style={{ marginBottom: 12, display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <Space size={[4, 4]} wrap>
          {FILTER_TABS.map((t) => (
            <Button
              key={t.key}
              size="small"
              type={filter === t.key ? 'primary' : 'default'}
              onClick={() => setFilter(t.key)}
              style={{ borderRadius: 999 }}
            >
              {t.icon} {t.label} <span style={{ opacity: 0.8 }}>({counts[t.key] ?? 0})</span>
            </Button>
          ))}
        </Space>
        <div style={{ flex: 1 }} />
        <Select
          size="small"
          style={{ width: 200 }}
          value={project}
          onChange={setProject}
          options={projectOptions}
        />
        <Select
          size="small"
          style={{ width: 180 }}
          value={sort}
          onChange={setSort}
          options={SORT_OPTIONS}
        />
        <Input.Search
          size="small"
          allowClear
          placeholder="Search helper name..."
          style={{ width: 240 }}
          onChange={(e) => setSearch(e.target.value)}
        />
        <a
          onClick={async (e) => {
            e.preventDefault();
            await handleRefresh();
          }}
          style={{ fontSize: 12, opacity: refreshing ? 0.6 : 1, pointerEvents: refreshing ? 'none' : 'auto' }}
        >
          <ReloadOutlined spin={refreshing} /> {refreshing ? 'Refreshing...' : 'Refresh Manifest'}
        </a>
      </div>

      {/* Table */}
      {loading ? (
        <div style={{ textAlign: 'center', padding: 60 }}>
          <Spin tip="Loading helper manifest from MCP..." />
        </div>
      ) : (
        <Table<DerivedHelper>
          columns={columns}
          dataSource={filteredList}
          rowKey="name"
          size="small"
          pagination={{ pageSize: 20, showSizeChanger: true, pageSizeOptions: ['10', '20', '50', '100'] }}
          expandable={{
            expandedRowRender,
            expandedRowKeys,
            onExpandedRowsChange: (keys) => setExpandedRowKeys([...keys]),
            rowExpandable: () => true,
          }}
          locale={{
            emptyText: <Empty description="No helpers match the current filters" />,
          }}
        />
      )}

      <Paragraph style={{ marginTop: 12, marginBottom: 0 }} type="secondary">
        Sourced live from <Text code>MCP /api2/helper-manifest</Text>.
        Manifest is regenerated on each MCP restart (P7 builder scans all project templates at startup).
      </Paragraph>
    </div>
  );
};

export default HelperManifestTab;
