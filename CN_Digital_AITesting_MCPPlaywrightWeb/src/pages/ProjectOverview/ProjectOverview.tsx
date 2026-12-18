import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Collapse,
  Empty,
  Row,
  Spin,
  Statistic,
  Table,
  Tabs,
  Tag,
  Tooltip,
  Typography,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table/interface';
import { ReloadOutlined, CheckCircleOutlined, StopOutlined } from '@ant-design/icons';
import styles from './index.module.less';
import { getProjectIdFromUrlOrStorage } from '@/utils/routeContext';
import { getProjectOverview } from '@/api/projectOverviewApi';
import CodeCoverageTab from './CodeCoverageTab';
import type {
  CasePipelineBlock,
  CasePipelineStage,
  CoverageMapBlock,
  OntologyUsageBlock,
  PageInventoryEntry,
  PagePairEntry,
  PermissionMatrixBlock,
  PlatformExecutionBlock,
  PlatformFailureEntry,
  ProjectOverviewResponse,
  RoleCapabilityCell,
  VerdictBreakdownBlock,
} from '@/api/projectOverviewApi';

const { Title, Text, Paragraph } = Typography;

/* ============================================================
 * ProjectOverview.tsx — Project Overview (Phase P5, schema v2)
 *
 * One page a new team member can read (no code) to learn a project,
 * covering BOTH pipeline stages (generation + execution):
 *   1. Case lifecycle funnel (generate → import → execute)
 *   2. Page inventory with writability
 *   3. Role × page permission matrix
 *   4. Scenario coverage map
 *   5. Verdict pass-rate breakdown
 *   6. Writable / blocked page-pairs
 *   7. Ontology usage (freshness + scale + gaps)
 *
 * Data: MCP GET /api2/project-overview (packaged project_overview.json).
 * report_found=false → empty states only, never fabricated.
 * ============================================================ */

// ─── Capability badge metadata ──────────────────────────────────────────

const CAPABILITY_META: Record<string, { label: string; color: string }> = {
  probed_writable: { label: 'Writable', color: 'green' },
  probed_readonly_403: { label: 'Read-only (403)', color: 'red' },
  probed_write_noop: { label: 'Write-Noop', color: 'orange' },
  drift_suspected: { label: 'Drift Suspected', color: 'gold' },
  needs_role_evidence: { label: 'Needs Role Evidence', color: 'purple' },
  unknown: { label: 'Unknown', color: 'default' },
};

function CapabilityTag({ capability }: { capability?: string | null }) {
  const key = capability || 'unknown';
  const meta = CAPABILITY_META[key] || CAPABILITY_META.unknown;
  return <Tag color={meta.color}>{meta.label}</Tag>;
}

function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined) return '-';
  return `${(value * 100).toFixed(1)}%`;
}

// ─── Block 6: case lifecycle funnel (generation → import → execution) ───

const pipelineStageColumns: ColumnsType<CasePipelineStage> = [
  {
    title: 'Stage',
    dataIndex: 'name',
    key: 'name',
    render: (v: string) => <Text strong>{v}</Text>,
  },
  {
    title: 'In',
    dataIndex: 'input_count',
    key: 'input_count',
    width: 90,
    align: 'right',
    render: (v: number | null) => v ?? '-',
  },
  {
    title: 'Out',
    dataIndex: 'output_count',
    key: 'output_count',
    width: 90,
    align: 'right',
    render: (v: number | null) => v ?? '-',
  },
  {
    title: 'Dropped',
    dataIndex: 'dropped_count',
    key: 'dropped_count',
    width: 100,
    align: 'right',
    render: (v: number) =>
      v > 0 ? <Text type="danger">{v}</Text> : <Text type="secondary">0</Text>,
  },
  {
    title: 'Top drop reasons',
    dataIndex: 'top_drop_reasons',
    key: 'top_drop_reasons',
    render: (reasons: CasePipelineStage['top_drop_reasons']) =>
      reasons.length === 0 ? (
        '-'
      ) : (
        <>
          {reasons.map((r) => (
            <Tooltip key={r.reason} title={`${r.reason} × ${r.count}`}>
              <Tag color="orange">
                {r.reason} ×{r.count}
              </Tag>
            </Tooltip>
          ))}
        </>
      ),
  },
];

