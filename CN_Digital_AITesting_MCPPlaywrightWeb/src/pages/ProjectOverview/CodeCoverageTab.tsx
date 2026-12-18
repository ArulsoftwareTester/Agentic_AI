import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert,
  Card,
  Col,
  Empty,
  Progress,
  Row,
  Spin,
  Statistic,
  Table,
  Tag,
  Tooltip,
  Typography,
} from 'antd';
import type { ColumnsType } from 'antd/es/table/interface';
import {
  CheckCircleOutlined,
  ExclamationCircleOutlined,
  MinusCircleOutlined,
} from '@ant-design/icons';
import styles from './index.module.less';
import ReactECharts from 'echarts-for-react';
import type {
  CodeCoverageResponse,
  CoveragePageRow,
  HealedCaseDetail,
  JsCoverageSummary,
  PolicyHealBlock,
} from '@/api/codeCoverageApi';
import { getCodeCoverage } from '@/api/codeCoverageApi';
import { useZoomSafeEChartsCoords } from '@/utils/echartsZoomSafe';

const { Title, Text } = Typography;

/* ============================================================
 * CodeCoverageTab.tsx — Code Coverage tab (Code Coverage Spec P3)
 *
 * One tab a PM/tester can read (no code) to answer "what's our
 * coverage?" in 10 seconds:
 *   - one-sentence executive summary
 *   - 3 KPI cards (Pages / Elements / JS code) + Not-Tested card
 *   - page heatmap table with client-side drill-down
 *   - Suggested Next Tests + trend (>= 2 history points)
 *
 * Data: MCP GET /api2/code-coverage (packaged code_coverage.json).
 * Fetched ONCE on first tab activation (this component mounts only
 * when the tab is first opened), cached in state, never refetched on
 * tab switches. report_found=false → empty state, never fabricated.
 * ============================================================ */

// ─── Coverage color legend (🟢 ≥ 80% | 🟡 50–79% | 🔴 < 50% | ⚪ n/a) ────

function coverageColor(ratio: number | null | undefined): string {
  if (ratio === null || ratio === undefined) return '#bfbfbf';
  if (ratio >= 0.8) return '#52c41a';
  if (ratio >= 0.5) return '#faad14';
  return '#cf1322';
}

function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined) return '-';
  return `${(value * 100).toFixed(1)}%`;
}

// ─── Heatmap table columns ───────────────────────────────────────────────

const pageColumns: ColumnsType<CoveragePageRow> = [
  {
    title: 'Page',
    dataIndex: 'page',
    key: 'page',
    render: (v: string, record) => (
      <>
        <Text strong>{v}</Text>
        {record.unreliable ? (
          <Tooltip title="Unreliable census (<20% visible) — elements excluded from totals">
            <Tag color="volcano" style={{ marginLeft: 6 }}>
              Low
            </Tag>
          </Tooltip>
        ) : null}
        {record.guarded ? (
          <Tooltip title="Access-guarded page (RBAC) — its UI is replaced by an access guard for the test account, so registered elements cannot render; excluded from coverage totals">
            <Tag color="purple" style={{ marginLeft: 6 }}>
              RBAC
            </Tag>
          </Tooltip>
        ) : null}
      </>
    ),
  },
  {
    title: 'Elements hit',
    key: 'elements_hit',
    align: 'right',
    width: 130,
    render: (_: unknown, record) => {
      if (record.unreliable) return '-';
      if (record.guarded) {
        return (
          <Tooltip title="Excluded — RBAC-guarded page cannot render its elements for the test account">
            <Text type="secondary">excluded</Text>
          </Tooltip>
        );
      }
      if (record.element_hit === null || record.element_hit === undefined) {
        return (
          <Tooltip title="No elements registered for this page in the registry snapshot">
            <Text type="secondary">0 / {record.element_total}</Text>
          </Tooltip>
        );
      }
      return `${record.element_hit} / ${record.element_total}`;
    },
  },
  {
    title: 'Element cov',
    dataIndex: 'element_ratio',
    key: 'element_ratio',
    align: 'right',
    width: 130,
    defaultSortOrder: 'ascend',
    sorter: (a, b) => (a.element_ratio ?? 2) - (b.element_ratio ?? 2),
    render: (v: number | null, record) => {
      if (record.unreliable) return <Text type="secondary">n/a · low census</Text>;
      if (record.guarded) {
        return (
          <Tooltip title="Excluded — RBAC-guarded page cannot render its elements for the test account">
            <Text type="secondary">excluded · RBAC</Text>
          </Tooltip>
        );
      }
      if (v === null || v === undefined) {
        return (
          <Tooltip title="No elements registered for this page — nothing to measure">
            <Text type="secondary">n/a</Text>
          </Tooltip>
        );
      }
      return (
        <Text strong style={{ color: coverageColor(v) }}>
          {formatPercent(v)}
        </Text>
      );
    },
  },
  {
    title: 'JS cov',
    dataIndex: 'js_executed_ratio',
    key: 'js_executed_ratio',
    align: 'right',
    width: 100,
    render: (v: number | null) =>
      v === null ? (
        <Tooltip title="No JS coverage yet — no mapped run has visited this page">
          <Text type="secondary">—</Text>
        </Tooltip>
      ) : (
        <Text style={{ color: coverageColor(v) }}>{formatPercent(v)}</Text>
      ),
  },
  {
    title: 'Cases',
    dataIndex: 'case_count',
    key: 'case_count',
    align: 'right',
    width: 110,
    sorter: (a, b) => a.case_count - b.case_count,
    render: (v: number, record) =>
      v === 0 ? (
        <Tooltip title={record.unreliable ? 'Unreliable census page' : 'Never run'}>
          <Text type="secondary">{record.unreliable ? 'n/a' : 'never run'}</Text>
        </Tooltip>
      ) : (
        <Tag color="blue">{v} cases</Tag>
      ),
  },
];

