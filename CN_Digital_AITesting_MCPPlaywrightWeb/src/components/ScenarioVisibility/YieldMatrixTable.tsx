/**
 * Spec: visualize-complex-scenario-process ADD 1 — Scenario Yield matrix.
 *
 * One row per scenario family from scenario_yield_matrix.json:
 *   scenario_id / routed / generated / dropped_total (clickable → drill-down
 *   drawer) / top-3 drop reasons / >12-step case count.
 * Badges: P70/P71/NJ-* rows → "复杂场景 Complex"; rows with >12-step cases
 * → "长旅程 Long Journey" (per-row counts computed from
 * generated_cases_v2_resolved.json).
 *
 * Expandable rows list the generated cases of the family; clicking a case
 * opens the JourneyDetailModal.
 * Missing matrix → bilingual empty state, the tab must NOT crash.
 */
import { useMemo, type FC } from 'react';
import { Button, Empty, Space, Spin, Statistic, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ReloadOutlined } from '@ant-design/icons';
import { useHarnessArtifact } from './useHarnessArtifact';
import { asObject, isComplexScenario, LONG_JOURNEY_THRESHOLD, SCENARIO_LEGEND, scenarioLabel } from './lib';
import type { GeneratedCasesResolved, ResolvedCase, ScenarioYieldMatrix, StageFunnel } from './types';

const { Text } = Typography;

interface MatrixRowVm {
  key: string;
  scenarioId: string;
  routed: number;
  generated: number;
  droppedTotal: number;
  droppedTop: { reason: string; count: number }[];
  /** null = resolved artifact unavailable (count unknown). */
  longCount: number | null;
}

interface Props {
  project: string | null | undefined;
  onOpenScenario: (scenarioId: string) => void;
  onOpenStage: (stageName: string) => void;
  onOpenCase: (caseName: string) => void;
}

