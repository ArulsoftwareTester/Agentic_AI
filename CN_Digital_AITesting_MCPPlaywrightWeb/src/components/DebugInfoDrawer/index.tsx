import React, { useEffect, useMemo, useState } from 'react';
import { Drawer, Badge, Button, Tabs, Tag, Empty, Spin, Alert, Switch, Checkbox, Space, Tooltip, message, Table, Statistic, Row, Col } from 'antd';
import {
  BugOutlined,
  CheckCircleOutlined,
  DeleteOutlined,
  ExclamationCircleOutlined,
  InfoCircleOutlined,
  ClearOutlined,
  ThunderboltOutlined,
  DownOutlined,
  RightOutlined,
  BulbOutlined,
  CloseOutlined,
} from '@ant-design/icons';
import { clearRouteCache } from '@/api/debugInfo';
import { getCapabilityGapSummary, type CapabilityGapEntity } from '@/api/capabilityGap';
import type { GhostHint } from '@/api/projectApi';
import type { DebugInfoEntry } from '@/types/api';
import './index.less';

const CATEGORY_NUMERIC_MAP: Record<string, string> = {
  '1': 'Variable',
  '2': 'Dependency',
  '3': 'Execution',
  '4': 'Validation',
  '5': 'System',
  '6': 'Container',
  '7': 'HealSignal',
  '8': 'HealRouter',
  '9': 'EAD',
  '10': 'CapabilityGap',
  '11': 'StepSummary',
};

const SEVERITY_CONFIG: Record<number, { color: string; label: string }> = {
  0: { color: 'default', label: 'Info' },
  1: { color: 'warning', label: 'Warn' },
  2: { color: 'error', label: 'Error' },
};

const CATEGORY_CONFIG: Record<string, { color: string; label: string }> = {
  Variable: { color: 'purple', label: 'Variable' },
  Dependency: { color: 'cyan', label: 'Dependency' },
  Execution: { color: 'orange', label: 'Execution' },
  Validation: { color: 'blue', label: 'Validation' },
  System: { color: 'red', label: 'System' },
  Container: { color: 'geekblue', label: 'Container' },
  /* P3: 自愈三层架构 Category */
  HealSignal: { color: 'magenta', label: 'HealSignal' },
  HealRouter: { color: 'gold', label: 'HealRouter' },
  EAD: { color: 'lime', label: 'EAD' },
  CapabilityGap: { color: 'volcano', label: 'CapabilityGap' },
  StepSummary: { color: 'green', label: 'StepSummary' },
};

/* 自愈雷达相关 Category 集合（用于"自愈雷达"Tab 过滤） */
const HEAL_RADAR_CATEGORIES = ['HealSignal', 'HealRouter', 'EAD', 'CapabilityGap', 'StepSummary'];

function normalizeCategory(category: string): string {
  return CATEGORY_NUMERIC_MAP[String(category)] || String(category);
}

/** 判断是否为基础设施崩溃事件（置顶显示） */
function isCrashEntry(entry: DebugInfoEntry): boolean {
  const msg = entry.Message || '';
  return msg.startsWith('[INFRASTRUCTURE_CRASH]') ||
         msg.startsWith('[MCP_SERVER_UNREACHABLE]') ||
         msg.startsWith('[BACKEND_CRASH]') ||
         msg.startsWith('[BROWSER_CRASH]');
}

interface DebugInfoDrawerProps {
  open: boolean;
  onClose: () => void;
  entries: DebugInfoEntry[];
  totalCount?: number;
  unreadCount: number;
  isLoading?: boolean;
  debugInfoLevel?: number;
  minSeverity?: number;
  onSeverityChange?: (level: number) => void;
  debugInfoError?: string | null;
  onClearError?: () => void;
  onMarkAsRead?: () => void;
  onClearAll?: () => void;
  isFilteredByTestCase?: boolean;
  onToggleTestCaseFilter?: () => void;
  hasTestCaseId?: boolean;
  ghostHint?: GhostHint | null;
  onDismissGhost?: () => void;
}

