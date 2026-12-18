/**
 * Spec: visualize-complex-scenario-process ADD 2 — Drop drill-down drawer.
 *
 * Answers "case 怎么变少了 / where did the cases go": opened by clicking a
 * matrix scenario row's dropped count or a stage dropped-count chip.
 *
 * Top banner  : 本次 run：生成 X / 丢弃 Y / DB 导入 Z — from
 *               pipeline_run_report.json db_comparison (expected_import /
 *               actual_import / expected_to_db / actual_to_db) + unique_dropped_count.
 * Grouped list: dropped cases merged from stage_funnel.json,
 *               supervision_report.json, case_semantic_audit.json and
 *               rejected_cases.json, aggregated by case_id + reason prefix
 *               (e.g. "threshold_gate × 19") with case names underneath.
 */
import { useMemo, type FC } from 'react';
import { Alert, Button, Collapse, Drawer, Empty, Space, Spin, Tag, Typography } from 'antd';
import { useHarnessArtifact } from './useHarnessArtifact';
import {
  asArray,
  asObject,
  caseMatchesScenario,
  collectDrops,
  DROP_SOURCE_LABEL,
  groupDrops,
  isSyntheticDropId,
  scenarioLabel,
} from './lib';
import type {
  CaseSemanticAudit,
  FaultSkipRecord,
  JourneySkipRecord,
  PipelineRunReportArtifact,
  RejectedCasesArtifact,
  StageFunnel,
  SupervisionReport,
} from './types';

const { Text } = Typography;

interface Props {
  open: boolean;
  onClose: () => void;
  project: string | null | undefined;
  /** Matrix scenario family filter (set when opened from a matrix row). */
  scenarioId?: string | null;
  /** Stage filter (set when opened from a stage dropped-count chip). */
  stageName?: string | null;
  /** Open the JourneyDetailModal for a real (non-synthetic) dropped case id. */
  onOpenCase?: (caseName: string) => void;
}

const fmt = (v: unknown): string => (typeof v === 'number' ? String(v) : '—');