const YieldMatrixTable: FC<Props> = ({ project, onOpenScenario, onOpenStage, onOpenCase }) => {
  const matrix = useHarnessArtifact<ScenarioYieldMatrix>(project, 'scenario_yield_matrix.json');
  const resolved = useHarnessArtifact<GeneratedCasesResolved>(
    project,
    'generated_cases_v2_resolved.json',
    true,
    { full: true },
  );
  const funnel = useHarnessArtifact<StageFunnel>(project, 'stage_funnel.json');

  const matrixData = asObject<ScenarioYieldMatrix>(matrix.data);
  const resolvedData = asObject<GeneratedCasesResolved>(resolved.data);
  const funnelData = asObject<StageFunnel>(funnel.data);

  const casesByScenario = useMemo(() => {
    const map = new Map<string, ResolvedCase[]>();
    (resolvedData?.cases ?? []).forEach((c) => {
      const sid = c.scenario_id ?? '';
      const list = map.get(sid);
      if (list) list.push(c);
      else map.set(sid, [c]);
    });
    return map;
  }, [resolvedData]);

  const longCounts = useMemo(() => {
    const map = new Map<string, number>();
    (resolvedData?.cases ?? []).forEach((c) => {
      if ((c.steps?.length ?? 0) > LONG_JOURNEY_THRESHOLD) {
        const sid = c.scenario_id ?? '';
        map.set(sid, (map.get(sid) ?? 0) + 1);
      }
    });
    return map;
  }, [resolvedData]);

  const rows: MatrixRowVm[] = useMemo(() => {
    const entries = Object.entries(matrixData?.rows ?? {});
    // Complex families first, then natural id order — the tab is ABOUT them.
    entries.sort(([a], [b]) => {
      const ca = isComplexScenario(a) ? 0 : 1;
      const cb = isComplexScenario(b) ? 0 : 1;
      if (ca !== cb) return ca - cb;
      return a.localeCompare(b, undefined, { numeric: true });
    });
    return entries.map(([sid, row]) => ({
      key: sid || '(unassigned)',
      scenarioId: sid,
      routed: row.routed ?? 0,
      generated: row.generated ?? 0,
      droppedTotal: row.dropped_total ?? 0,
      droppedTop: Object.entries(row.dropped ?? {})
        .filter(([, n]) => n > 0)
        .map(([reason, count]) => ({ reason, count }))
        .sort((a, b) => b.count - a.count)
        .slice(0, 3),
      longCount: resolvedData ? (longCounts.get(sid) ?? 0) : null,
    }));
  }, [matrixData, resolvedData, longCounts]);

  const columns: ColumnsType<MatrixRowVm> = [
    {
      title: 'Scenario 场景族',
      dataIndex: 'scenarioId',
      render: (sid: string, record) => (
        <Space direction="vertical" size={2}>
          <Text strong style={{ color: '#1f1f1f' }}>
            {scenarioLabel(sid)}
          </Text>
          <Space size={4} wrap>
            {isComplexScenario(sid) && <Tag color="purple">Complex 复杂场景</Tag>}
            {(record.longCount ?? 0) > 0 && <Tag color="geekblue">Long Journey 长旅程</Tag>}
          </Space>
        </Space>
      ),
    },
    { title: 'Routed 路由', dataIndex: 'routed', width: 90, align: 'right' },
    { title: 'Generated 生成', dataIndex: 'generated', width: 110, align: 'right' },
    {
      title: 'Dropped 丢弃',
      dataIndex: 'droppedTotal',
      width: 100,
      align: 'right',
      render: (n: number, record) =>
        n > 0 ? (
          <Button
            type="link"
            danger
            size="small"
            style={{ padding: 0 }}
            onClick={() => onOpenScenario(record.scenarioId)}
          >
            {n} →
          </Button>
        ) : (
          <Text type="secondary">0</Text>
        ),
    },
    {
      title: 'Top Drop Reasons 丢弃原因 Top3',
      dataIndex: 'droppedTop',
      render: (top: { reason: string; count: number }[]) =>
        top.length === 0 ? (
          <Text type="secondary">—</Text>
        ) : (
          <Space size={4} wrap>
            {top.map((t) => (
              <Tag key={t.reason} color="orange">
                {t.reason} × {t.count}
              </Tag>
            ))}
          </Space>
        ),
    },
    {
      title: '>12-step Cases >12步用例',
      dataIndex: 'longCount',
      width: 140,
      align: 'right',
      render: (n: number | null) =>
        n === null ? <Text type="secondary">—</Text> : n > 0 ? <Text strong>{n}</Text> : <Text type="secondary">0</Text>,
    },
  ];

  if (matrix.status === 'loading') {
    return (
      <div style={{ textAlign: 'center', padding: 32 }}>
        <Spin />
      </div>
    );
  }

  if (matrix.status === 'missing' || matrix.status === 'error' || !matrixData) {
    // Corrupt payloads land here too (asObject returns null) — never crash.
    return (
      <Empty
        image={Empty.PRESENTED_IMAGE_SIMPLE}
        description={
          <span>
            No yield matrix yet — run the harness pipeline first 尚无产量矩阵，请先运行 harness pipeline
          </span>
        }
      >
        {matrix.status === 'error' && (
          <Button size="small" icon={<ReloadOutlined />} onClick={matrix.reload}>
            Retry 重试
          </Button>
        )}
      </Empty>
    );
  }

  const summary = matrixData.summary;
  const droppedStages = (funnelData?.stages ?? []).filter((s) => (s.dropped ?? []).length > 0);

  return (
    <div>
      {summary && (
        <Space size="large" wrap style={{ marginBottom: 12 }}>
          <Statistic title="Generated 生成" value={summary.total_generated ?? '—'} />
          <Statistic title="Dropped 丢弃" value={summary.dropped_total_sum ?? '—'} />
          <Statistic title=">12-step cases >12 步用例" value={summary.over_12_step_cases ?? '—'} />
          {(summary.p71_pending_approval ?? 0) > 0 && (
            <Statistic title="P71 Pending approval 待审批" value={summary.p71_pending_approval} />
          )}
        </Space>
      )}

      {/* Scenario-ID legend: the matrix rows are scenario families (P1, P17,
          P70, ...) — without this a first-time reader sees only bare codes. */}
      <div style={{ marginBottom: 12, padding: '8px 12px', background: '#fafafa', borderRadius: 6 }}>
        <Text type="secondary" style={{ marginRight: 8, fontSize: 12 }}>
          Scenario ID legend 场景编号图例:
        </Text>
        <Space size={[12, 4]} wrap>
          {SCENARIO_LEGEND.map((l) => (
            <Text key={l.range} style={{ fontSize: 12 }}>
              <Text strong style={{ fontSize: 12 }}>{l.range}</Text>
              <Text type="secondary" style={{ fontSize: 12 }}> {l.label}</Text>
            </Text>
          ))}
        </Space>
      </div>

      {droppedStages.length > 0 && (
        <div style={{ marginBottom: 12 }}>
          <Text type="secondary" style={{ marginRight: 8 }}>
            Stage drops 阶段丢弃 (click to drill down 点击钻取):
          </Text>
          {droppedStages.map((s) => (
            <Tag key={s.name} color="orange" style={{ cursor: 'pointer' }} onClick={() => onOpenStage(s.name)}>
              {s.name} × {(s.dropped ?? []).length}
            </Tag>
          ))}
        </div>
      )}

      <Table<MatrixRowVm>
        size="small"
        rowKey="key"
        columns={columns}
        dataSource={rows}
        pagination={false}
        expandable={{
          expandedRowRender: (record) => {
            if (!resolvedData) {
              return (
                <Text type="secondary">
                  generated_cases_v2_resolved not loaded resolved 用例工件未加载
                </Text>
              );
            }
            const cases = casesByScenario.get(record.scenarioId) ?? [];
            if (cases.length === 0) {
              return <Text type="secondary">No generated cases for this scenario 该场景暂无已生成用例</Text>;
            }
            return (
              <div>
                {cases.map((c, i) => (
                  <div key={`${c.case_name}-${i}`} style={{ padding: '2px 0' }}>
                    <Button type="link" size="small" style={{ padding: 0 }} onClick={() => onOpenCase(c.case_name)}>
                      {c.case_name}
                    </Button>
                    <Tag style={{ marginLeft: 8 }}>{c.steps?.length ?? 0} steps 步</Tag>
                    {(c.steps?.length ?? 0) > LONG_JOURNEY_THRESHOLD && (
                      <Tag color="geekblue">Long Journey 长旅程</Tag>
                    )}
                  </div>
                ))}
              </div>
            );
          },
        }}
      />

      <Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 8 }}>
        Matrix generated at 矩阵生成于 {matrixData.generated_at || '—'} · Click a dropped count or stage tag for the
        drop drill-down; click a case name for its journey steps 点击「丢弃」数字或阶段标签查看丢弃名单，点击用例名查看旅程步骤.
      </Text>
    </div>
  );
};

export default YieldMatrixTable;