const DebugInfoDrawer: React.FC<DebugInfoDrawerProps> = ({
  open,
  onClose,
  entries,
  totalCount,
  unreadCount,
  isLoading,
  debugInfoLevel,
  minSeverity = 2,
  onSeverityChange,
  debugInfoError,
  onClearError,
  onMarkAsRead,
  onClearAll,
  isFilteredByTestCase,
  onToggleTestCaseFilter,
  hasTestCaseId,
  ghostHint,
  onDismissGhost,
}) => {
  /* 顶层分组：'diagnostic'(L1执行诊断) | 'healRadar'(L2自愈雷达) | 'evolve'(L3进化层) | 'smart'(L4智能提示)
   * L4 Smart Hint: Ghost Hint (上下文触发的失败累积洞察) + Smart Tips (静态轮播建议)。
   * 用户反馈：ghost card 放在 case 步骤下方会打乱 run result 显示，移到独立 tab。 */
  const [activeGroup, setActiveGroup] = useState<'diagnostic' | 'healRadar' | 'evolve' | 'smart'>('diagnostic');
  const [activeCategory, setActiveCategory] = useState<string>('All');
  const [showInfo, setShowInfo] = useState<boolean>(false);

  /* L3 进化层：CapabilityGap 聚合数据 */
  const [evolveData, setEvolveData] = useState<CapabilityGapEntity[]>([]);
  const [evolveLoading, setEvolveLoading] = useState<boolean>(false);

  /* L3 数据加载：切换到 evolve group 时拉取 CapabilityGap summary */
  useEffect(() => {
    if (activeGroup !== 'evolve' || evolveData.length > 0) return;
    setEvolveLoading(true);
    getCapabilityGapSummary()
      .then((data: any) => {
        const rows = Array.isArray(data?.Data) ? data.Data : (Array.isArray(data) ? data : []);
        setEvolveData(rows);
      })
      .catch(() => message.warning('L3 进化层数据加载失败'))
      .finally(() => setEvolveLoading(false));
  }, [activeGroup]);

  /* 过滤 + 排序：崩溃事件置顶，其次按时间倒序 */
  const processedEntries = useMemo(() => {
    let result = entries;

    // 先按顶层 group 限定 category 范围
    if (activeGroup === 'healRadar') {
      result = result.filter(e => HEAL_RADAR_CATEGORIES.includes(normalizeCategory(e.Category)));
    } else {
      // diagnostic group 只包含原 6 类诊断信息
      result = result.filter(e => {
        const cat = normalizeCategory(e.Category);
        return !HEAL_RADAR_CATEGORIES.includes(cat);
      });
    }

    // 再按子 category 过滤
    if (activeCategory !== 'All') {
      result = result.filter(e => normalizeCategory(e.Category) === activeCategory);
    }

    // Info 默认隐藏，勾选后才显示
    // P-Fix: L2 Self-Heal Radar 的 5 类 Category（HealSignal/HealRouter/EAD/CapabilityGap/StepSummary）
    //   后端默认 Severity=Info(0)，若按 showInfo 过滤会导致 Tab 显示 9 条但展示区空白。
    //   自愈雷达的 Info 级记录是用户关心的核心决策信息（非噪音），在 healRadar group 下不做 showInfo 过滤。
    if (!showInfo && activeGroup !== 'healRadar') {
      result = result.filter(e => e.Severity !== 0);
    }

    // 排序：崩溃事件置顶，其余按时间倒序
    return [...result].sort((a, b) => {
      const aCrash = isCrashEntry(a) ? 0 : 1;
      const bCrash = isCrashEntry(b) ? 0 : 1;
      if (aCrash !== bCrash) return aCrash - bCrash;

      const aTime = a.Timestamp ? new Date(a.Timestamp).getTime() : 0;
      const bTime = b.Timestamp ? new Date(b.Timestamp).getTime() : 0;
      return bTime - aTime;
    });
  }, [entries, activeCategory, showInfo, activeGroup]);

  /* 按 RunGuid 分组用于 drill-down */
  const groupedByRunGuid = useMemo(() => {
    const groups: Record<string, DebugInfoEntry[]> = {};
    for (const e of processedEntries) {
      const key = e.RunGuid || '_no_run_guid_';
      if (!groups[key]) groups[key] = [];
      groups[key].push(e);
    }
    return groups;
  }, [processedEntries]);

  const crashCount = useMemo(() => entries.filter(isCrashEntry).length, [entries]);

  const categoryCounts = useMemo(() => {
    const counts: Record<string, number> = { All: entries.length };
    for (const e of entries) {
      const cat = normalizeCategory(e.Category);
      counts[cat] = (counts[cat] || 0) + 1;
    }
    return counts;
  }, [entries]);

  /* 自愈雷达内部计数（5 类自愈 Category 总和） */
  const healRadarTotal = HEAL_RADAR_CATEGORIES.reduce((sum, cat) => sum + (categoryCounts[cat] || 0), 0);
  const diagnosticTotal = (categoryCounts.All || 0) - healRadarTotal;

  /* 子 Tab 按 group 动态生成 */
  const tabItems = activeGroup === 'healRadar'
    ? [
        { key: 'All', label: `All (${healRadarTotal})` },
        ...HEAL_RADAR_CATEGORIES.map(cat => ({
          key: cat,
          label: `${CATEGORY_CONFIG[cat]?.label || cat} (${categoryCounts[cat] || 0})`,
        })),
      ]
    : [
        { key: 'All', label: `All (${diagnosticTotal})` },
        ...Object.entries(CATEGORY_CONFIG)
          .filter(([key]) => !HEAL_RADAR_CATEGORIES.includes(key))
          .map(([key, cfg]) => ({
            key,
            label: `${cfg.label} (${categoryCounts[key] || 0})`,
          })),
      ];

  /* 顶层 group Tab */
  const groupTabItems = [
    {
      key: 'diagnostic',
      label: `🔧 L1 Execution Diagnostics (${diagnosticTotal})`,
    },
    {
      key: 'healRadar',
      label: `🛡️ L2 Self-Heal Radar (${healRadarTotal})`,
    },
    {
      key: 'evolve',
      label: `🧬 L3 Evolution (${evolveData.length})`,
    },
    {
      key: 'smart',
      label: `💡 L4 Smart Hint`,
    },
  ];

  /* 切换 group 时重置子 category 为 All */
  const handleGroupChange = (key: string) => {
    setActiveGroup(key as 'diagnostic' | 'healRadar' | 'evolve' | 'smart');
    setActiveCategory('All');
  };

  const isFiltered = isFilteredByTestCase && hasTestCaseId;
  const displayTotal = totalCount ?? entries.length;

  return (
    <Drawer
      title={
        <div className="debug-info-drawer-title">
          <span className="debug-info-title-main">
            <BugOutlined /> Debug Info
          </span>
          {debugInfoLevel !== undefined && (
            <Tag color="default" className="debug-info-level-tag">
              L{debugInfoLevel}
            </Tag>
          )}
          {crashCount > 0 && (
            <Tag color="red" className="debug-info-crash-tag" icon={<ThunderboltOutlined />}>
              {crashCount} Crash{crashCount > 1 ? 'es' : ''}
            </Tag>
          )}
          {isFiltered && (
            <Tag color="blue" className="debug-info-filter-tag">
              Case {entries.length}/{displayTotal}
            </Tag>
          )}
          {unreadCount > 0 && (
            <Badge count={unreadCount} className="debug-info-badge" />
          )}
        </div>
      }
      placement="right"
      width={1020}
      open={open}
      onClose={onClose}
      zIndex={2000}
      extra={
        <Space size={4} wrap className="debug-info-drawer-actions">
          <Checkbox
            checked={showInfo}
            onChange={(e) => setShowInfo(e.target.checked)}
            className="debug-info-action-checkbox"
          >
            Info
          </Checkbox>
          {hasTestCaseId && onToggleTestCaseFilter && (
            <span className="debug-info-case-filter">
              <Switch
                size="small"
                checked={isFilteredByTestCase}
                onChange={onToggleTestCaseFilter}
              />
              <span className="debug-info-case-filter-label">Case</span>
            </span>
          )}
          <Tooltip title="Clear route cache">
            <Button
              size="small"
              icon={<ClearOutlined />}
              onClick={async () => {
                try {
                  const res = await clearRouteCache();
                  if (res?.Tag === 1) {
                    message.success('Route cache cleared');
                  } else {
                    message.error(res?.Message || 'Failed to clear cache');
                  }
                } catch {
                  message.error('Failed to clear cache');
                }
              }}
            />
          </Tooltip>
          {onMarkAsRead && (
            <Tooltip title="Mark all as read">
              <Button size="small" icon={<CheckCircleOutlined />} onClick={onMarkAsRead} />
            </Tooltip>
          )}
          {onClearAll && (
            <Tooltip title="Clear all">
              <Button size="small" danger icon={<DeleteOutlined />} onClick={onClearAll} />
            </Tooltip>
          )}
        </Space>
      }
    >
      {debugInfoError && (
        <Alert
          message="Error loading debug info"
          description={debugInfoError}
          type="error"
          closable
          onClose={onClearError}
          style={{ marginBottom: '12px' }}
        />
      )}
      {isLoading ? (
        <div className="debug-info-loading">
          <Spin />
        </div>
      ) : entries.length === 0 ? (
        <Empty description="No debug info available" />
      ) : (
        <>
          {onSeverityChange && (
            <div className="debug-info-severity-bar">
              <span className="debug-info-severity-label">Severity:</span>
              <Space size={4}>
                {Object.entries(SEVERITY_CONFIG).map(([key, cfg]) => {
                  const level = Number(key);
                  const isActive = minSeverity <= level;
                  return (
                    <Tag
                      key={key}
                      color={isActive ? cfg.color : 'default'}
                      className="debug-info-severity-tag"
                      onClick={() => onSeverityChange(level)}
                    >
                      {cfg.label}
                    </Tag>
                  );
                })}
              </Space>
            </div>
          )}
          {/* 顶层 group Tab — L1执行诊断 / L2自愈雷达 / L3进化层 */}
          <Tabs
            activeKey={activeGroup}
            onChange={handleGroupChange}
            items={groupTabItems}
            size="small"
            className="debug-info-group-tabs"
            type="card"
          />
          {activeGroup === 'evolve' ? (
            /* L3 进化层：CapabilityGap 聚合视图
             * 展示平台长期进化趋势：高频缺口（GapType=0 AutoHealPattern）、
             * Builder 失败（GapType=2）、无 Builder（GapType=1）。
             * 帮助用户识别"哪些模式最需要 builder 模板修正"。 */
            <EvolveLayerView data={evolveData} loading={evolveLoading} />
          ) : activeGroup === 'smart' ? (
            /* L4 智能提示：Ghost Hint (上下文触发的失败累积洞察)
             * 当某 step 在历史 run 中反复失败 (≥3 次) 时，展示该 step 的 IntentHint
             * 和累积失败次数，帮助用户理解"为什么这步老是失败"。
             * Smart Tips (静态轮播建议) 在 RunMonitor 媒体区展示，这里只放 Ghost Hint。 */
            <SmartHintView ghostHint={ghostHint} onDismissGhost={onDismissGhost} />
          ) : (
            <>
              {/* 子 Tab — 当前 group 内的 Category 分类 */}
              <Tabs
                activeKey={activeCategory}
                onChange={setActiveCategory}
                items={tabItems}
                size="small"
                className="debug-info-tabs"
              />
              <div className="debug-info-entries">
                {Object.entries(groupedByRunGuid).map(([runGuid, groupEntries]) => (
                  <RunGuidGroup key={runGuid} runGuid={runGuid} entries={groupEntries} />
                ))}
              </div>
            </>
          )}
        </>
      )}
    </Drawer>
  );
};