// ─── JS coverage charts (spec Phase P4, real CDP precise coverage) ───────

const EXEC_COLOR = '#52c41a';
const UNEXEC_COLOR = '#e8e8e8';

function shortScriptName(url: string): string {
  const raw = url.split('/').pop() || url;
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw;
  }
}

const JsCoverageCharts = ({ js }: { js: JsCoverageSummary }) => {
  const scripts = js.scripts ?? [];
  if (!js.found || scripts.length === 0) return null;
  const ratio = js.executed_ratio ?? 0;

  const donutOption = {
    tooltip: { trigger: 'item' },
    title: {
      text: formatPercent(js.executed_ratio),
      subtext: 'executed',
      left: 'center',
      top: '38%',
      textStyle: { fontSize: 22, fontWeight: 700, color: coverageColor(js.executed_ratio) },
      subtextStyle: { fontSize: 12, color: '#8c8c8c' },
    },
    series: [
      {
        type: 'pie',
        radius: ['58%', '82%'],
        center: ['50%', '50%'],
        label: { show: false },
        silent: false,
        data: [
          { name: 'Executed bytes', value: Math.round(ratio * 100), itemStyle: { color: EXEC_COLOR } },
          { name: 'Never executed bytes', value: Math.round((1 - ratio) * 100), itemStyle: { color: UNEXEC_COLOR } },
        ],
      },
    ],
  };

  const names = scripts.map((s) => shortScriptName(s.url));
  const height = 56 + scripts.length * 30;
  const barOption = {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params: { dataIndex: number }[]) => {
        const script = scripts[params[0]?.dataIndex as number];
        if (!script) return '';
        return `${shortScriptName(script.url)}<br/>executed ${script.executed_bytes.toLocaleString()} / `
          + `${script.total_bytes.toLocaleString()} bytes (${formatPercent(script.ratio)})`;
      },
    },
    grid: { left: 200, right: 30, top: 10, bottom: 24 },
    xAxis: { type: 'value', axisLabel: { formatter: (v: number) => `${Math.round(v / 1024)}KB` } },
    yAxis: {
      type: 'category',
      data: names,
      axisLabel: { width: 190, overflow: 'truncate', fontSize: 11 },
    },
    series: [
      {
        name: 'Executed',
        type: 'bar',
        stack: 'bytes',
        barWidth: 16,
        itemStyle: { color: EXEC_COLOR },
        data: scripts.map((s) => s.executed_bytes),
      },
      {
        name: 'Never executed',
        type: 'bar',
        stack: 'bytes',
        barWidth: 16,
        itemStyle: { color: UNEXEC_COLOR },
        data: scripts.map((s) => Math.max(0, s.total_bytes - s.executed_bytes)),
      },
    ],
  };

  return (
    <Card className={styles.sectionCard} size="small">
      <Title level={5} className={styles.sectionTitle}>
        JS Code Coverage
      </Title>
      <Text type="secondary" className={styles.sectionHint}>
        CDP V8 precise coverage · union of {js.runs ?? 0} real runs · per-page
        ratio is a lower bound (shared SPA bundle)
        {(js.views_unmapped?.length ?? 0) > 0
          ? ` · unmapped views: ${js.views_unmapped!.join(', ')}`
          : ''}
      </Text>
      <Row gutter={16} align="middle">
        <Col span={6}>
          <ReactECharts option={donutOption} style={{ height: 200 }} notMerge lazyUpdate />
        </Col>
        <Col span={18}>
          <ReactECharts option={barOption} style={{ height }} notMerge lazyUpdate />
        </Col>
      </Row>
    </Card>
  );
};