const platformFailureColumns: ColumnsType<PlatformFailureEntry> = [
  {
    title: 'Case ID',
    dataIndex: 'test_case_id',
    key: 'test_case_id',
    width: 200,
    render: (v: number | null) => <Text code>{v ?? '-'}</Text>,
  },
  {
    title: 'Case name',
    dataIndex: 'test_name',
    key: 'test_name',
    render: (v: string | null) => v || '-',
  },
  {
    title: 'Ended',
    dataIndex: 'end_run_time',
    key: 'end_run_time',
    width: 180,
    render: (v: string | null) => v || '-',
  },
  {
    title: 'Category',
    dataIndex: 'failure_category',
    key: 'failure_category',
    width: 130,
    render: (v?: string | null) => (v ? <Tag color="red">{v}</Tag> : '-'),
  },
];

const CasePipelineSection = ({
  pipeline,
  verdicts,
}: {
  pipeline?: CasePipelineBlock;
  verdicts: VerdictBreakdownBlock;
}) => {
  const gen = pipeline?.generation;
  const imp = pipeline?.import;
  const plat = pipeline?.platform_execution;
  const platFound = !!plat?.found;
  const counts = platFound ? plat?.result_counts : undefined;

  // Funnel: platform truth (Suite-page latest-row logic) wins; the harness
  // task9 ledger is only the fallback when no platform snapshot exists.
  const funnelItems = [
    {
      title: 'Generated',
      value: gen?.total_output ?? null,
      color: '#1677ff',
    },
    {
      title: 'Imported',
      value: imp?.total ?? null,
      color: '#1677ff',
    },
    platFound
      ? {
          title: 'Executed (platform)',
          value: plat?.executed ?? null,
          color: '#722ed1',
        }
      : {
          title: 'Executed (ledger)',
          value: verdicts.report_found ? verdicts.total : null,
          color: '#722ed1',
        },
    platFound
      ? {
          title: 'Passed (platform)',
          value: counts?.success ?? null,
          color: '#52c41a',
        }
      : {
          title: 'Functional Pass (ledger)',
          value: verdicts.report_found
            ? verdicts.breakdown.functional_pass || 0
            : null,
          color: '#52c41a',
        },
  ];

  return (
    <Card className={styles.sectionCard} size="small">
      <Title level={5} className={styles.sectionTitle}>
        1. Case Lifecycle: Generate → Import → Execute
      </Title>
      <Text type="secondary" className={styles.sectionHint}>
        Totals across both stages; execution from the platform DB snapshot
        (same latest-row logic as the Suite page)
        {gen?.latest_run_at ? ` · last generation run: ${gen.latest_run_at}` : ''}
        {imp?.mode ? ` · import mode: ${imp.mode}` : ''}
        {plat?.snapshot_at ? ` · snapshot at ${plat.snapshot_at}` : ''}
      </Text>
      {!pipeline || !pipeline.found ? (
        <Empty description="No pipeline data (stage_funnel.json / case_import_report.json not found)" />
      ) : (
        <>
          <Row gutter={16} className={styles.headlineRow}>
            {funnelItems.map((item) => (
              <Col key={item.title} span={6}>
                <Statistic
                  title={item.title}
                  value={item.value ?? '-'}
                  valueStyle={{ color: item.color, fontWeight: 700 }}
                />
              </Col>
            ))}
          </Row>
          {platFound && (
            <>
              <Title level={5} className={styles.subTitle}>
                Platform execution result distribution
              </Title>
              <Row gutter={16} className={styles.bucketRow}>
                <Col span={4} className={styles.bucketCol}>
                  <Statistic
                    title="Pass"
                    value={counts?.success ?? 0}
                    valueStyle={{ color: '#52c41a', fontWeight: 700 }}
                  />
                </Col>
                <Col span={4} className={styles.bucketCol}>
                  <Statistic
                    title="Fail"
                    value={counts?.failure ?? 0}
                    valueStyle={{ color: '#cf1322', fontWeight: 700 }}
                  />
                </Col>
                <Col span={4} className={styles.bucketCol}>
                  <Statistic title="Cancelled" value={counts?.cancelled ?? 0} />
                </Col>
                <Col span={4} className={styles.bucketCol}>
                  <Statistic title="Blocked" value={counts?.blocked ?? 0} />
                </Col>
                <Col span={4} className={styles.bucketCol}>
                  <Statistic title="Not run" value={counts?.not_run ?? 0} />
                </Col>
                <Col span={4} className={styles.bucketCol}>
                  <Statistic
                    title="Pass rate"
                    value={formatPercent(plat?.pass_rate)}
                    valueStyle={{ fontWeight: 700 }}
                  />
                </Col>
              </Row>
              {plat?.run_window?.latest_end_run_time && (
                <Text type="secondary" className={styles.sectionHint}>
                  Run window: {plat.run_window.earliest_end_run_time ?? '-'} ~{' '}
                  {plat.run_window.latest_end_run_time}
                </Text>
              )}
              {(plat?.failures?.length ?? 0) > 0 && (
                <>
                  <Title level={5} className={styles.subTitle}>
                    Failures ({plat?.failures.length})
                  </Title>
                  <Table<PlatformFailureEntry>
                    rowKey="test_case_id"
                    size="small"
                    columns={platformFailureColumns}
                    dataSource={plat?.failures ?? []}
                    pagination={false}
                    className={styles.table}
                  />
                </>
              )}
            </>
          )}
          <Title level={5} className={styles.subTitle}>
            Generation funnel (per stage)
          </Title>
          <Table<CasePipelineStage>
            rowKey="name"
            size="small"
            columns={pipelineStageColumns}
            dataSource={gen?.stages ?? []}
            pagination={false}
            scroll={{ x: true }}
            className={styles.table}
          />
        </>
      )}
    </Card>
  );
};