const DropDrilldownDrawer: FC<Props> = ({ open, onClose, project, scenarioId, stageName, onOpenCase }) => {
  const enabled = open && !!project && project !== 'Unknown';
  const funnel = useHarnessArtifact<StageFunnel>(project, 'stage_funnel.json', enabled);
  const supervision = useHarnessArtifact<SupervisionReport>(project, 'supervision_report.json', enabled);
  // case_semantic_audit (~2MB) and pipeline_run_report (~100KB) exceed the MCP
  // endpoint's 50KB default truncation — request full payloads or the banner
  // renders placeholder dashes (JSON.parse fails on the truncated string).
  const semantic = useHarnessArtifact<CaseSemanticAudit>(
    project,
    'case_semantic_audit.json',
    enabled,
    { full: true },
  );
  const rejected = useHarnessArtifact<RejectedCasesArtifact>(project, 'rejected_cases.json', enabled);
  const journeySkips = useHarnessArtifact<JourneySkipRecord[]>(
    project,
    'journey_skip_records.json',
    enabled,
  );
  const faultSkips = useHarnessArtifact<FaultSkipRecord[]>(project, 'fault_skip_records.json', enabled);
  const runReport = useHarnessArtifact<PipelineRunReportArtifact>(
    project,
    'pipeline_run_report.json',
    enabled,
    { full: true },
  );

  const entries = useMemo(() => {
    const all = collectDrops(
      asObject(funnel.data),
      asObject(supervision.data),
      asObject(semantic.data),
      asObject(rejected.data),
      asArray(journeySkips.data),
      asArray(faultSkips.data),
    );
    return all.filter((e) => {
      if (stageName) return e.source === 'stage_funnel' && e.stage === stageName;
      if (scenarioId) return caseMatchesScenario(e.caseId, scenarioId);
      return true;
    });
  }, [
    funnel.data,
    supervision.data,
    semantic.data,
    rejected.data,
    journeySkips.data,
    faultSkips.data,
    scenarioId,
    stageName,
  ]);

  const groups = useMemo(() => groupDrops(entries), [entries]);

  const loading =
    funnel.status === 'loading' ||
    supervision.status === 'loading' ||
    semantic.status === 'loading' ||
    rejected.status === 'loading' ||
    journeySkips.status === 'loading' ||
    faultSkips.status === 'loading' ||
    runReport.status === 'loading';
  const allUnavailable = [funnel, supervision, semantic, rejected, journeySkips, faultSkips].every(
    (s) => s.status === 'missing' || s.status === 'error' || s.status === 'idle',
  );

  const runData = asObject<PipelineRunReportArtifact>(runReport.data);
  const db = runData?.db_comparison;

  const scopeLabel = scenarioId
    ? `Scenario 场景族: ${scenarioLabel(scenarioId)}`
    : stageName
      ? `Stage 阶段: ${stageName}`
      : 'All 全部';

  return (
    <Drawer
      open={open}
      onClose={onClose}
      width={640}
      title={
        <span>
          Drop Drilldown 丢弃原因钻取 — <Text type="secondary">{scopeLabel}</Text>
        </span>
      }
    >
      {/* Run summary banner 汇总横幅 (pipeline_run_report.json db_comparison) */}
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message={`This run 本次 run: generated 生成 ${fmt(db?.expected_import)} / dropped 丢弃 ${fmt(runData?.unique_dropped_count)} / DB imported DB 导入 ${fmt(db?.actual_import)}`}
        description={
          <span style={{ fontSize: 12 }}>
            expected_to_db 预期入库 {fmt(db?.expected_to_db)} → actual_to_db 实际入库 {fmt(db?.actual_to_db)} ·
            expected_import 期望导入 {fmt(db?.expected_import)} — db_comparison (pipeline_run_report.json)
          </span>
        }
      />

      {loading ? (
        <div style={{ textAlign: 'center', padding: 32 }}>
          <Spin />
        </div>
      ) : allUnavailable ? (
        <Alert
          type="warning"
          showIcon
          message="Drop-detail artifacts unavailable 丢弃明细工件不可用"
          description={
            <span style={{ fontSize: 12 }}>
              None of the drop-detail artifacts could be read — make sure the MCP server (port 8002) is running
              and the project has gone through the harness pipeline. stage_funnel / supervision_report /
              case_semantic_audit / rejected_cases 均未读到，请确认 MCP 服务（端口 8002）已启动且该项目已运行过
              harness pipeline。
            </span>
          }
        />
      ) : groups.length === 0 ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description="No dropped cases in this scope 该范围暂无丢弃记录"
        />
      ) : (
        <>
          <Collapse
            defaultActiveKey={groups.slice(0, 1).map((_, i) => String(i))}
            items={groups.map((g, i) => ({
              key: String(i),
              label: (
                <Space wrap size={6}>
                  {g.sources.map((s) => (
                    <Tag key={s} color="blue">
                      {DROP_SOURCE_LABEL[s]}
                    </Tag>
                  ))}
                  {g.severities.map((sev) => (
                    <Tag key={sev} color={sev === 'reject' ? 'red' : 'gold'}>
                      {sev}
                    </Tag>
                  ))}
                  <Text strong style={{ color: '#1f1f1f' }}>
                    {g.groupKey}
                  </Text>
                  <Text type="secondary">× {g.count}</Text>
                </Space>
              ),
              children: (
                <div>
                  {g.stages.length > 0 && (
                    <div style={{ marginBottom: 6 }}>
                      <Text type="secondary">Stages 阶段: </Text>
                      {g.stages.map((s) => (
                        <Tag key={s}>{s}</Tag>
                      ))}
                    </div>
                  )}
                  {g.caseIds.map((c) =>
                    onOpenCase && !isSyntheticDropId(c) ? (
                      <Button
                        key={c}
                        type="link"
                        size="small"
                        style={{ fontSize: 12, padding: 0, height: 'auto', display: 'block' }}
                        onClick={() => onOpenCase(c)}
                      >
                        {c}
                      </Button>
                    ) : (
                      <div key={c} style={{ fontSize: 12, padding: '1px 0', color: '#333' }}>
                        {c}
                      </div>
                    ),
                  )}
                </div>
              ),
            }))}
          />
          <Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 8 }}>
            The same case can be dropped at several stages; entries are merged by case_id + reason prefix.
            同名用例可能在多个阶段被丢弃；按 case_id + 原因前缀合并展示。
          </Text>
        </>
      )}
    </Drawer>
  );
};

export default DropDrilldownDrawer;