// ─── Trend mini bars (>= 2 history points only, no extra deps) ───────────

const TrendSection = ({
  trend,
}: {
  trend: { date: string; page_ratio: number | null; element_ratio: number | null }[];
}) => {
  const first = trend[0];
  const last = trend[trend.length - 1];
  const rows = [
    { label: 'Pages', from: first.page_ratio, to: last.page_ratio, color: '#00359b' },
    { label: 'Elements', from: first.element_ratio, to: last.element_ratio, color: '#722ed1' },
  ];
  return (
    <Card className={styles.sectionCard} size="small">
      <Title level={5} className={styles.sectionTitle}>
        Coverage Trend
      </Title>
      <Text type="secondary" className={styles.sectionHint}>
        {trend.length} recorded runs · {first.date} → {last.date}
      </Text>
      {rows.map((r) => (
        <div key={r.label} className={styles.trendRow}>
          <Text strong className={styles.trendLabel}>
            {r.label}
          </Text>
          <div className={styles.trendBarWrap}>
            <Progress
              percent={Math.round((r.to ?? 0) * 100)}
              strokeColor={r.color}
              size="small"
              format={() => formatPercent(r.to)}
            />
          </div>
          <Text type="secondary" className={styles.trendDelta}>
            from {formatPercent(r.from)}
          </Text>
        </div>
      ))}
    </Card>
  );
};

// ─── Policy-heal snapshot (stale write-success cases healed to walls) ────
// Interactive: donut slices / page tags click-filter the drill-down table
// (same facet toggles off on a second click; "Clear filters" resets all).

const HEAL_SLICE_COLORS = ['#00359b', '#722ed1', '#13c2c2', '#fa8c16', '#eb2f96'];
const STALE_SUFFIX = ' stale';
const STAMPED_SLICE = 'Element-level stamped (not in baseline)';

interface HealFilter {
  scenario?: string;
  kind?: string;
  page?: string;
}

const healKindTag = (kind: string) => {
  if (kind === 'rewritten') return <Tag color="orange">steps rewritten</Tag>;
  if (kind === 'stamped') return <Tag color="purple">element stamped</Tag>;
  return <Tag>kept neutral</Tag>;
};

const healCaseColumns: ColumnsType<HealedCaseDetail> = [
  {
    title: 'Case',
    dataIndex: 'name',
    key: 'name',
    render: (v: string) => (
      <Text style={{ fontSize: 12 }}>{v}</Text>
    ),
  },
  {
    title: 'Scenario',
    dataIndex: 'scenario_id',
    key: 'scenario_id',
    width: 95,
    render: (v: string) => <Tag color="blue">{v}</Tag>,
  },
  {
    title: 'Page',
    dataIndex: 'page',
    key: 'page',
    width: 150,
    render: (v: string) => <Text style={{ fontSize: 12 }}>{v}</Text>,
  },
  {
    title: 'Heal',
    dataIndex: 'kind',
    key: 'kind',
    width: 135,
    render: (v: string) => healKindTag(v),
  },
];