// ─── Block 1: page inventory table ──────────────────────────────────────

const inventoryColumns: ColumnsType<PageInventoryEntry> = [
  {
    title: 'Page',
    dataIndex: 'page',
    key: 'page',
    render: (v: string) => <Text strong>{v}</Text>,
  },
  {
    title: 'Menu',
    dataIndex: 'menu_label',
    key: 'menu_label',
    render: (v?: string | null) => v || '-',
  },
  {
    title: 'Elements',
    dataIndex: 'element_count',
    key: 'element_count',
    width: 110,
    align: 'right',
  },
  {
    title: 'Writability',
    dataIndex: 'write_capability',
    key: 'write_capability',
    width: 170,
    render: (cap: string, record) => (
      <Tooltip title={record.evidence_artifact || undefined}>
        <span>
          <CapabilityTag capability={cap} />
        </span>
      </Tooltip>
    ),
  },
  {
    title: 'Evidence',
    dataIndex: 'evidence_artifact',
    key: 'evidence_artifact',
    ellipsis: true,
    render: (v?: string | null) =>
      v ? (
        <Tooltip title={v}>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {v}
          </Text>
        </Tooltip>
      ) : (
        '-'
      ),
  },
  {
    title: 'Census Visible',
    key: 'census',
    width: 150,
    render: (_: unknown, record) => {
      if (!record.census) return '-';
      const ratio = record.census.visible_ratio;
      return (
        <span>
          {formatPercent(ratio)}
          {record.census.unreliable ? (
            <Tooltip title="Unreliable census (<20% visible)">
              <Tag color="volcano" style={{ marginLeft: 6 }}>
                Low
              </Tag>
            </Tooltip>
          ) : null}
        </span>
      );
    },
  },
];

