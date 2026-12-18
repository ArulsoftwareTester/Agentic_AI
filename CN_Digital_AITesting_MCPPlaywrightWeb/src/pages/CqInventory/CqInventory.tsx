import React, { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Alert,
  Button,
  Card,
  Col,
  Drawer,
  Empty,
  Input,
  message,
  Radio,
  Row,
  Select,
  Space,
  Spin,
  Statistic,
  Table,
  Tag,
  Typography,
} from 'antd';
import {
  ArrowLeftOutlined,
  CheckCircleOutlined,
  CodeOutlined,
  FileSearchOutlined,
  ProjectOutlined,
  ReloadOutlined,
  ThunderboltOutlined,
  WarningOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import type {
  CqDetail,
  CqInventoryPayload,
  CqRejectedEntry,
  CqSummary,
  CqSuite,
} from '@/api/cqInventory';
import { getCqInventory } from '@/api/cqInventory';
import { getProjectList } from '@/api/projectApi';

const { Paragraph, Text, Title } = Typography;

/**
 * CqInventory — Competency Question inventory + coverage report page.
 *
 * Spec: harness-runtime-executability-precheck §15.3 + §15.4 (Task 33).
 *
 * Surfaces the CQ layer (L-2 business coverage map) produced by the harness
 * pipeline. Each CQ is a single business question ("Can I create a TestCase?")
 * that must be backed by at least one test case. The coverage report flags
 * CQs with zero matching cases so the user can see where the case library
 * has gaps. The bottom "Quality Gate" section shows rejected CQs (R1-R5).
 *
 * Embedded mode: when `project` prop is provided, the component is rendered
 * as a tab inside OntologyBrowser — the standalone header (back button +
 * project selector) is hidden and the parent's project is used directly.
 */
const CqInventory: React.FC<{ project?: string }> = ({ project: projectProp }) => {
  const [searchParams, setSearchParams] = useSearchParams();
  const urlProject = searchParams.get('project') || '';
  const embedded = !!projectProp;

  const [project, setProject] = useState<string>(projectProp || urlProject || 'testing_coworker');
  const [projectOptions, setProjectOptions] = useState<{ id: string; name: string }[]>([
    { id: '0', name: 'testing_coworker' },
  ]);

  const [loading, setLoading] = useState(false);
  const [payload, setPayload] = useState<CqInventoryPayload | null>(null);
  const [notGenerated, setNotGenerated] = useState(false);

  // Filters
  const [suiteFilter, setSuiteFilter] = useState<string>('__all__');
  const [coverageFilter, setCoverageFilter] = useState<'all' | 'covered' | 'zero'>('all');
  const [search, setSearch] = useState('');

  // Detail drawer
  const [drawerCq, setDrawerCq] = useState<CqDetail | null>(null);

  // ─── Project list ────────────────────────────────────────────────────
  useEffect(() => {
    (async () => {
      try {
        const res = await getProjectList();
        const data = (res as any)?.Data || (res as any)?.data?.Data;
        if (Array.isArray(data) && data.length > 0) {
          const projects = data
            .map((p: any) => ({
              id: String(p.Id ?? p.id ?? '0'),
              name: String(p.Name || p.name || p.ProjectName || p.projectName || ''),
            }))
            .filter((p: { id: string; name: string }) => p.name);
          if (projects.length > 0) {
            setProjectOptions(projects);
          }
        }
      } catch {
        // Fallback to defaults — silently.
      }
    })();
  }, []);

  // Sync URL when project changes (standalone mode only).
  useEffect(() => {
    if (embedded) return;
    if (project && project !== urlProject) {
      setSearchParams({ project }, { replace: true });
    }
  }, [project]); // eslint-disable-line react-hooks/exhaustive-deps

  // Embedded mode: follow parent's project prop.
  useEffect(() => {
    if (projectProp && projectProp !== project) {
      setProject(projectProp);
    }
  }, [projectProp]); // eslint-disable-line react-hooks/exhaustive-deps

  // ─── Load CQ inventory ──────────────────────────────────────────────
  const loadInventory = async (projectId: string) => {
    if (!projectId) return;
    setLoading(true);
    setNotGenerated(false);
    try {
      const data = await getCqInventory(projectId);
      setPayload(data);
      if (!data) {
        setNotGenerated(true);
      }
    } catch (err: any) {
      message.error(`Load failed: ${err.message || err}`);
      setPayload(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadInventory(project);
  }, [project]); // eslint-disable-line react-hooks/exhaustive-deps

  // ─── Derived data ────────────────────────────────────────────────────
  const summary: CqSummary | undefined = payload?.summary ?? payload?.coverage?.summary;

  const cqs: CqDetail[] = useMemo(() => {
    const list = payload?.cqs ?? [];
    return list;
  }, [payload]);

  const suites: CqSuite[] = useMemo(() => {
    return payload?.coverage?.suites ?? [];
  }, [payload]);

  const suiteOptions = useMemo(() => {
    // Prefer the coverage report's suites (authoritative suite list).
    // Fall back to unique domain_name from the merged CQ list.
    const list =
      suites.length > 0
        ? suites
        : cqs.reduce((acc: { name: string }[], cq) => {
            const name = cq.suite_name || cq.domain_name || cq.domain_id || '';
            if (name && !acc.find((s) => s.name === name)) {
              acc.push({ name });
            }
            return acc;
          }, []);
    return list.map((s: any) => ({
      value: s.suite_name || s.name || s.domain_name || '',
      label: s.suite_name || s.name || s.domain_name || '',
    }));
  }, [suites, cqs]);

  const filteredCqs = useMemo(() => {
    let list = cqs;
    if (suiteFilter !== '__all__') {
      list = list.filter(
        (cq) => cq.suite_name === suiteFilter || cq.domain_name === suiteFilter,
      );
    }
    if (coverageFilter !== 'all') {
      list = list.filter((cq) =>
        coverageFilter === 'covered' ? cq.covered : !cq.covered,
      );
    }
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      list = list.filter(
        (cq) =>
          cq.question?.toLowerCase().includes(q) ||
          cq.cq_id?.toLowerCase().includes(q) ||
          cq.scenario?.toLowerCase().includes(q),
      );
    }
    return list;
  }, [cqs, suiteFilter, coverageFilter, search]);

  const rejected: CqRejectedEntry[] = useMemo(() => {
    const raw = payload?.rejected ?? [];
    return raw as CqRejectedEntry[];
  }, [payload]);

  // ─── Table columns ───────────────────────────────────────────────────
  const cqColumns: ColumnsType<CqDetail> = [
    {
      title: 'CQ ID',
      dataIndex: 'cq_id',
      key: 'cq_id',
      width: 90,
      render: (v: string) => <Tag color="blue">{v}</Tag>,
    },
    {
      title: 'CQ Text',
      dataIndex: 'question',
      key: 'question',
      render: (v: string) => <Text strong>{v}</Text>,
    },
    {
      title: 'Suite',
      key: 'suite',
      width: 180,
      render: (_: unknown, record: CqDetail) => (
        <Tag color="purple">{record.suite_name || record.domain_name || record.domain_id || '—'}</Tag>
      ),
      // Group header via sorting — column doubles as the grouping dimension.
      sorter: (a: CqDetail, b: CqDetail) =>
        (a.suite_name || a.domain_name || '').localeCompare(b.suite_name || b.domain_name || ''),
    },
    {
      title: 'Page',
      dataIndex: 'page',
      key: 'page',
      width: 130,
      render: (v?: string) => (v ? <Text code>{v}</Text> : <Text type="secondary">—</Text>),
    },
    {
      title: 'Coverage',
      dataIndex: 'covered',
      key: 'covered',
      width: 130,
      render: (v: boolean) =>
        v ? (
          <Tag color="green" icon={<CheckCircleOutlined />}>covered</Tag>
        ) : (
          <Tag color="red" icon={<WarningOutlined />}>zero_coverage</Tag>
        ),
      sorter: (a: CqDetail, b: CqDetail) => Number(a.covered) - Number(b.covered),
    },
    {
      title: 'Related Cases',
      key: 'caseCount',
      width: 130,
      render: (_: unknown, record: CqDetail) => {
        const count = record.matched_case_names?.length || record.related_case_ids?.length || 0;
        return count > 0 ? (
          <Tag color="cyan">{count} case(s)</Tag>
        ) : (
          <Text type="secondary">0</Text>
        );
      },
      sorter: (a: CqDetail, b: CqDetail) =>
        (a.matched_case_names?.length || a.related_case_ids?.length || 0) -
        (b.matched_case_names?.length || b.related_case_ids?.length || 0),
    },
  ];

  const rejectedColumns: ColumnsType<CqRejectedEntry> = [
    {
      title: 'CQ ID',
      dataIndex: 'cq_id',
      key: 'cq_id',
      width: 90,
      render: (v?: string) => (v ? <Tag color="red">{v}</Tag> : <Text type="secondary">—</Text>),
    },
    {
      title: 'CQ Text',
      dataIndex: 'question',
      key: 'question',
      render: (v?: string) => <Text>{v || '—'}</Text>,
    },
    {
      title: 'Rejection Reason',
      dataIndex: 'reason',
      key: 'reason',
      width: 220,
      render: (v?: string, record?: any) => {
        const rule = record?.rule || record?.Rule || record?.rule_id || record?.RuleId;
        const reason = v || record?.Reason || record?.rejection_reason;
        return (
          <Space size={4} wrap>
            {rule ? <Tag color="orange">{rule}</Tag> : null}
            <Text type="secondary">{reason || 'Rejected by quality gate'}</Text>
          </Space>
        );
      },
    },
  ];

  // ─── Drawer handlers ─────────────────────────────────────────────────
  const handleRowClick = (record: CqDetail) => {
    setDrawerCq(record);
  };

  const handleGenerateCase = () => {
    // Placeholder — Task 21 (CQ → scenario → case) is not yet wired.
    // Show a toast so the user knows the button is recognized.
    message.info('Coming soon — CQ → scenario → case generation (Task 21).');
  };

  const coveragePct = summary
    ? Math.round((summary.coverage_rate ?? 0) * 100)
    : 0;

  return (
    <div style={{ padding: embedded ? 0 : 24 }}>
      {/* Header — hidden in embedded mode (parent provides project selector) */}
      {!embedded && (
        <Card size="small" style={{ marginBottom: 16 }}>
          <Space style={{ width: '100%', justifyContent: 'space-between' }} wrap>
            <Space wrap>
              <Button
                icon={<ArrowLeftOutlined />}
                onClick={() => window.history.back()}
                type="text"
              />
              <ProjectOutlined style={{ color: '#0891b2', fontSize: 18 }} />
              <Title level={5} style={{ margin: 0 }}>
                CQ Inventory
              </Title>
              {notGenerated && <Tag color="orange">Not yet generated</Tag>}
            </Space>
            <Space wrap>
              <Text type="secondary">Project:</Text>
              <Select
                value={project}
                onChange={setProject}
                style={{ width: 220 }}
                showSearch
                placeholder="Select project"
                options={projectOptions.map((p) => ({ value: p.name, label: p.name }))}
              />
              <Button
                icon={<ReloadOutlined />}
                onClick={() => loadInventory(project)}
              >
                Refresh
              </Button>
            </Space>
          </Space>
        </Card>
      )}

      {/* Embedded mode: compact refresh bar */}
      {embedded && (
        <Space style={{ marginBottom: 12 }} wrap>
          {notGenerated && <Tag color="orange">Not yet generated</Tag>}
          <Button
            size="small"
            icon={<ReloadOutlined />}
            onClick={() => loadInventory(project)}
          >
            Refresh
          </Button>
        </Space>
      )}

      <Spin spinning={loading}>
        {notGenerated ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="CQ inventory not yet generated for this project. Run the harness pipeline (CQ generator + coverage reporter stages) first."
          >
            <Button type="primary" onClick={() => loadInventory(project)}>
              Retry
            </Button>
          </Empty>
        ) : (
          <>
            {/* Summary cards */}
            <Row gutter={16} style={{ marginBottom: 16 }}>
              <Col span={6}>
                <Card size="small">
                  <Statistic
                    title="Total CQs"
                    value={summary?.total_cqs ?? 0}
                    prefix={<ProjectOutlined style={{ color: '#1677ff' }} />}
                  />
                </Card>
              </Col>
              <Col span={6}>
                <Card size="small">
                  <Statistic
                    title="Covered CQs"
                    value={summary?.covered_cqs ?? 0}
                    prefix={<CheckCircleOutlined style={{ color: '#52c41a' }} />}
                    valueStyle={{ color: '#52c41a' }}
                  />
                </Card>
              </Col>
              <Col span={6}>
                <Card size="small">
                  <Statistic
                    title="Zero Coverage"
                    value={summary?.zero_coverage ?? 0}
                    prefix={<WarningOutlined style={{ color: '#cf1322' }} />}
                    valueStyle={{ color: '#cf1322' }}
                  />
                </Card>
              </Col>
              <Col span={6}>
                <Card size="small">
                  <Statistic
                    title="Coverage Rate"
                    value={coveragePct}
                    suffix="%"
                    prefix={<ThunderboltOutlined style={{ color: '#fa8c16' }} />}
                  />
                </Card>
              </Col>
            </Row>

            {summary?.total_suites !== undefined && (
              <Row gutter={16} style={{ marginBottom: 16 }}>
                <Col span={6}>
                  <Card size="small">
                    <Statistic
                      title="Total Suites"
                      value={summary.total_suites ?? 0}
                      prefix={<CodeOutlined style={{ color: '#722ed1' }} />}
                    />
                  </Card>
                </Col>
                <Col span={6}>
                  <Card size="small">
                    <Statistic
                      title="Suites with Cases"
                      value={summary.suites_with_cases ?? 0}
                      prefix={<CheckCircleOutlined style={{ color: '#52c41a' }} />}
                    />
                  </Card>
                </Col>
                <Col span={6}>
                  <Card size="small">
                    <Statistic
                      title="Suites Zero Coverage"
                      value={summary.suites_zero_coverage ?? 0}
                      prefix={<WarningOutlined style={{ color: '#cf1322' }} />}
                    />
                  </Card>
                </Col>
                <Col span={6}>
                  <Card size="small">
                    <Statistic
                      title="Total Cases"
                      value={summary.total_cases ?? 0}
                      prefix={<FileSearchOutlined style={{ color: '#13c2c2' }} />}
                    />
                  </Card>
                </Col>
              </Row>
            )}

            {/* Filters */}
            <Card size="small" style={{ marginBottom: 16 }}>
              <Space wrap>
                <Text type="secondary">Suite:</Text>
                <Select
                  value={suiteFilter}
                  onChange={setSuiteFilter}
                  style={{ width: 240 }}
                  options={[
                    { value: '__all__', label: 'All Suites' },
                    ...suiteOptions,
                  ]}
                />
                <Text type="secondary">Coverage:</Text>
                <Radio.Group
                  value={coverageFilter}
                  onChange={(e) => setCoverageFilter(e.target.value)}
                  optionType="button"
                  buttonStyle="solid"
                >
                  <Radio.Button value="all">All</Radio.Button>
                  <Radio.Button value="covered">Covered</Radio.Button>
                  <Radio.Button value="zero">Zero Coverage</Radio.Button>
                </Radio.Group>
                <Input.Search
                  placeholder="Search CQ text / id / scenario"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  style={{ width: 280 }}
                  allowClear
                />
                <Tag color="blue">{filteredCqs.length} shown</Tag>
              </Space>
            </Card>

            {/* CQ table — grouped by Suite via the Suite column (sortable). */}
            <Card size="small" title={`CQ List (${filteredCqs.length})`} style={{ marginBottom: 16 }}>
              {filteredCqs.length > 0 ? (
                <Table
                  size="small"
                  columns={cqColumns}
                  dataSource={filteredCqs}
                  rowKey={(r) => r.cq_id}
                  pagination={{ pageSize: 20, showSizeChanger: true }}
                  scroll={{ x: 'max-content' }}
                  onRow={(record: CqDetail) => ({
                    onClick: () => handleRowClick(record),
                    style: { cursor: 'pointer' },
                  })}
                />
              ) : (
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description="No CQs match the current filters."
                />
              )}
            </Card>

            {/* Quality Gate — rejected CQs (spec §14) */}
            <Card
              size="small"
              title={
                <Space>
                  <WarningOutlined />
                  <span>Quality Gate — Rejected CQs</span>
                </Space>
              }
            >
              {rejected.length === 0 ? (
                <Alert
                  type="success"
                  showIcon
                  message="0 rejected (quality gate passed)"
                  description="All LLM-generated CQs passed the 5-rule quality gate (R1 verb / R2 noun / R3 executable / R4 unique / R5 length). No CQs were rejected."
                />
              ) : (
                <div>
                  <Alert
                    type="warning"
                    showIcon
                    style={{ marginBottom: 12 }}
                    message={`${rejected.length} CQ(s) rejected by the quality gate`}
                    description="Rejected CQs were excluded from cq_inventory.json and did not produce cases. Review the rejection reason (R1-R5) and refine the CQ generator prompt if the rejection rate is too high."
                  />
                  <Table
                    size="small"
                    columns={rejectedColumns}
                    dataSource={rejected}
                    rowKey={(r, i) => r.cq_id || String(i)}
                    pagination={{ pageSize: 10 }}
                    scroll={{ x: 'max-content' }}
                  />
                </div>
              )}
            </Card>

            <Paragraph type="secondary" style={{ marginTop: 16 }}>
              This page visualizes the CQ layer (spec §15.3 + §15.4). CQs currently
              play a <Text strong>display</Text> role — they are not yet driving case
              generation. To make CQs <Text strong>actionable</Text>, the zero-coverage
              CQs above will feed the Task 21 CQ → scenario → case reverse mapping.
            </Paragraph>
          </>
        )}
      </Spin>

      {/* CQ Detail Drawer */}
      <Drawer
        title={drawerCq ? `CQ ${drawerCq.cq_id}` : 'CQ Detail'}
        open={!!drawerCq}
        onClose={() => setDrawerCq(null)}
        width={520}
        destroyOnClose
      >
        {drawerCq && (
          <Space direction="vertical" size="middle" style={{ width: '100%' }}>
            <div>
              <Text type="secondary">CQ Text</Text>
              <Paragraph style={{ marginTop: 4, marginBottom: 0 }}>
                <Text strong style={{ fontSize: 15 }}>{drawerCq.question}</Text>
              </Paragraph>
            </div>

            <Space wrap>
              <Tag color="blue">{drawerCq.cq_id}</Tag>
              <Tag color="purple">
                {drawerCq.suite_name || drawerCq.domain_name || drawerCq.domain_id || '—'}
              </Tag>
              {drawerCq.page ? <Tag>Page: {drawerCq.page}</Tag> : null}
              {drawerCq.scenario ? <Tag>Scenario: {drawerCq.scenario}</Tag> : null}
              {drawerCq.covered ? (
                <Tag color="green" icon={<CheckCircleOutlined />}>covered</Tag>
              ) : (
                <Tag color="red" icon={<WarningOutlined />}>zero_coverage</Tag>
              )}
            </Space>

            <div>
              <Text type="secondary">Related Cases</Text>
              <div style={{ marginTop: 8 }}>
                {drawerCq.matched_case_names && drawerCq.matched_case_names.length > 0 ? (
                  <Space direction="vertical" size={4} style={{ width: '100%' }}>
                    {drawerCq.matched_case_names.map((name, i) => (
                      <Card
                        key={i}
                        size="small"
                        style={{ background: '#fafafa' }}
                      >
                        <Space>
                          <Tag color="cyan">#{(drawerCq.matched_case_indices?.[i]) ?? i}</Tag>
                          <Text>{name}</Text>
                        </Space>
                      </Card>
                    ))}
                  </Space>
                ) : (
                  <Empty
                    image={Empty.PRESENTED_IMAGE_SIMPLE}
                    description="No matching cases. This CQ has zero coverage."
                  />
                )}
              </div>
            </div>

            <Button
              type="primary"
              icon={<ThunderboltOutlined />}
              onClick={handleGenerateCase}
              block
            >
              Generate Case
            </Button>
            <Text type="secondary" style={{ fontSize: 12 }}>
              Placeholder — CQ → scenario → case generation (Task 21) is coming soon.
            </Text>
          </Space>
        )}
      </Drawer>
    </div>
  );
};

export default CqInventory;
