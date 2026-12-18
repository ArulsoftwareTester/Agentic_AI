import React, { useState, useEffect, useCallback } from 'react';
import { Drawer, Tabs, Typography, Tag, Spin, Alert, Button, Tooltip, Empty, Space, Badge, Input } from 'antd';
import { ReloadOutlined, SearchOutlined, BugOutlined, ApartmentOutlined, CheckCircleOutlined, ExclamationCircleOutlined, WarningOutlined } from '@ant-design/icons';
import { getExecutionPlan } from '../../../api/suiteExecution';
import type { ExecutionPlan, ExecutionPlanVariableInfo, ExecutionPlanDependencyItem } from '../../../types/suite';
import VariableTracePanel from './VariableTracePanel';
import styles from './DynamicExecutionPlanDrawer.module.less';

const { Text } = Typography;

const getVariableStateTag = (state: string | undefined) => {
  if (!state || state === '0') return <Tag color="default">Not Run</Tag>;
  const stateLower = state.toLowerCase();
  if (stateLower === 'waitingforinput' || state === '1') return <Tag color="orange">Waiting for Input</Tag>;
  if (stateLower === 'autoassigned' || state === '2') return <Tag color="green">Auto-assigned</Tag>;
  if (stateLower === 'useroverridden' || state === '3') return <Tag color="blue">User Override</Tag>;
  return <Tag color="default">{state}</Tag>;
};

const getSourceTag = (source: number | undefined, isOut: boolean, variableState?: string) => {
  if (source === 1) return <Tag color="blue">From Case</Tag>;
  if (source === 2) return <Tag color="purple">User Input</Tag>;
  if (source === 0 || source === undefined) {
    if (isOut) return <Tag color="blue">From Case</Tag>;
    const state = variableState?.toString();
    if (state === '3' || state?.toLowerCase() === 'useroverridden') {
      return <Tag color="purple">User Input</Tag>;
    }
    return <Tag color="blue">From Case</Tag>;
  }
  return <Tag color="default">Unknown</Tag>;
};

interface DynamicExecutionPlanDrawerProps {
  open: boolean;
  onClose: () => void;
  suiteId: string;
  batchRunId?: string;
  onViewTrace?: (testCaseId: string, testCaseName: string) => void;
  onNavigateToCase?: (testCaseId: string) => void;
  onExpandedCasesChange?: (caseIds: string[]) => void;
}

