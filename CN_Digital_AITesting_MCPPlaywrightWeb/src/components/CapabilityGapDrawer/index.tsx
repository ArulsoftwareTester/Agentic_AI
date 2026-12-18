import React, { useEffect, useState, useCallback } from 'react';
import { Drawer, Button, Table, Tag, Space, Tooltip, message, Tabs, Input, Empty, Spin, Statistic, Row, Col, Card, Modal } from 'antd';
import {
  ReloadOutlined,
  CheckCircleOutlined,
  UndoOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';
import type { CapabilityGapEntity } from '@/api/capabilityGap';
import {
  getCapabilityGapList,
  resolveCapabilityGap,
  reopenCapabilityGap,
  getMcpCapabilityGaps,
  resetMcpCapabilityGaps,
  resolveBatchCapabilityGaps,
} from '@/api/capabilityGap';

interface CapabilityGapDrawerProps {
  open: boolean;
  onClose: () => void;
}

/** 项目颜色映射 */
const PROJECT_COLOR: Record<string, string> = {
  flow: 'blue',
  oneforma: 'green',
  intune: 'purple',
  wcx: 'orange',
  unknown: 'default',
};

/**
 * P1b-CapGap: 兜底 project 颜色映射。
 * 后端旧数据可能是 "pid_990310540716810240" 格式，前端无法直接映射。
 * 兜底策略：pid_ 前缀的视为 default（灰色），未知的也视为 default。
 */
function getProjectColor(project: string | undefined): string {
  if (!project) return 'default';
  if (PROJECT_COLOR[project]) return PROJECT_COLOR[project];
  /* pid_ 前缀（旧数据）或其他未知项目 → 灰色兜底 */
  return 'default';
}

/**
 * P1b-CapGap: 显示用 project 标签。
 * 旧数据 "pid_xxx" 截断显示为 "pid"，避免长 ID 撑爆列宽。
 */
function getProjectLabel(project: string | undefined): string {
  if (!project) return '-';
  if (project.startsWith('pid_')) return 'pid';
  return project;
}

const CapabilityGapDrawer: React.FC<CapabilityGapDrawerProps> = ({ open, onClose }) => {
  const [activeTab, setActiveTab] = useState<'db' | 'mcp'>('db');
  const [loading, setLoading] = useState(false);
  const [list, setList] = useState<CapabilityGapEntity[]>([]);
  const [mcpData, setMcpData] = useState<{ aggregated: Record<string, Record<string, number>>; recent: any[] } | null>(null);
  const [projectFilter, setProjectFilter] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<string>('open');
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const [batchResolving, setBatchResolving] = useState(false);

  /** 加载 DB 缺口列表 */
  const loadDbList = useCallback(async () => {
    setLoading(true);
    try {
      const res = await getCapabilityGapList(projectFilter || undefined, statusFilter || undefined);
      if (res?.Tag === 1) {
        setList(res.Data || []);
      } else {
        message.error(res?.Message || 'Failed to load capability gaps');
      }
    } catch (e: any) {
      message.error(e?.message || 'Failed to load capability gaps');
    } finally {
      setLoading(false);
    }
  }, [projectFilter, statusFilter]);

  /** 加载 MCP 内存缺口 */
  const loadMcpData = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getMcpCapabilityGaps();
      setMcpData(data);
    } catch (e: any) {
      message.error(e?.message || 'MCP Server unreachable (port 8002)');
      setMcpData(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    if (activeTab === 'db') {
      loadDbList();
    } else {
      loadMcpData();
    }
  }, [open, activeTab, loadDbList, loadMcpData]);

  /** 标记已解决 */
  const handleResolve = async (id: number) => {
    try {
      const res = await resolveCapabilityGap(id);
      if (res?.Tag === 1) {
        message.success('Marked as resolved');
        loadDbList();
      } else {
        message.error(res?.Message || 'Failed to resolve');
      }
    } catch (e: any) {
      message.error(e?.message || 'Failed to resolve');
    }
  };

  /** 重新打开 */
  const handleReopen = async (id: number) => {
    try {
      const res = await reopenCapabilityGap(id);
      if (res?.Tag === 1) {
        message.success('Reopened');
        loadDbList();
      } else {
        message.error(res?.Message || 'Failed to reopen');
      }
    } catch (e: any) {
      message.error(e?.message || 'Failed to reopen');
    }
  };

  /** P1a: 批量标记选中行为已解决 */
  const handleBatchResolve = () => {
    if (selectedRowKeys.length === 0) {
      message.warning('请先选择要批量标记的记录');
      return;
    }
    Modal.confirm({
      title: `批量标记 ${selectedRowKeys.length} 条记录为已解决？`,
      content: '将按选中记录的共同 (Project, Context, Action) 匹配并 resolve 所有 open 记录。仅影响 BuilderFailure 类型。',
      okText: '确认批量 Resolve',
      cancelText: '取消',
      onOk: async () => {
        setBatchResolving(true);
        try {
          /* 取选中行的 project/context/action 作为批量条件 */
          const selectedRows = list.filter(r => selectedRowKeys.includes(r.Id!));
          const project = selectedRows[0]?.Project;
          const context = selectedRows[0]?.Context;
          const action = selectedRows[0]?.Action;
          const res = await resolveBatchCapabilityGaps({
            Project: project,
            Context: context,
            Action: action,
            GapType: 2, /* 仅 BuilderFailure */
          });
          if (res?.Tag === 1) {
            message.success(`批量标记成功，共 resolve ${res.Data} 条记录`);
            setSelectedRowKeys([]);
            loadDbList();
          } else {
            message.error(res?.Message || '批量标记失败');
          }
        } catch (e: any) {
          message.error(e?.message || '批量标记失败');
        } finally {
          setBatchResolving(false);
        }
      },
    });
  };

  /** 重置 MCP 内存 */
  const handleResetMcp = async () => {
    try {
      await resetMcpCapabilityGaps();
      message.success('MCP memory cleared');
      loadMcpData();
    } catch (e: any) {
      message.error(e?.message || 'Failed to reset');
    }
  };

  /** 统计数据 */
  const stats = React.useMemo(() => {
    const totalGaps = list.length;
    const totalOccurrence = list.reduce((sum, g) => sum + (g.OccurrenceCount || 0), 0);
    const openCount = list.filter(g => g.Status === 'open').length;
    const resolvedCount = list.filter(g => g.Status === 'resolved').length;
    return { totalGaps, totalOccurrence, openCount, resolvedCount };
  }, [list]);

  const dbColumns = [
    {
      title: 'Project',
      dataIndex: 'Project',
      width: 100,
      render: (v: string) => <Tag color={getProjectColor(v)}>{getProjectLabel(v)}</Tag>,
    },
    { title: 'Context', dataIndex: 'Context', width: 140 },
    {
      title: 'Action',
      dataIndex: 'Action',
      width: 100,
      render: (v: string) => <Tag color="red">{v}</Tag>,
    },
    { title: 'TargetType', dataIndex: 'TargetType', width: 110 },
    {
      title: 'ErrorPattern',
      dataIndex: 'ErrorPattern',
      width: 200,
      ellipsis: true,
      render: (v: string) => v ? <Tooltip title={v}><span style={{ color: '#8c8c8c' }}>{v}</span></Tooltip> : '-',
    },
    {
      title: 'RootCause',
      dataIndex: 'RootCauseCode',
      width: 110,
      render: (v: string) => v ? <Tag color={v === 'TIMEOUT' ? 'orange' : v === 'ELEMENT_NOT_FOUND' ? 'red' : 'default'}>{v}</Tag> : '-',
    },
    {
      title: 'Count',
      dataIndex: 'OccurrenceCount',
      width: 80,
      sorter: (a: CapabilityGapEntity, b: CapabilityGapEntity) => (a.OccurrenceCount || 0) - (b.OccurrenceCount || 0),
      defaultSortOrder: 'descend' as const,
      render: (v: number) => <strong style={{ color: '#ff4d4f' }}>{v || 0}</strong>,
    },
    {
      title: 'Status',
      dataIndex: 'Status',
      width: 90,
      render: (v: string) => <Tag color={v === 'resolved' ? 'green' : 'gold'}>{v || 'open'}</Tag>,
    },
    {
      title: 'LastSeen',
      dataIndex: 'LastSeen',
      width: 160,
      render: (v: string) => v ? new Date(v).toLocaleString() : '-',
    },
    { title: 'RunGuid', dataIndex: 'RunGuid', width: 110, ellipsis: true },
    { title: 'IntentSnippet', dataIndex: 'IntentSnippet', ellipsis: true },
    {
      title: 'Actions',
      width: 100,
      render: (_: any, record: CapabilityGapEntity) =>
        record.Status === 'resolved' ? (
          <Tooltip title="Reopen">
            <Button size="small" icon={<UndoOutlined />} onClick={() => handleReopen(record.Id!)} />
          </Tooltip>
        ) : (
          <Tooltip title="Mark as Resolved">
            <Button size="small" type="primary" ghost icon={<CheckCircleOutlined />} onClick={() => handleResolve(record.Id!)} />
          </Tooltip>
        ),
    },
  ];

  /** MCP 内存聚合表格数据 */
  const mcpAggregatedRows = React.useMemo(() => {
    if (!mcpData?.aggregated) return [];
    const rows: any[] = [];
    for (const [ctx, acts] of Object.entries(mcpData.aggregated)) {
      for (const [act, count] of Object.entries(acts)) {
        rows.push({ key: `${ctx}:${act}`, context: ctx, action: act, count });
      }
    }
    return rows.sort((a, b) => b.count - a.count);
  }, [mcpData]);

  const mcpColumns = [
    { title: 'Context', dataIndex: 'context', width: 160 },
    { title: 'Action', dataIndex: 'action', width: 120, render: (v: string) => <Tag color="red">{v}</Tag> },
    { title: 'Count', dataIndex: 'count', width: 100, sorter: (a: any, b: any) => a.count - b.count, defaultSortOrder: 'descend' as const, render: (v: number) => <strong style={{ color: '#ff4d4f' }}>{v}</strong> },
  ];

  const mcpRecentColumns = [
    { title: 'Context', dataIndex: 'context', width: 140 },
    { title: 'Action', dataIndex: 'action', width: 100, render: (v: string) => <Tag color="red">{v}</Tag> },
    { title: 'TargetType', dataIndex: 'target_type', width: 110 },
    { title: 'TargetText', dataIndex: 'target_text', ellipsis: true },
    { title: 'Count', dataIndex: 'count', width: 80 },
    { title: 'RunGuid', dataIndex: 'run_guid', width: 110, ellipsis: true },
    { title: 'Time', dataIndex: 'timestamp', width: 160, render: (v: string) => v ? new Date(v).toLocaleString() : '-' },
  ];

  return (
    <Drawer
      title={
        <span>
          <ThunderboltOutlined /> Action Gap Detector
        </span>
      }
      placement="right"
      width={1100}
      open={open}
      onClose={onClose}
      extra={
        <Space>
          <Button size="small" icon={<ReloadOutlined />} onClick={() => activeTab === 'db' ? loadDbList() : loadMcpData()}>
            Refresh
          </Button>
          {activeTab === 'mcp' && (
            <Button size="small" danger icon={<ReloadOutlined />} onClick={handleResetMcp}>
              Reset Memory
            </Button>
          )}
        </Space>
      }
    >
      <Tabs
        activeKey={activeTab}
        onChange={(k) => setActiveTab(k as 'db' | 'mcp')}
        items={[
          {
            key: 'db',
            label: 'Persistent (DB)',
            children: (
              <>
                <Row gutter={16} style={{ marginBottom: 16 }}>
                  <Col span={6}>
                    <Card size="small"><Statistic title="Total Gaps" value={stats.totalGaps} /></Card>
                  </Col>
                  <Col span={6}>
                    <Card size="small"><Statistic title="Open" value={stats.openCount} valueStyle={{ color: '#faad14' }} /></Card>
                  </Col>
                  <Col span={6}>
                    <Card size="small"><Statistic title="Resolved" value={stats.resolvedCount} valueStyle={{ color: '#52c41a' }} /></Card>
                  </Col>
                  <Col span={6}>
                    <Card size="small"><Statistic title="Total Occurrences" value={stats.totalOccurrence} valueStyle={{ color: '#ff4d4f' }} /></Card>
                  </Col>
                </Row>
                <Space style={{ marginBottom: 12 }}>
                  <Input
                    placeholder="Filter by project (e.g. flow)"
                    allowClear
                    value={projectFilter}
                    onChange={(e) => setProjectFilter(e.target.value)}
                    style={{ width: 200 }}
                  />
                  <Input
                    placeholder="Status (open/resolved)"
                    allowClear
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value)}
                    style={{ width: 160 }}
                  />
                  <Button type="primary" size="small" onClick={loadDbList}>Search</Button>
                  <Tooltip title="批量标记选中行为已解决（按 Project+Context+Action 匹配）">
                    <Button
                      size="small"
                      type="primary"
                      ghost
                      icon={<CheckCircleOutlined />}
                      onClick={handleBatchResolve}
                      disabled={selectedRowKeys.length === 0}
                      loading={batchResolving}
                    >
                      批量 Resolve ({selectedRowKeys.length})
                    </Button>
                  </Tooltip>
                </Space>
                <Table
                  columns={dbColumns}
                  dataSource={list}
                  rowKey="Id"
                  loading={loading}
                  size="small"
                  rowSelection={{
                    selectedRowKeys,
                    onChange: (keys) => setSelectedRowKeys(keys),
                  }}
                  pagination={{ pageSize: 20, showSizeChanger: true }}
                  scroll={{ x: 1300 }}
                  locale={{ emptyText: <Empty description="No capability gaps detected" /> }}
                  expandable={{
                    expandedRowRender: (record: CapabilityGapEntity) => (
                      <div style={{ padding: '8px 16px', background: '#fafafa' }}>
                        {record.PageUrl && (
                          <div style={{ marginBottom: 8 }}>
                            <strong>Page URL:</strong>{' '}
                            <a href={record.PageUrl} target="_blank" rel="noreferrer" style={{ color: '#1890ff' }}>
                              {record.PageUrl}
                            </a>
                          </div>
                        )}
                        {record.DomSummary && (
                          <div style={{ marginBottom: 8 }}>
                            <strong>DOM Summary:</strong>
                            <pre style={{ background: '#f5f5f5', padding: 8, margin: '4px 0', fontSize: 12, maxHeight: 120, overflow: 'auto' }}>
                              {record.DomSummary}
                            </pre>
                          </div>
                        )}
                        {record.FailedScript && (
                          <div>
                            <strong>Failed Script:</strong>
                            <pre style={{ background: '#fff7e6', padding: 8, margin: '4px 0', fontSize: 12, maxHeight: 200, overflow: 'auto', borderLeft: '3px solid #faad14' }}>
                              {record.FailedScript}
                            </pre>
                          </div>
                        )}
                        {!record.PageUrl && !record.DomSummary && !record.FailedScript && (
                          <span style={{ color: '#bfbfbf' }}>No diagnostic snapshot (P8-DiagRich fields empty — failure occurred before this feature was added)</span>
                        )}
                      </div>
                    ),
                    rowExpandable: (record: CapabilityGapEntity) =>
                      !!(record.PageUrl || record.DomSummary || record.FailedScript),
                  }}
                />
              </>
            ),
          },
          {
            key: 'mcp',
            label: 'Live Memory (MCP)',
            children: loading ? (
              <div style={{ textAlign: 'center', padding: 60 }}><Spin /></div>
            ) : !mcpData ? (
              <Empty description="MCP Server unreachable (port 8002)" />
            ) : (
              <Tabs
                items={[
                  {
                    key: 'agg',
                    label: `Aggregated (${mcpAggregatedRows.length})`,
                    children: (
                      <Table
                        columns={mcpColumns}
                        dataSource={mcpAggregatedRows}
                        rowKey="key"
                        size="small"
                        pagination={{ pageSize: 20 }}
                        locale={{ emptyText: <Empty description="No gaps in MCP memory" /> }}
                      />
                    ),
                  },
                  {
                    key: 'recent',
                    label: `Recent (${mcpData.recent?.length || 0})`,
                    children: (
                      <Table
                        columns={mcpRecentColumns}
                        dataSource={(mcpData.recent || []).map((r: any, i: number) => ({ ...r, key: i }))}
                        rowKey="key"
                        size="small"
                        pagination={{ pageSize: 20 }}
                        scroll={{ x: 900 }}
                        locale={{ emptyText: <Empty description="No recent gaps" /> }}
                      />
                    ),
                  },
                ]}
              />
            ),
          },
        ]}
      />
    </Drawer>
  );
};

export default CapabilityGapDrawer;