/* ═══════════════════════════════════════════════════════════════════════════
 * EvolveLayerView — L3 进化层视图
 *
 * 展示 CapabilityGap 聚合数据，帮助用户识别：
 *   1. 哪些 (project, context, action, error_pattern) 模式最频繁
 *   2. GapType 分布：AutoHealPattern(0) / NoBuilder(1) / BuilderFailure(2)
 *   3. 进化效果：高频缺口 → builder 修正 → 缺口数量递减
 *
 * 数据来源：getCapabilityGapSummary() → 按 OccurrenceCount 倒序的 open 缺口
 * ═══════════════════════════════════════════════════════════════════════════ */
const GAP_TYPE_LABEL: Record<number, { label: string; color: string }> = {
  0: { label: 'AutoHealPattern', color: 'magenta' },
  1: { label: 'NoBuilder', color: 'orange' },
  2: { label: 'BuilderFailure', color: 'red' },
};

const EvolveLayerView: React.FC<{ data: CapabilityGapEntity[]; loading: boolean }> = ({ data, loading }) => {
  if (loading) {
    return <div style={{ padding: 24, textAlign: 'center' }}><Spin tip="加载进化层数据..." /></div>;
  }
  if (!data || data.length === 0) {
    return (
      <div style={{ padding: 24 }}>
        <Alert
          type="success"
          showIcon
          message="平台进化良好"
          description="当前无 open 状态的能力缺口。所有 AutoHeal 模式均已转化为 builder 模板修正。"
        />
      </div>
    );
  }

  /* 统计指标 */
  const totalGaps = data.length;
  const totalOccurrence = data.reduce((s, g) => s + (g.OccurrenceCount || 0), 0);
  const byGapType: Record<number, number> = {};
  for (const g of data) {
    const t = g.GapType ?? 0;
    byGapType[t] = (byGapType[t] || 0) + 1;
  }
  const autoHealPatterns = byGapType[0] || 0;
  const builderFailures = byGapType[2] || 0;

  /* 表格列 */
  const columns = [
    {
      title: 'Project',
      dataIndex: 'Project',
      key: 'Project',
      width: 120,
      render: (v: string) => v ? <Tag color="blue">{v}</Tag> : <Tag>-</Tag>,
    },
    {
      title: 'GapType',
      dataIndex: 'GapType',
      key: 'GapType',
      width: 140,
      render: (v?: number) => {
        const cfg = GAP_TYPE_LABEL[v ?? 0] || { label: String(v), color: 'default' };
        return <Tag color={cfg.color}>{cfg.label}</Tag>;
      },
    },
    {
      title: 'Context / Action',
      key: 'ContextAction',
      render: (_: any, r: CapabilityGapEntity) => (
        <Space direction="vertical" size={0}>
          <span><strong>Ctx:</strong> {r.Context || '-'}</span>
          <span><strong>Act:</strong> {r.Action || '-'}</span>
        </Space>
      ),
    },
    {
      title: 'ErrorPattern',
      dataIndex: 'ErrorPattern',
      key: 'ErrorPattern',
      ellipsis: true,
      render: (v?: string) => v ? <Tooltip title={v}><span>{v}</span></Tooltip> : <Tag>-</Tag>,
    },
    {
      title: 'Occurrences',
      dataIndex: 'OccurrenceCount',
      key: 'OccurrenceCount',
      width: 110,
      sorter: (a: CapabilityGapEntity, b: CapabilityGapEntity) => (a.OccurrenceCount || 0) - (b.OccurrenceCount || 0),
      defaultSortOrder: 'descend' as const,
      render: (v?: number) => <Badge count={v || 0} style={{ backgroundColor: v && v > 5 ? '#f5222d' : '#fa8c16' }} />,
    },
    {
      title: 'LastSeen',
      dataIndex: 'LastSeen',
      key: 'LastSeen',
      width: 160,
      render: (v?: string) => v ? new Date(v).toLocaleString() : '-',
    },
  ];

  return (
    <div style={{ padding: '12px 8px' }}>
      {/* 顶部统计指标 */}
      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}>
          <Statistic title="Open Gaps" value={totalGaps} prefix={<ExclamationCircleOutlined />} />
        </Col>
        <Col span={6}>
          <Statistic title="Total Occurrences" value={totalOccurrence} prefix={<ThunderboltOutlined />} />
        </Col>
        <Col span={6}>
          <Statistic title="AutoHeal Patterns" value={autoHealPatterns} valueStyle={{ color: '#cf1322' }} />
        </Col>
        <Col span={6}>
          <Statistic title="Builder Failures" value={builderFailures} valueStyle={{ color: '#fa541c' }} />
        </Col>
      </Row>

      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message="进化层说明"
        description="高频出现的 (Context, Action, ErrorPattern) 模式表示该场景需要 builder 模板修正。Occurrence > 5 的记录建议优先处理。"
      />

      <Table
        dataSource={data}
        columns={columns}
        rowKey={(r: CapabilityGapEntity) => `${r.Project}-${r.Context}-${r.Action}-${r.ErrorPattern}-${r.Id}`}
        size="small"
        pagination={{ pageSize: 10, showSizeChanger: false }}
        scroll={{ x: 800 }}
      />
    </div>
  );
};