const DynamicExecutionPlanDrawer: React.FC<DynamicExecutionPlanDrawerProps> = ({
  open,
  onClose,
  suiteId,
  batchRunId,
  onViewTrace,
  onNavigateToCase,
  onExpandedCasesChange,
}) => {
  const [executionPlan, setExecutionPlan] = useState<ExecutionPlan | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searchText, setSearchText] = useState('');
  const [activeTab, setActiveTab] = useState('executionOrder');
  const [traceVariable, setTraceVariable] = useState<string | null>(null);

  const fetchExecutionPlan = useCallback(async () => {
    if (!suiteId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await getExecutionPlan(suiteId, batchRunId);
      const planData = !data?.ExecutionOrder?.length && batchRunId
        ? await getExecutionPlan(suiteId, undefined)
        : data;
      setExecutionPlan(planData);
      if (onExpandedCasesChange) {
        onExpandedCasesChange(planData?.ExpandedCaseIds || []);
      }
    } catch (err) {
      setError('Failed to fetch execution plan');
      console.error('Error fetching execution plan:', err);
    } finally {
      setLoading(false);
    }
  }, [suiteId, batchRunId]);

  useEffect(() => {
    if (open && suiteId) {
      fetchExecutionPlan();
    }
  }, [open, suiteId, batchRunId, fetchExecutionPlan]);

  const buildAdjacencyLists = (plan: ExecutionPlan) => {
    const upstream: Record<string, Set<string>> = {};
    const downstream: Record<string, Set<string>> = {};
    plan.ExecutionOrder.forEach((item) => {
      if (!upstream[item.TestId]) upstream[item.TestId] = new Set();
      if (!downstream[item.TestId]) downstream[item.TestId] = new Set();
      item.Dependencies.forEach((dep) => {
        if (!upstream[item.TestId]) upstream[item.TestId] = new Set();
        upstream[item.TestId].add(dep.TestCaseId);
        if (!downstream[dep.TestCaseId]) downstream[dep.TestCaseId] = new Set();
        downstream[dep.TestCaseId].add(item.TestId);
      });
    });
    return { upstream, downstream };
  };

  const filteredExecutionOrder = executionPlan?.ExecutionOrder?.filter((item) => {
    if (!searchText) return true;
    const lower = searchText.toLowerCase();
    const nameMatch = item.TestCaseName?.toLowerCase().includes(lower);
    const depMatch = item.Dependencies?.some(
      (dep) =>
        dep.TestCaseName?.toLowerCase().includes(lower) ||
        dep.VariableName?.toLowerCase().includes(lower),
    );
    return nameMatch || depMatch;
  }) ?? [];

  const renderExecutionOrderTab = () => {
    if (!executionPlan) return <Empty description="No execution plan available" className={styles.emptyState} />;

    const downstreamMap: Record<string, ExecutionPlanDependencyItem[]> = {};
    if (executionPlan) {
      const { downstream } = buildAdjacencyLists(executionPlan);
      executionPlan.ExecutionOrder.forEach((item) => {
        const dsItems = downstream[item.TestId];
        if (dsItems && dsItems.size > 0) {
          downstreamMap[item.TestId] = [];
          dsItems.forEach((dsId) => {
            const dsCase = executionPlan.ExecutionOrder.find((eo) => eo.TestId === dsId);
            if (dsCase) {
              const dep = dsCase.Dependencies.find((d) => d.TestCaseId === item.TestId);
              downstreamMap[item.TestId].push({
                TestCaseId: dsCase.TestId,
                TestCaseName: dsCase.TestCaseName,
                VariableName: dep?.VariableName,
              });
            }
          });
        }
      });
    }

    return (
      <>
        <Input
          prefix={<SearchOutlined />}
          placeholder="Search test cases..."
          value={searchText}
          onChange={(e) => setSearchText(e.target.value)}
          allowClear
          className={styles.searchBar}
        />
        {executionPlan.HasDependencyErrors && (
          <Alert
            type="error"
            message="Dependency Errors"
            description={executionPlan.DependencyErrorMessages?.join('; ')}
            className={styles.dependencyAlert}
            showIcon
          />
        )}
        <div className={styles.executionList}>
          {filteredExecutionOrder.length > 0 ? (
            filteredExecutionOrder.map((item, index) => {
              const hasDeps = item.Dependencies && item.Dependencies.length > 0;
              const hasDepError =
                executionPlan.HasDependencyErrors &&
                item.Dependencies.some(
                  (dep) => !executionPlan.ExecutionOrder.some((eo) => eo.TestId === dep.TestCaseId),
                );
              const badgeClass = hasDepError
                ? styles.stepBadgeRed
                : hasDeps
                  ? styles.stepBadgeBlue
                  : styles.stepBadgeGray;
              const itemClass = hasDepError
                ? `${styles.executionItem} ${styles.executionItemError}`
                : styles.executionItem;

              return (
                <div key={item.TestId} className={itemClass}>
                  <div style={{ display: 'flex', alignItems: 'center', minWidth: 0 }}>
                    <span className={styles.execOrderNum}>{index + 1}</span>
                    <span
                      className={`${styles.stepBadge} ${badgeClass}`}
                      style={onNavigateToCase ? { cursor: 'pointer' } : undefined}
                      onClick={onNavigateToCase ? (e) => { e.stopPropagation(); onNavigateToCase(item.TestCaseId); } : undefined}
                    >
                      #{item.TestId || (index + 1)}
                    </span>
                    <Tooltip title={item.TestCaseName}>
                      <span className={styles.caseName}>{item.TestCaseName || item.TestId}</span>
                    </Tooltip>
                  </div>
                  <div className={styles.itemActions}>
                    <div className={styles.depSection}>
                      {hasDeps && (
                        <div className={styles.depRow}>
                          <span className={styles.depPrefixUpstream}>← depends on:</span>
                          {item.Dependencies.map((dep, depIdx) => (
                            <Tag key={`up-${dep.TestCaseId}-${depIdx}`} color="blue">
                              #{executionPlan.ExecutionOrder.find(eo => eo.TestCaseId === dep.TestCaseId)?.TestId || dep.TestCaseId} {dep.TestCaseName} {dep.VariableName ? `(${dep.VariableName})` : ''}
                            </Tag>
                          ))}
                        </div>
                      )}
                      {downstreamMap[item.TestId] && downstreamMap[item.TestId].length > 0 && (
                        <div className={styles.depRow}>
                          <span className={styles.depPrefixDownstream}>→ feeds into:</span>
                          {downstreamMap[item.TestId].map((dep, depIdx) => (
                            <Tag key={`down-${dep.TestCaseId}-${depIdx}`} color="green">
                              #{executionPlan.ExecutionOrder.find(eo => eo.TestCaseId === dep.TestCaseId)?.TestId || dep.TestCaseId} {dep.TestCaseName} {dep.VariableName ? `(${dep.VariableName})` : ''}
                            </Tag>
                          ))}
                        </div>
                      )}
                    </div>
                    {onViewTrace && (
                      <Button
                        type="text"
                        size="small"
                        icon={<BugOutlined />}
                        onClick={() => onViewTrace(item.TestCaseId, item.TestCaseName)}
                      >
                        Trace
                      </Button>
                    )}
                  </div>
                </div>
              );
            })
          ) : (
            <Empty description="No execution plan available" className={styles.emptyState} />
          )}
        </div>
      </>
    );
  };

  const hasTemplatePattern = (value: string): boolean => {
    return /\$\{[^}]+\}|\{[^}]+\}/.test(value);
  };

  const renderTemplateValue = (value: string) => {
    const parts: React.ReactNode[] = []
    const regex = /(\$\{[^}]+\}|\{[^}]+\})/g
    let lastIndex = 0
    let match: RegExpExecArray | null
    let key = 0

    while ((match = regex.exec(value)) !== null) {
      if (match.index > lastIndex) {
        parts.push(value.slice(lastIndex, match.index))
      }
      parts.push(<span key={key++} className={styles.variableTemplatePart}>{match[0]}</span>)
      lastIndex = regex.lastIndex
    }

    if (lastIndex < value.length) {
      parts.push(value.slice(lastIndex))
    }

    return parts.length > 0 ? <>{parts}</> : value
  }

  const renderVariableCard = (varInfo: ExecutionPlanVariableInfo, isOut: boolean) => {
    const isUnresolved = !isOut && !varInfo.ResolvedValue;
    const cardClass = isOut ? styles.variableCardOut : styles.variableCardIn;
    const showResolved = varInfo.ResolvedValue && varInfo.ResolvedValue !== varInfo.Value;
    const outHasTemplate = isOut && !!varInfo.Value && hasTemplatePattern(varInfo.Value);

    return (
      <div key={varInfo.VariableName} className={`${styles.variableCard} ${cardClass}${isUnresolved ? ` ${styles.variableCardUnresolved}` : ''}`}>
        <div className={styles.variableName}>
          {isUnresolved && <WarningOutlined style={{ color: '#fa8c16', marginRight: 4 }} />}
          {varInfo.VariableName}
          {outHasTemplate && <Tag color="purple" className={styles.variableTemplateTag}>template</Tag>}
          <Button
            type="link"
            size="small"
            icon={<ApartmentOutlined />}
            onClick={() => setTraceVariable(varInfo.VariableName)}
            style={{ padding: 0, marginLeft: 4, fontSize: 12 }}
          >
            Trace
          </Button>
        </div>
        <div className={styles.variableValue}>
          Value: {isOut && varInfo.Value ? renderTemplateValue(varInfo.Value) : (varInfo.Value || 'N/A')}
        </div>
        {showResolved && (
          <div className={styles.variableResolved}>Resolved: {varInfo.ResolvedValue}</div>
        )}
        <div className={styles.variableMetaRow}>
          <span className={styles.variableMetaLabel}>Source</span>
          {getSourceTag(varInfo.Source, isOut, varInfo.VariableState)}
          {varInfo.TestCaseName && <span className={styles.variableMetaSecondary}>from {varInfo.TestCaseName}</span>}
        </div>
        <div className={styles.variableMetaRow}>
          <span className={styles.variableMetaLabel}>State</span>
          {getVariableStateTag(varInfo.VariableState)}
        </div>
        {!isOut && varInfo.TestCaseId && onNavigateToCase && (
          <div className={styles.variableMetaRow}>
            <span className={styles.variableMetaLabel}>Case</span>
            <a
              onClick={(e) => { e.preventDefault(); onNavigateToCase(varInfo.TestCaseId); }}
              style={{ fontSize: 12, color: '#1890ff', cursor: 'pointer' }}
            >
              {(() => {
                const matchedCase = executionPlan?.ExecutionOrder?.find(eo => eo.TestCaseId === varInfo.TestCaseId);
                return matchedCase ? `#${matchedCase.TestId} ${varInfo.TestCaseName}` : varInfo.TestCaseName;
              })()}
            </a>
          </div>
        )}
      </div>
    );
  };

  const renderVariableMapTab = () => {
    if (!executionPlan) return <Empty description="No variable data available" className={styles.emptyState} />;

    const outVars = executionPlan.OutVariables ?? [];
    const inVars = executionPlan.InVariables ?? [];

    return (
      <>
        <div className={styles.variableGrid}>
          <div className={styles.variableColumn}>
            <div className={styles.variableColumnHeader}>
              <Space>
                <Text strong>Output Variables</Text>
                <Badge count={outVars.length} style={{ backgroundColor: '#1890ff' }} />
              </Space>
            </div>
            {outVars.length > 0 ? (
              outVars.map((v) => renderVariableCard(v, true))
            ) : (
              <Empty description="No output variables" image={Empty.PRESENTED_IMAGE_SIMPLE} />
            )}
          </div>

          <div className={styles.variableColumn}>
            <div className={styles.variableColumnHeader}>
              <Space>
                <Text strong>Input Variables</Text>
                <Badge count={inVars.length} style={{ backgroundColor: '#fa8c16' }} />
              </Space>
            </div>
            {inVars.length > 0 ? (
              inVars.map((v) => renderVariableCard(v, false))
            ) : (
              <Empty description="No input variables required" image={Empty.PRESENTED_IMAGE_SIMPLE} />
            )}
          </div>
        </div>
      </>
    );
  };

  const renderDependencyGraphTab = () => {
    if (!executionPlan || !executionPlan.ExecutionOrder || executionPlan.ExecutionOrder.length === 0) {
      return <Empty description="No dependency graph available" className={styles.emptyState} />;
    }

    const { downstream } = buildAdjacencyLists(executionPlan);

    return (
      <div className={styles.depGraphList}>
        <div style={{ marginBottom: 12, fontSize: 12, color: '#999' }}>
          Shows dependency relationships between test cases. Click a row to highlight related cases.
        </div>
        {executionPlan.ExecutionOrder.map((item) => {
          const upstreamDeps = item.Dependencies || [];
          const downstreamIds = downstream[item.TestId] ? Array.from(downstream[item.TestId]) : [];
          const downstreamCases = downstreamIds.map(dsId => executionPlan.ExecutionOrder.find(eo => eo.TestId === dsId)).filter(Boolean);
          const hasNoDeps = upstreamDeps.length === 0 && downstreamCases.length === 0;

          return (
            <div key={item.TestId} className={styles.depGraphItem}>
              <div className={styles.depGraphItemHeader}>
                <span className={`${styles.stepBadge} ${styles.stepBadgeBlue}`}>#{item.TestId}</span>
                <span className={styles.depGraphCaseName}>{item.TestCaseName}</span>
                {(item.StepCount ?? 0) > 0 && <Tag color="default" style={{ marginLeft: 4 }}>{item.StepCount} steps</Tag>}
              </div>
              {!hasNoDeps && (
                <div className={styles.depGraphItemDeps}>
                  {upstreamDeps.length > 0 && (
                    <div className={styles.depRow}>
                      <span className={styles.depPrefixUpstream}>← depends on:</span>
                      {upstreamDeps.map((dep, idx) => (
                        <Tag key={`up-${idx}`} color="blue">
                          #{executionPlan.ExecutionOrder.find(eo => eo.TestCaseId === dep.TestCaseId)?.TestId || '?'} {dep.TestCaseName} {dep.VariableName ? `(${dep.VariableName})` : ''}
                        </Tag>
                      ))}
                    </div>
                  )}
                  {downstreamCases.length > 0 && (
                    <div className={styles.depRow}>
                      <span className={styles.depPrefixDownstream}>→ feeds into:</span>
                      {downstreamCases.map((dsCase, idx) => {
                        const dep = dsCase!.Dependencies.find((d: any) => d.TestCaseId === item.TestCaseId);
                        return (
                          <Tag key={`down-${idx}`} color="green">
                            #{dsCase!.TestId} {dsCase!.TestCaseName} {dep?.VariableName ? `(${dep.VariableName})` : ''}
                          </Tag>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
              {hasNoDeps && (
                <div className={styles.depGraphItemDeps}>
                  <span style={{ fontSize: 11, color: '#999' }}>No dependencies</span>
                </div>
              )}
            </div>
          );
        })}
      </div>
    );
  };

  const drawerTitle = (
    <div className={styles.drawerHeader}>
      <Space>
        <ApartmentOutlined />
        <span>Dynamic Execution Plan</span>
      </Space>
      <Button
        type="text"
        icon={<ReloadOutlined />}
        onClick={fetchExecutionPlan}
        loading={loading}
        size="small"
      >
        Refresh
      </Button>
    </div>
  );

  const tabItems = [
    {
      key: 'executionOrder',
      label: (
        <Space>
          <ExclamationCircleOutlined />
          Execution Order
        </Space>
      ),
      children: renderExecutionOrderTab(),
    },
    {
      key: 'variableMap',
      label: (
        <Space>
          <CheckCircleOutlined />
          Variable Map
        </Space>
      ),
      children: renderVariableMapTab(),
    },
    {
      key: 'dependencyGraph',
      label: (
        <Space>
          <ApartmentOutlined />
          Dependency Graph
        </Space>
      ),
      children: renderDependencyGraphTab(),
    },
  ];

  return (
    <Drawer
      width={900}
      open={open}
      onClose={onClose}
      title={drawerTitle}
      placement="right"
    >
      {loading && !executionPlan ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: '40px' }}>
          <Spin size="large" />
        </div>
      ) : error ? (
        <div>
          <Alert message={error} type="error" showIcon />
          <div style={{ marginTop: 16, textAlign: 'center' }}>
            <Button type="primary" onClick={fetchExecutionPlan}>Retry</Button>
          </div>
        </div>
      ) : (
        <Tabs
          activeKey={activeTab}
          onChange={setActiveTab}
          items={tabItems}
        />
      )}
      <VariableTracePanel
        visible={!!traceVariable}
        onClose={() => setTraceVariable(null)}
        suiteId={suiteId}
        variableName={traceVariable || ''}
      />
    </Drawer>
  );
};

export default DynamicExecutionPlanDrawer;