const PolicyHealSection = ({ block }: { block: PolicyHealBlock }) => {
  const [healFilter, setHealFilter] = useState<HealFilter | null>(null);
  // global.css zoom: 0.75 shifts zrender hit-testing by 1/zoom; rewrite
  // event coords to chart-logical px so donut clicks/tooltips land right.
  const donutRef = useRef<ReactECharts | null>(null);
  const getDonutChart = useCallback(
    () => donutRef.current?.getEchartsInstance() ?? null,
    [],
  );
  const donutWrapRef = useZoomSafeEChartsCoords(getDonutChart);
  if (!block.found) return null;
  const staleEntries = Object.entries(block.stale_by_scenario ?? {}).sort(
    (a, b) => b[1] - a[1],
  );
  const healedCases = block.healed_cases ?? [];
  const healedTotal = (block.stale_cases ?? 0) + (block.element_level_stamped ?? 0);
  const wallBefore = block.wall_total_before ?? 0;
  const wallAfter = block.wall_total_after ?? 0;
  const residual = block.residual_positive_after_heal ?? 0;
  const baselineName = (block.baseline_source ?? '').split(/[\\/]/).pop();

  // Toggle one filter facet (scenario / kind / page); clearing the last
  // active facet resets to "show all".
  const setFacet = (facet: keyof HealFilter, value: string) =>
    setHealFilter((prev) => {
      const next: HealFilter = { ...prev };
      if (next[facet] === value) delete next[facet];
      else next[facet] = value;
      return Object.keys(next).length > 0 ? next : null;
    });

  // Non-matching donut slices dim while a filter is active.
  const sliceOpacity = (sid: string | null, kind: string | null): number => {
    if (!healFilter) return 1;
    if (healFilter.scenario) return sid === healFilter.scenario ? 1 : 0.25;
    if (healFilter.kind) return kind === healFilter.kind ? 1 : 0.25;
    return 1;
  };

  // Donut: stale cases by scenario + the element-level stamped slice, so the
  // center total (healedTotal) always equals stale + stamped.
  const donutOption = {
    tooltip: { trigger: 'item', formatter: '{b}: {c} cases ({d}%)' },
    title: {
      text: `${healedTotal}`,
      subtext: 'cases healed',
      left: 'center',
      top: '38%',
      textStyle: { fontSize: 22, fontWeight: 700, color: '#00359b' },
      subtextStyle: { fontSize: 12, color: '#8c8c8c' },
    },
    series: [
      {
        type: 'pie',
        radius: ['58%', '82%'],
        center: ['50%', '50%'],
        label: { show: false },
        data: [
          ...staleEntries.map(([sid, count], i) => ({
            name: `${sid}${STALE_SUFFIX}`,
            value: count,
            itemStyle: {
              color: HEAL_SLICE_COLORS[i % HEAL_SLICE_COLORS.length],
              opacity: sliceOpacity(sid, null),
            },
          })),
          {
            name: STAMPED_SLICE,
            value: block.element_level_stamped ?? 0,
            itemStyle: { color: '#bfbfbf', opacity: sliceOpacity(null, 'stamped') },
          },
        ],
      },
    ],
  };

  const onDonutClick = (params: { name?: string }) => {
    const name = params?.name ?? '';
    if (name === STAMPED_SLICE) setFacet('kind', 'stamped');
    else if (name.endsWith(STALE_SUFFIX)) {
      setFacet('scenario', name.slice(0, -STALE_SUFFIX.length));
    }
  };

  // Horizontal bars: role_wall case total before vs after the heal.
  const wallBarOption = {
    tooltip: { trigger: 'item', formatter: '{b}: {c} role_wall cases' },
    grid: { left: 90, right: 50, top: 14, bottom: 24 },
    xAxis: { type: 'value' },
    yAxis: {
      type: 'category',
      data: ['Before heal', 'After heal'],
      axisLabel: { fontSize: 11 },
    },
    series: [
      {
        type: 'bar',
        barWidth: 18,
        label: { show: true, position: 'right', fontWeight: 700 },
        data: [
          { value: wallBefore, itemStyle: { color: '#bfbfbf' } },
          { value: wallAfter, itemStyle: { color: '#52c41a' } },
        ],
      },
    ],
  };

  const filteredCases = healedCases.filter(
    (c) =>
      (!healFilter?.scenario || c.scenario_id === healFilter.scenario) &&
      (!healFilter?.kind || c.kind === healFilter.kind) &&
      (!healFilter?.page || c.page === healFilter.page),
  );

  const activeFilterTags: { key: string; label: string; facet: keyof HealFilter; value: string }[] = [];
  if (healFilter?.scenario) {
    activeFilterTags.push({
      key: 'scenario',
      label: `Scenario: ${healFilter.scenario}`,
      facet: 'scenario',
      value: healFilter.scenario,
    });
  }
  if (healFilter?.kind) {
    activeFilterTags.push({
      key: 'kind',
      label: 'Kind: element stamped',
      facet: 'kind',
      value: healFilter.kind,
    });
  }
  if (healFilter?.page) {
    activeFilterTags.push({
      key: 'page',
      label: `Page: ${healFilter.page}`,
      facet: 'page',
      value: healFilter.page,
    });
  }

  return (
    <Card className={styles.sectionCard} size="small">
      <Title level={5} className={styles.sectionTitle}>
        Policy Heal Snapshot
      </Title>
      <Text type="secondary" className={styles.sectionHint}>
        {healedTotal} write-success cases on matrix-readonly pages healed into
        role_wall negatives · permission matrix upgraded{' '}
        {block.matrix_upgrade_date ?? 'n/a'} · diffed against {baselineName}
      </Text>
      <Row gutter={16} align="middle">
        <Col span={6}>
          <div ref={donutWrapRef}>
            <ReactECharts
              ref={donutRef}
              option={donutOption}
              style={{ height: 200 }}
              notMerge
              lazyUpdate
              onEvents={{ click: onDonutClick }}
            />
          </div>
        </Col>
        <Col span={18}>
          <Row gutter={16}>
            <Col span={6}>
              <Statistic
                title="Cases healed"
                value={healedTotal}
                valueStyle={{ fontWeight: 700, color: '#00359b' }}
              />
            </Col>
            <Col span={6}>
              <Statistic
                title="Steps rewritten"
                value={block.steps_rewritten ?? 0}
                valueStyle={{ fontWeight: 700 }}
              />
            </Col>
            <Col span={6}>
              <Statistic
                title="Steps kept neutral"
                value={block.steps_kept_neutral ?? 0}
                valueStyle={{ fontWeight: 700 }}
              />
            </Col>
            <Col span={6}>
              <Statistic
                title="Residual write-success"
                value={residual}
                valueStyle={{
                  fontWeight: 700,
                  color: residual === 0 ? '#52c41a' : '#cf1322',
                }}
                prefix={residual === 0 ? <CheckCircleOutlined /> : <ExclamationCircleOutlined />}
              />
            </Col>
          </Row>
          <ReactECharts
            option={wallBarOption}
            style={{ height: 130, marginTop: 8 }}
            notMerge
            lazyUpdate
          />
          {/* Tags reflect the drill-down domain (healed cases per page) —
              NOT wall_by_page_after, which also counts pre-existing walls
              and would click-filter to zero rows for untouched pages. */}
          <div className={styles.unhitTags}>
            <Text type="secondary" style={{ fontSize: 12, marginRight: 4 }}>
              Pages (click to filter):
            </Text>
            {Object.entries(
              healedCases.reduce<Record<string, number>>((acc, c) => {
                acc[c.page] = (acc[c.page] ?? 0) + 1;
                return acc;
              }, {}),
            )
              .sort((a, b) => b[1] - a[1])
              .map(([p, n]) => (
                <Tooltip
                  key={p}
                  title={`${block.wall_by_page_after?.[p] ?? 0} role_wall cases on this page after the heal (incl. pre-existing walls)`}
                >
                  <Tag
                    color="purple"
                    style={{
                      cursor: 'pointer',
                      opacity: !healFilter?.page || healFilter.page === p ? 1 : 0.45,
                    }}
                    onClick={() => setFacet('page', p)}
                  >
                    {p}: {n} healed
                  </Tag>
                </Tooltip>
              ))}
          </div>
        </Col>
      </Row>

      {/* Drill-down table — click-to-filter from the donut / page tags */}
      {healedCases.length > 0 && (
        <div style={{ marginTop: 12 }}>
          <div className={styles.unhitTags} style={{ marginBottom: 6 }}>
            <Text type="secondary" style={{ fontSize: 12 }}>
              Drill-down: showing {filteredCases.length} of {healedCases.length}{' '}
              healed cases — click a donut slice or a page tag to filter
            </Text>
            {activeFilterTags.map((t) => (
              <Tag
                key={t.key}
                color="geekblue"
                closable
                onClose={() => setFacet(t.facet, t.value)}
              >
                {t.label}
              </Tag>
            ))}
            {healFilter && (
              <a onClick={() => setHealFilter(null)} style={{ fontSize: 12 }}>
                Clear filters
              </a>
            )}
          </div>
          <Table<HealedCaseDetail>
            rowKey="name"
            size="small"
            columns={healCaseColumns}
            dataSource={filteredCases}
            pagination={{ pageSize: 8, size: 'small', hideOnSinglePage: true }}
            className={styles.table}
          />
        </div>
      )}
    </Card>
  );
};