/** 按 RunGuid 分组的可折叠条目组 */
const RunGuidGroup: React.FC<{ runGuid: string; entries: DebugInfoEntry[] }> = ({ runGuid, entries }) => {
  const [expanded, setExpanded] = useState<boolean>(true);
  const hasCrash = entries.some(isCrashEntry);
  const errorCount = entries.filter(e => e.Severity === 2).length;
  const warnCount = entries.filter(e => e.Severity === 1).length;
  const caseName = entries.find(e => e.TestCaseName)?.TestCaseName || '(unknown case)';
  const firstTime = entries[0]?.Timestamp ? new Date(entries[0].Timestamp).toLocaleString() : '';

  // 单条记录直接展示，不折叠
  if (entries.length === 1) {
    return <DebugInfoCard entry={entries[0]} />;
  }

  return (
    <div className={hasCrash ? 'debug-info-group-crash' : 'debug-info-group'}>
      <div
        className="debug-info-group-header"
        onClick={() => setExpanded(!expanded)}
      >
        {expanded ? <DownOutlined /> : <RightOutlined />}
        <span className="debug-info-group-label">
          {hasCrash && <ThunderboltOutlined style={{ color: '#ff4d4f' }} />}
          {caseName}
        </span>
        <span className="debug-info-group-meta">
          {entries.length} entries
          {errorCount > 0 && <Tag color="error" style={{ marginLeft: 4 }}>{errorCount} Error</Tag>}
          {warnCount > 0 && <Tag color="warning" style={{ marginLeft: 4 }}>{warnCount} Warn</Tag>}
        </span>
        <span className="debug-info-group-time">{firstTime}</span>
        {runGuid !== '_no_run_guid_' && (
          <span className="debug-info-group-runguid" title={runGuid}>
            {runGuid.substring(0, 8)}...
          </span>
        )}
      </div>
      {expanded && (
        <div className="debug-info-group-body">
          {entries.map((entry, idx) => (
            <DebugInfoCard key={`${entry.Timestamp}-${idx}`} entry={entry} />
          ))}
        </div>
      )}
    </div>
  );
};