const PageInventorySection = ({
  pages,
  writableCount,
}: {
  pages: PageInventoryEntry[];
  writableCount: number;
}) => (
  <Card className={styles.sectionCard} size="small">
    <Title level={5} className={styles.sectionTitle}>
      2. Page Inventory &amp; Writability
    </Title>
    <Text type="secondary" className={styles.sectionHint}>
      {pages.length} pages, {writableCount} writable (probed evidence only)
    </Text>
    <Table<PageInventoryEntry>
      rowKey="page"
      size="small"
      columns={inventoryColumns}
      dataSource={pages}
      pagination={false}
      scroll={{ x: true }}
      className={styles.table}
    />
  </Card>
);

// ─── Block 2: role × page permission matrix ─────────────────────────────

const PermissionMatrixSection = ({ matrix }: { matrix: PermissionMatrixBlock }) => {
  const pages = matrix.pages.map((p) => p.page);
  const cellByRolePage = new Map<string, string>();
  matrix.role_capabilities.forEach((cell: RoleCapabilityCell) => {
    cellByRolePage.set(`${cell.role}::${cell.page}`, cell.capability);
  });
  const pageCapability = new Map<string, string>();
  matrix.pages.forEach((p) => pageCapability.set(p.page, p.capability));

  const accountRole = matrix.accounts?.test_account_role || '';
  const rows: { key: string; role: string; cells: (string | null)[] }[] = [
    {
      key: '__test_account__',
      role: accountRole
        ? `Test Account (${accountRole})`
        : 'Test Account',
      cells: pages.map((p) => pageCapability.get(p) ?? null),
    },
    ...Array.from(new Set(matrix.role_capabilities.map((c) => c.role))).map(
      (role) => ({
        key: role,
        role,
        cells: pages.map((p) => cellByRolePage.get(`${role}::${p}`) ?? null),
      }),
    ),
  ];

  const columns: ColumnsType<{ key: string; role: string; cells: (string | null)[] }> = [
    {
      title: 'Role',
      dataIndex: 'role',
      key: 'role',
      fixed: 'left',
      width: 220,
      render: (v: string) => <Text strong>{v}</Text>,
    },
    ...pages.map((page) => ({
      title: page,
      dataIndex: page,
      key: page,
      align: 'center' as const,
      render: (_: unknown, record: { cells: (string | null)[] }) => {
        const idx = pages.indexOf(page);
        return <CapabilityTag capability={record.cells[idx]} />;
      },
    })),
  ];

  return (
    <Card className={styles.sectionCard} size="small">
      <Title level={5} className={styles.sectionTitle}>
        3. Role × Page Permission Matrix
      </Title>
      <Text type="secondary" className={styles.sectionHint}>
        {matrix.version ? `matrix version ${matrix.version} · ` : ''}
        who can write where
      </Text>
      {rows.length > 0 ? (
        <Table
          rowKey="key"
          size="small"
          columns={columns}
          dataSource={rows}
          pagination={false}
          scroll={{ x: true }}
          className={styles.table}
        />
      ) : (
        <Empty description="No permission matrix" />
      )}
      {matrix.needs_role_evidence.length > 0 && (
        <div className={styles.needsEvidence}>
          <Title level={5} className={styles.subTitle}>
            Write actions awaiting role forensics
          </Title>
          {matrix.needs_role_evidence.map((entry, idx) => (
            <div key={`${entry.page}-${idx}`} className={styles.evidenceItem}>
              <span>
                <Text strong>{entry.page}</Text>
                {entry.action ? <Text type="secondary"> · {entry.action}</Text> : null}
              </span>
              <Paragraph
                className={styles.reasonText}
                ellipsis={{ rows: 2, expandable: true, symbol: 'more' }}
              >
                {entry.reason}
              </Paragraph>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
};

// ─── Block 3: scenario coverage map ─────────────────────────────────────

const CoverageMapSection = ({ coverage }: { coverage: CoverageMapBlock }) => (
  <Card className={styles.sectionCard} size="small">
    <Title level={5} className={styles.sectionTitle}>
      4. Scenario Coverage Map
    </Title>
    <Text type="secondary" className={styles.sectionHint}>
      {coverage.total_cases} generated cases
      {coverage.unmapped_case_count > 0
        ? ` (${coverage.unmapped_case_count} unmapped)`
        : ''}
    </Text>
    <Row gutter={[16, 8]} className={styles.coverageRow}>
      <Col span={12}>
        <Title level={5} className={styles.subTitle}>
          Covered pages
        </Title>
        {coverage.covered_pages.length > 0 ? (
          coverage.covered_pages.map((p) => (
            <div key={p.page} className={styles.coveredItem}>
              <Text strong>{p.page}</Text>
              <Tag color="blue">{p.case_count} cases</Tag>
              {p.scenario_ids.map((sid) => (
                <Tag key={sid}>{sid}</Tag>
              ))}
            </div>
          ))
        ) : (
          <Empty description="No coverage" />
        )}
      </Col>
      <Col span={12}>
        <Title level={5} className={styles.subTitle}>
          Uncovered pages
        </Title>
        {coverage.uncovered_pages.length > 0 ? (
          coverage.uncovered_pages.map((p) => (
            <div key={p.page} className={styles.coveredItem}>
              <Text strong>{p.page}</Text>
              {p.permission_blocked ? (
                <Tooltip title={p.reason || undefined}>
                  <Tag icon={<StopOutlined />} color="red">
                    permission-blocked
                  </Tag>
                </Tooltip>
              ) : (
                <Tag>not generated</Tag>
              )}
            </div>
          ))
        ) : (
          <Empty description="None" />
        )}
      </Col>
    </Row>
    {coverage.missing_scenarios.length > 0 && (
      <div className={styles.missingScenarios}>
        <Text type="secondary">Missing scenarios: </Text>
        {coverage.missing_scenarios.map((s) => (
          <Tag key={s} color="warning">
            {s}
          </Tag>
        ))}
      </div>
    )}
  </Card>
);

// ─── Block 4: verdict pass-rate breakdown ───────────────────────────────

const BUCKET_LABELS: { key: string; label: string; color: string }[] = [
  { key: 'functional_pass', label: 'Functional Pass', color: '#52c41a' },
  { key: 'wall_held', label: 'Wall Held', color: '#722ed1' },
  { key: 'environment_blocked', label: 'Env Blocked', color: '#fa8c16' },
  { key: 'vacuous', label: 'Vacuous', color: '#faad14' },
  { key: 'other', label: 'Other', color: '#8c8c8c' },
];

// ─── Block 5: final pass rate (platform) + historical quality notes ──────

const VerdictBreakdownSection = ({
  breakdown,
  platform,
}: {
  breakdown: VerdictBreakdownBlock;
  platform?: PlatformExecutionBlock;
}) => {
  const platFound = !!platform?.found;

  return (
    <Card className={styles.sectionCard} size="small">
      <Title level={5} className={styles.sectionTitle}>
        5. Final Pass Rate
      </Title>
      <Text type="secondary" className={styles.sectionHint}>
        Latest outcome per case from the platform suite (same logic as the
        Suite page) — the final result, not a single historical run
        {platform?.snapshot_at ? ` · snapshot at ${platform.snapshot_at}` : ''}
      </Text>
      {platFound ? (
        <Row gutter={16} align="middle" className={styles.headlineRow}>
          <Col>
            <Statistic
              title="Final pass rate"
              value={formatPercent(platform?.pass_rate)}
              valueStyle={{ color: '#52c41a', fontWeight: 700 }}
              prefix={<CheckCircleOutlined />}
            />
          </Col>
          <Col>
            <Statistic
              title="Passed"
              value={platform?.result_counts.success ?? 0}
              suffix={`/ ${platform?.suite_cases_total ?? '-'}`}
              valueStyle={{ fontWeight: 700 }}
            />
          </Col>
          <Col>
            <Statistic
              title="Failed"
              value={platform?.result_counts.failure ?? 0}
              valueStyle={{ color: '#cf1322' }}
            />
          </Col>
        </Row>
      ) : breakdown.report_found ? (
        <Row gutter={16} align="middle" className={styles.headlineRow}>
          <Col>
            <Statistic
              title="Functional-only pass rate (legacy batch)"
              value={formatPercent(breakdown.headline_functional_pass_rate)}
              valueStyle={{ color: '#52c41a', fontWeight: 700 }}
              prefix={<CheckCircleOutlined />}
            />
          </Col>
          <Col>
            <Statistic
              title="Ledger cases"
              value={breakdown.total}
              valueStyle={{ fontWeight: 700 }}
            />
          </Col>
        </Row>
      ) : (
        <Empty description="No platform snapshot nor ledger" />
      )}
      {breakdown.report_found && (
        <Collapse
          size="small"
          ghost
          className={styles.table}
          items={[
            {
              key: 'ledger',
              label: `Historical harness-batch quality annotations (${
                breakdown.report_generated_at?.slice(0, 10) ?? '-'
              } · ${breakdown.total} cases) — five-bucket pass quality`,
              children: (
                <>
                  <Text type="secondary" className={styles.sectionHint}>
                    Reflects THAT batch's pass quality only (functional pass
                    vs wall held vs vacuous); the current suite has not been
                    re-annotated yet
                  </Text>
                  <div className={styles.bucketBar}>
                    {BUCKET_LABELS.map((b) => {
                      const count = breakdown.breakdown[b.key] || 0;
                      const pct =
                        breakdown.total > 0
                          ? (count / breakdown.total) * 100
                          : 0;
                      return (
                        <div
                          key={b.key}
                          className={styles.bucketSegment}
                          style={{ width: `${pct}%`, background: b.color }}
                          title={`${b.label}: ${count}`}
                        />
                      );
                    })}
                  </div>
                  <Row gutter={16} className={styles.bucketRow}>
                    {BUCKET_LABELS.map((b) => (
                      <Col key={b.key} span={4} className={styles.bucketCol}>
                        <Statistic
                          title={b.label}
                          value={breakdown.breakdown[b.key] || 0}
                          valueStyle={{ color: b.color }}
                        />
                      </Col>
                    ))}
                  </Row>
                  <div className={styles.verdictCounts}>
                    <Text type="secondary">Raw verdict counts: </Text>
                    {Object.entries(breakdown.verdict_counts).map(([v, n]) => (
                      <Tag key={v}>
                        {v}: {n}
                      </Tag>
                    ))}
                  </div>
                </>
              ),
            },
          ]}
        />
      )}
    </Card>
  );
};

// ─── Block 5: writable / permission-blocked page-pairs ──────────────────

const PagePairList = ({ items, emptyText }: { items: PagePairEntry[]; emptyText: string }) =>
  items.length === 0 ? (
    <Empty description={emptyText} />
  ) : (
    <div>
      {items.map((item, idx) => (
        <div key={`${item.page}-${item.role || ''}-${idx}`} className={styles.pairItem}>
          <div>
            <Text strong>{item.page}</Text>
            {item.role ? <Tag color="geekblue">{item.role}</Tag> : null}
            {item.capability ? <CapabilityTag capability={item.capability} /> : null}
            {item.state ? <CapabilityTag capability={item.state} /> : null}
          </div>
          {item.action ? (
            <Text type="secondary" className={styles.pairAction}>
              {item.action}
            </Text>
          ) : null}
          <Paragraph
            className={styles.reasonText}
            ellipsis={{ rows: 2, expandable: true, symbol: 'more' }}
          >
            {item.reason}
          </Paragraph>
        </div>
      ))}
    </div>
  );

const PagePairsSection = ({
  pairs,
}: {
  pairs: { found: boolean; writable: PagePairEntry[]; permission_blocked: PagePairEntry[] };
}) => (
  <Card className={styles.sectionCard} size="small">
    <Title level={5} className={styles.sectionTitle}>
      6. Writable vs Permission-Blocked Page-Pairs
    </Title>
    <Text type="secondary" className={styles.sectionHint}>
      Low journey coverage reflects environment permission walls, not missing templates
    </Text>
    <Row gutter={16} className={styles.coverageRow}>
      <Col span={10}>
        <Title level={5} className={styles.subTitle}>
          Writable ({pairs.writable.length})
        </Title>
        <PagePairList
          items={pairs.writable}
          emptyText="No writable page-pairs"
        />
      </Col>
      <Col span={14}>
        <Title level={5} className={styles.subTitle}>
          Permission-Blocked ({pairs.permission_blocked.length})
        </Title>
        <PagePairList
          items={pairs.permission_blocked}
          emptyText="None blocked"
        />
      </Col>
    </Row>
  </Card>
);

// ─── Block 7: ontology usage (freshness + scale + gaps) ─────────────────

const GAP_TYPE_LABELS: Record<string, string> = {
  entity_no_page: 'entity w/o page',
  core_flow_no_ui: 'core flow w/o UI',
  cross_object_no_path: 'cross-object w/o path',
};

const OntologyUsageSection = ({ ontology }: { ontology?: OntologyUsageBlock }) => {
  const fresh = ontology?.freshness;
  const scale = ontology?.scale;
  const freshOk = fresh?.verdict === 'pass';

  return (
    <Card className={styles.sectionCard} size="small">
      <Title level={5} className={styles.sectionTitle}>
        7. Ontology Usage &amp; Freshness
      </Title>
      <Text type="secondary" className={styles.sectionHint}>
        Ontology scale, freshness vs the runtime census, and open gaps
        {fresh?.checked_at ? ` · audited at ${fresh.checked_at}` : ''}
        {fresh?.census_probe_time ? ` · census probed at ${fresh.census_probe_time}` : ''}
      </Text>
      {!ontology || !ontology.found ? (
        <Empty description="No ontology data (ontology_freshness_report.json / ontology_gap_report.json not found)" />
      ) : (
        <>
          <Title level={5} className={styles.subTitle}>
            Freshness (vs runtime census)
          </Title>
          <Row gutter={16} className={styles.headlineRow}>
            <Col span={6}>
              <Statistic
                title={`Drift rate${
                  fresh?.threshold != null
                    ? ` (threshold ${formatPercent(fresh.threshold)})`
                    : ''
                }`}
                value={fresh?.drift_rate == null ? '-' : formatPercent(fresh.drift_rate)}
                valueStyle={{ color: freshOk ? '#52c41a' : '#cf1322', fontWeight: 700 }}
                suffix={
                  fresh?.verdict ? (
                    <Tag color={freshOk ? 'green' : 'red'}>
                      {freshOk ? 'Fresh' : 'Drifted'}
                    </Tag>
                  ) : undefined
                }
              />
            </Col>
            <Col span={6}>
              <Statistic
                title="Confirmed elements"
                value={fresh?.confirmed_count ?? '-'}
                suffix={
                  fresh?.total_registry_elements != null
                    ? `/ ${fresh.total_registry_elements}`
                    : undefined
                }
                valueStyle={{ fontWeight: 700 }}
              />
            </Col>
            <Col span={6}>
              <Statistic
                title="Missing from registry"
                value={fresh?.missing_count ?? '-'}
                valueStyle={{ color: (fresh?.missing_count ?? 0) > 0 ? '#cf1322' : undefined }}
              />
            </Col>
            <Col span={6}>
              <Statistic
                title="New unregistered"
                value={fresh?.new_unregistered_count ?? '-'}
                valueStyle={{
                  color: (fresh?.new_unregistered_count ?? 0) > 0 ? '#fa8c16' : undefined,
                }}
              />
            </Col>
          </Row>
          <Title level={5} className={styles.subTitle}>
            Ontology scale
          </Title>
          <Row gutter={16} className={styles.bucketRow}>
            <Col span={4} className={styles.bucketCol}>
              <Statistic title="Entities" value={scale?.entity_count ?? '-'} />
            </Col>
            <Col span={5} className={styles.bucketCol}>
              <Statistic title="Core flows" value={scale?.core_flow_count ?? '-'} />
            </Col>
            <Col span={5} className={styles.bucketCol}>
              <Statistic
                title="Cross-object flows"
                value={scale?.cross_object_flow_count ?? '-'}
              />
            </Col>
            <Col span={5} className={styles.bucketCol}>
              <Statistic
                title="Census test points"
                value={scale?.census_test_points ?? '-'}
              />
            </Col>
            <Col span={5} className={styles.bucketCol}>
              <Statistic title="Census pages" value={scale?.census_pages_count ?? '-'} />
            </Col>
          </Row>
          <Title level={5} className={styles.subTitle}>
            Open gaps ({ontology.gap_count})
          </Title>
          {ontology.gaps.length > 0 ? (
            <div>
              {ontology.gaps.map((gap, idx) => (
                <div key={`${gap.type}-${idx}`} className={styles.evidenceItem}>
                  <Tag color="volcano">{GAP_TYPE_LABELS[gap.type] || gap.type}</Tag>
                  <Paragraph
                    className={styles.reasonText}
                    ellipsis={{ rows: 2, expandable: true, symbol: 'more' }}
                  >
                    {gap.detail}
                  </Paragraph>
                </div>
              ))}
            </div>
          ) : (
            <Text type="secondary">No open gaps</Text>
          )}
        </>
      )}
    </Card>
  );
};

// ─── Page root ──────────────────────────────────────────────────────────

const ProjectOverview: React.FC = () => {
  const [loading, setLoading] = useState<boolean>(true);
  const [resp, setResp] = useState<ProjectOverviewResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const projectId = getProjectIdFromUrlOrStorage(window.location.search);

  const fetchData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getProjectOverview({ projectId });
      setResp(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setResp(null);
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  useEffect(() => {
    if (error) {
      message.error(`Failed to load project overview: ${error}`);
    }
  }, [error]);

  const overview = resp?.overview ?? null;

  return (
    <div className={styles.page}>
      <div className={styles.header}>
        <div>
          <Title level={4} className={styles.pageTitle}>
            Project Overview
          </Title>
          <Text type="secondary">
            {resp?.project ? `Project: ${resp.project}` : `Project ID: ${projectId || '-'}`}
            {overview?.generated_at ? ` · packaged at ${overview.generated_at}` : ''}
          </Text>
        </div>
        <Button icon={<ReloadOutlined />} onClick={() => fetchData()} loading={loading}>
          Refresh
        </Button>
      </div>

      {error && (
        <Alert
          type="error"
          showIcon
          message="Load failed"
          description={error}
          className={styles.alert}
        />
      )}

      {loading ? (
        <div className={styles.centerWrap}>
          <Spin size="large" tip="Loading..." />
        </div>
      ) : !resp || !resp.report_found || !overview ? (
        <Empty
          description={
            <span>
              No overview data
              <br />
              <Text type="secondary" style={{ fontSize: 12 }}>
                Run the packager first:
                <br />
                python -m
                semantic_harness._95_project_overview.packager --project &lt;slug&gt;
              </Text>
            </span>
          }
          className={styles.centerWrap}
        />
      ) : (
        <Tabs
          defaultActiveKey="overview"
          destroyInactiveTabPane={false}
          items={[
            {
              key: 'overview',
              label: 'Overview',
              children: (
                <>
                  <CasePipelineSection
                    pipeline={overview.case_pipeline}
                    verdicts={overview.verdict_breakdown}
                  />
                  <PageInventorySection
                    pages={overview.page_inventory.pages}
                    writableCount={overview.page_inventory.writable_page_count}
                  />
                  <PermissionMatrixSection matrix={overview.permission_matrix} />
                  <CoverageMapSection coverage={overview.coverage_map} />
                  <VerdictBreakdownSection
                    breakdown={overview.verdict_breakdown}
                    platform={overview.case_pipeline?.platform_execution}
                  />
                  <PagePairsSection pairs={overview.page_pairs} />
                  <OntologyUsageSection ontology={overview.ontology_usage} />
                </>
              ),
            },
            {
              key: 'code-coverage',
              label: 'Code Coverage',
              children: (
                <CodeCoverageTab projectId={projectId} project={resp?.project ?? null} />
              ),
            },
          ]}
        />
      )}
    </div>
  );
};

export default ProjectOverview;