// ─── Tab root ────────────────────────────────────────────────────────────

const CodeCoverageTab: React.FC<{
  projectId?: string | number | null;
  project?: string | null;
}> = ({ projectId, project }) => {
  const [loading, setLoading] = useState<boolean>(true);
  const [resp, setResp] = useState<CodeCoverageResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Fetches once on first tab activation (this component mounts only when
  // the tab pane is first rendered) — zero requests on page mount.
  const fetchData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getCodeCoverage({ projectId, project });
      setResp(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setResp(null);
    } finally {
      setLoading(false);
    }
  }, [projectId, project]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  if (loading) {
    return (
      <div className={styles.centerWrap}>
        <Spin size="large" tip="Loading coverage..." />
      </div>
    );
  }

  if (error) {
    return (
      <Alert
        type="error"
        showIcon
        message="Failed to load code coverage"
        description={error}
        className={styles.alert}
      />
    );
  }

  const coverage = resp?.coverage;
  if (!resp || !resp.report_found || !coverage) {
    return (
      <Empty
        description={
          <span>
            No coverage data
            <br />
            <Text type="secondary" style={{ fontSize: 12 }}>
              Run the packager first:
              <br />
              python -m semantic_harness._95_project_overview.packager --project &lt;slug&gt;
            </Text>
          </span>
        }
        className={styles.centerWrap}
      />
    );
  }

  const { summary, element_matching, pages, uncovered, trend } = coverage;
  const pageRatio = summary.page_coverage.ratio;
  const elemRatio = summary.element_coverage.ratio;
  const jsRatio = summary.js_coverage.executed_ratio;
  const notTestedPages = uncovered?.pages?.length ?? 0;
  const notTestedElements =
    (summary.element_coverage.total ?? 0) - (summary.element_coverage.hit ?? 0);

  // Coverage-by-Page denominator transparency: pages excluded from the
  // element-coverage math are shown WITH their reason, never silently.
  const guardedPages = pages.filter((p) => p.guarded).length;
  const lowCensusPages = pages.filter((p) => p.unreliable && !p.guarded).length;
  const noRegistryPages = pages.filter(
    (p) => !p.guarded && !p.unreliable && (p.element_total ?? 0) === 0,
  ).length;
  const measuredPages =
    pages.length - guardedPages - lowCensusPages - noRegistryPages;
  const excludedElementTotal = pages
    .filter((p) => p.guarded || p.unreliable)
    .reduce((acc, p) => acc + (p.element_total ?? 0), 0);

  // Match-failure diagnosability: a high unmatched_ratio explains a
  // suspiciously low element coverage — never silently absorbed.
  const matchWarnThreshold =
    element_matching?.unmatched_ratio_warn_threshold ?? 0.3;
  const matchWarn =
    element_matching &&
    element_matching.unmatched_ratio !== null &&
    element_matching.unmatched_ratio !== undefined &&
    element_matching.unmatched_ratio > matchWarnThreshold;

  return (
    <>
      {/* One-sentence executive summary — plain language, always first */}
      <Card className={styles.sectionCard} size="small">
        <Text strong style={{ fontSize: 16 }}>
          Automated tests cover{' '}
          <span style={{ color: coverageColor(pageRatio) }}>{formatPercent(pageRatio)}</span> of
          pages ·{' '}
          <span style={{ color: coverageColor(elemRatio) }}>{formatPercent(elemRatio)}</span> of
          registered elements
          {jsRatio !== null && jsRatio !== undefined ? (
            <>
              {' '}· <span style={{ color: coverageColor(jsRatio) }}>{formatPercent(jsRatio)}</span>{' '}
              of JS code
            </>
          ) : (
            ' · JS code coverage starts at Phase P4'
          )}
          .
        </Text>
        <div className={styles.legendRow}>
          <Tag color="green">● ≥ 80%</Tag>
          <Tag color="gold">● 50–79%</Tag>
          <Tag color="red">● &lt; 50%</Tag>
          <Tag>● not tested / n/a</Tag>
          {coverage.generated_at ? (
            <Text type="secondary" style={{ marginLeft: 8, fontSize: 12 }}>
              packaged at {coverage.generated_at}
            </Text>
          ) : null}
        </div>
      </Card>

      {/* KPI cards */}
      <Row gutter={16} className={styles.headlineRow}>
        <Col span={6}>
          <Card size="small" className={styles.sectionCard}>
            <Statistic
              title="Pages"
              value={summary.page_coverage.covered ?? '-'}
              suffix={`/ ${summary.page_coverage.total ?? '-'}`}
              valueStyle={{ color: coverageColor(pageRatio), fontWeight: 700 }}
            />
            <Text strong style={{ color: coverageColor(pageRatio) }}>
              {formatPercent(pageRatio)}
            </Text>
          </Card>
        </Col>
        <Col span={6}>
          <Card size="small" className={styles.sectionCard}>
            <Statistic
              title="Elements"
              value={summary.element_coverage.hit ?? '-'}
              suffix={`/ ${summary.element_coverage.total ?? '-'}`}
              valueStyle={{ color: coverageColor(elemRatio), fontWeight: 700 }}
            />
            <Text strong style={{ color: coverageColor(elemRatio) }}>
              {formatPercent(elemRatio)}
            </Text>
            {excludedElementTotal > 0 && (
              <div>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  denominator excludes {excludedElementTotal} elements on{' '}
                  {guardedPages + lowCensusPages} guarded/low-census pages
                </Text>
              </div>
            )}
            {matchWarn && (
              <div className={styles.matchWarn}>
                <ExclamationCircleOutlined style={{ color: '#fa8c16', marginRight: 4 }} />
                <Text type="warning" style={{ fontSize: 12 }}>
                  {element_matching?.unmatched} steps (
                  {formatPercent(element_matching?.unmatched_ratio)}) matched no registered
                  element — check locator drift / registry staleness
                </Text>
              </div>
            )}
          </Card>
        </Col>
        <Col span={6}>
          <Card size="small" className={styles.sectionCard}>
            <Statistic
              title="JS Code"
              value={jsRatio === null || jsRatio === undefined ? '—' : formatPercent(jsRatio)}
              valueStyle={{ color: coverageColor(jsRatio), fontWeight: 700 }}
              prefix={
                summary.js_coverage.found ? (
                  <CheckCircleOutlined />
                ) : (
                  <MinusCircleOutlined style={{ color: '#bfbfbf' }} />
                )
              }
            />
            <Text type="secondary" style={{ fontSize: 12 }}>
              {summary.js_coverage.note || 'CDP precise coverage'}
            </Text>
          </Card>
        </Col>
        <Col span={6}>
          <Card size="small" className={styles.sectionCard}>
            <Statistic
              title="Not Tested Yet"
              value={notTestedPages}
              suffix="pages"
              valueStyle={{ color: notTestedPages > 0 ? '#cf1322' : '#52c41a', fontWeight: 700 }}
            />
            <Text type="secondary" style={{ fontSize: 12 }}>
              {notTestedElements} elements never touched
            </Text>
          </Card>
        </Col>
      </Row>

      {/* JS coverage charts — donut + per-script executed/unexecuted bars */}
      <JsCoverageCharts js={summary.js_coverage} />

      {/* Policy-heal audit snapshot — only rendered for projects that had a
          heal event (found=false is omitted, never shown as an empty card) */}
      {coverage.policy_heal?.found ? <PolicyHealSection block={coverage.policy_heal} /> : null}

      {/* Page heatmap table — click a row to expand (client-side only) */}
      <Card className={styles.sectionCard} size="small">
        <Title level={5} className={styles.sectionTitle}>
          Coverage by Page
        </Title>
        <Text type="secondary" className={styles.sectionHint}>
          {pages.length} pages · {measuredPages} measured (worst first) ·{' '}
          {pages.length - measuredPages} excluded from element coverage (
          {guardedPages > 0 ? `${guardedPages} RBAC-guarded` : ''}
          {guardedPages > 0 && lowCensusPages > 0 ? ', ' : ''}
          {lowCensusPages > 0 ? `${lowCensusPages} low-census` : ''}
          {lowCensusPages + guardedPages > 0 && noRegistryPages > 0 ? ', ' : ''}
          {noRegistryPages > 0
            ? `${noRegistryPages} no registered elements`
            : ''}
          ) · click a row for cases and untouched elements
        </Text>
        <Table<CoveragePageRow>
          rowKey="page"
          size="small"
          columns={pageColumns}
          dataSource={pages}
          pagination={false}
          scroll={{ x: true }}
          className={styles.table}
          expandable={{
            expandedRowRender: (record) => (
              <div className={styles.drilldown}>
                <Text type="secondary">Cases ({record.cases.length}):</Text>
                <div className={styles.unhitTags}>
                  {record.cases.map((c, idx) => (
                    <Tag key={`${c}-${idx}`}>{c}</Tag>
                  ))}
                </div>
                {record.unhit_elements.length > 0 ? (
                  <>
                    <Text type="secondary">
                      Elements never touched (top {Math.min(record.unhit_elements.length, 20)}
                      {record.unhit_elements.length > 20 ? ` of ${record.unhit_elements.length}` : ''}):
                    </Text>
                    <div className={styles.unhitTags}>
                      {record.unhit_elements.slice(0, 20).map((el) => (
                        <Tag key={el} color="red">
                          {el}
                        </Tag>
                      ))}
                    </div>
                  </>
                ) : (
                  <div className={styles.unhitTags}>
                    <Tag color="green">All registered elements touched</Tag>
                  </div>
                )}
              </div>
            ),
            rowExpandable: () => true,
          }}
        />
      </Card>

      <Row gutter={16}>
        <Col span={14}>
          {/* Suggested Next Tests — sorted gap list, not a scoring engine */}
          <Card className={styles.sectionCard} size="small">
            <Title level={5} className={styles.sectionTitle}>
              Suggested Next Tests
            </Title>
            <Text type="secondary" className={styles.sectionHint}>
              Gaps turned into actions — not tested yet pages first, then lowest
              element coverage
            </Text>
            {(uncovered?.suggested_actions?.length ?? 0) > 0 ? (
              <ol className={styles.suggestedList}>
                {uncovered.suggested_actions.map((s, idx) => (
                  <li key={`${idx}-${s}`} className={styles.suggestedItem}>
                    {s}
                  </li>
                ))}
              </ol>
            ) : (
              <Empty description="No gaps — everything covered" />
            )}
          </Card>
        </Col>
        <Col span={10}>
          {/* Trend renders only when >= 2 history points exist */}
          {trend && trend.length >= 2 ? (
            <TrendSection trend={trend} />
          ) : (
            <Card className={styles.sectionCard} size="small">
              <Title level={5} className={styles.sectionTitle}>
                Coverage Trend
              </Title>
              <Text type="secondary" className={styles.sectionHint}>
                Needs 2+ recorded runs — each packager run appends one snapshot
              </Text>
              <Empty description={`Current snapshot only (${trend?.length ?? 0} point)`} />
            </Card>
          )}
        </Col>
      </Row>

      {/* Honest-scoping footnote (spec requirement) */}
      <Text type="secondary" style={{ fontSize: 12 }}>
        Scope note: JS coverage reflects only what executed during recorded case
        runs; Page/Element coverage is relative to the registry/census snapshots
        — coverage of the target app by our tests.
      </Text>
    </>
  );
};

export default CodeCoverageTab;