const DebugInfoCard: React.FC<{ entry: DebugInfoEntry }> = ({ entry }) => {
  const normalizedCategory = normalizeCategory(entry.Category);
  const cfg = CATEGORY_CONFIG[normalizedCategory] || CATEGORY_CONFIG.System;
  const sevCfg = SEVERITY_CONFIG[entry.Severity] ?? SEVERITY_CONFIG[2];
  const [showStackTrace, setShowStackTrace] = useState(false);
  const isExecution = normalizedCategory === 'Execution';
  const isCrash = isCrashEntry(entry);

  return (
    <div className={
      isCrash ? 'debug-info-card-crash' :
      isExecution ? 'debug-info-card-execution' :
      'debug-info-card'
    }>
      <div className="debug-info-card-header">
        {isCrash && <ThunderboltOutlined style={{ color: '#ff4d4f' }} />}
        <Tag color={cfg.color}>{cfg.label}</Tag>
        <Tag color={sevCfg.color}>{sevCfg.label}</Tag>
        {entry.TestCaseName && (
          <span className="debug-info-case-name">
            {entry.TestCaseName}
            {entry.StepNo != null && ` - Step ${entry.StepNo}`}
          </span>
        )}
        <span className="debug-info-timestamp">
          {entry.Timestamp ? new Date(entry.Timestamp).toLocaleString() : ''}
        </span>
      </div>

      <div className="debug-info-card-body">
        <div className="debug-info-message">
          {isCrash ? <ThunderboltOutlined /> : <ExclamationCircleOutlined />} {entry.Message}
        </div>

        {entry.Detail && (
          <div className="debug-info-detail">{entry.Detail}</div>
        )}

        {entry.ExpectedValue && (
          <div className="debug-info-comparison">
            <span className="debug-info-expected">
              Expected: {entry.ExpectedValue}
            </span>
            <span className="debug-info-actual">
              Actual: {entry.ActualValue || '(empty)'}
            </span>
          </div>
        )}

        {entry.ProviderTestCaseName && (
          <div className="debug-info-provider">
            <InfoCircleOutlined /> Provider: {entry.ProviderTestCaseName}
            {entry.ProviderStepNo != null && `, Step ${entry.ProviderStepNo}`}
          </div>
        )}

        {entry.Suggestion && (
          <div className="debug-info-suggestion">
            <span className="debug-info-suggestion-icon">💡</span>
            {entry.Suggestion}
          </div>
        )}

        {entry.StackTrace && (
          <div className="debug-info-stacktrace-toggle">
            <Button
              type="link"
              size="small"
              onClick={() => setShowStackTrace(!showStackTrace)}
            >
              {showStackTrace ? 'Hide' : 'Show'} Stack Trace
            </Button>
            {showStackTrace && (
              <pre className="debug-info-stacktrace">{entry.StackTrace}</pre>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

export default DebugInfoDrawer;

/* ═══════════════════════════════════════════════════════════════════════════
 * SmartHintView — L4 智能提示视图
 *
 * Ghost Hint: 当某 step 在历史 run 中反复失败 (≥3 次) 时，系统从 DebugInfo 表
 * 聚合历史失败 runGuid，结合最新 run 的 IntentHint，生成上下文洞察卡片。
 * 帮助用户理解"为什么这步老是失败"和"系统当前认为这步在做什么"。
 * ═══════════════════════════════════════════════════════════════════════════ */
function prettyPrintIntentHint(raw: string | undefined | null): string {
  if (!raw) return '';
  try {
    const parsed = JSON.parse(raw);
    return JSON.stringify(parsed, null, 2);
  } catch {
    return raw;
  }
}

const SmartHintView: React.FC<{
  ghostHint?: GhostHint | null;
  onDismissGhost?: () => void;
}> = ({ ghostHint, onDismissGhost }) => {
  if (!ghostHint || !ghostHint.ShowGhost) {
    return (
      <div style={{ padding: 24, textAlign: 'center', color: '#999' }}>
        <BulbOutlined style={{ fontSize: 32, marginBottom: 8, color: '#d9d9d9' }} />
        <div style={{ fontSize: 14 }}>No ghost hint for this case yet.</div>
        <div style={{ fontSize: 12, marginTop: 4, color: '#bbb' }}>
          A ghost hint appears when a step has failed 3+ times across runs.
        </div>
      </div>
    );
  }

  return (
    <div style={{ padding: 12 }}>
      <div
        style={{
          background: '#fffbe6',
          border: '1px solid #ffe58f',
          borderRadius: 8,
          padding: 16,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
          <BulbOutlined style={{ color: '#faad14', fontSize: 18, flexShrink: 0 }} />
          <span style={{ fontSize: 14, color: '#333', fontWeight: 600, flex: 1 }}>
            Step {ghostHint.FailedStepNo} — Recurring Failure Detected
          </span>
          {ghostHint.ConsecutiveStepFailures > 0 && (
            <Tag color="#f5222d" style={{ margin: 0 }}>
              Failed {ghostHint.ConsecutiveStepFailures}{' '}
              {ghostHint.ConsecutiveStepFailures === 1 ? 'time' : 'times'}
            </Tag>
          )}
          {onDismissGhost && (
            <CloseOutlined
              style={{ fontSize: 12, color: '#999', cursor: 'pointer' }}
              onClick={onDismissGhost}
            />
          )}
        </div>

        <div style={{ fontSize: 13, color: '#555', marginBottom: 8 }}>
          {ghostHint.HumanMessage}
        </div>

        {ghostHint.ActionSummary && (
          <div style={{ marginBottom: 8 }}>
            <div style={{ fontSize: 12, color: '#999', marginBottom: 2 }}>Action Summary</div>
            <div style={{ fontSize: 13, color: '#333' }}>{ghostHint.ActionSummary}</div>
          </div>
        )}

        {ghostHint.IntentHint && (
          <div>
            <div style={{ fontSize: 12, color: '#999', marginBottom: 2 }}>Intent Hint</div>
            <pre
              style={{
                margin: 0,
                padding: 8,
                background: '#f5f5f5',
                borderRadius: 4,
                overflowX: 'auto',
                fontFamily: 'monospace',
                fontSize: 12,
                color: '#333',
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-all',
              }}
            >
              {prettyPrintIntentHint(ghostHint.IntentHint)}
            </pre>
          </div>
        )}
      </div>
    </div>
  );
};
