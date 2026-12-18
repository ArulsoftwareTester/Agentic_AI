import React, { useCallback, useEffect, useState } from 'react';
import {
  Collapse,
  Tag,
  Button,
  Tooltip,
  Alert,
  Badge,
  message,
  Space,
  Typography,
  Empty,
  Spin,
  Modal,
} from 'antd';
import {
  InfoCircleOutlined,
  ReloadOutlined,
  CheckOutlined,
  ClusterOutlined,
  BugOutlined,
  FileSearchOutlined,
  GlobalOutlined,
  ExperimentOutlined,
  CarryOutOutlined,
  CopyOutlined,
  RobotOutlined,
} from '@ant-design/icons';
import {
  listCapabilityGaps,
  listAllResolved,
  resolveCapabilityGap,
  resolveCapabilityGapBatch,
} from '@/api/projectApi';
import type { CapabilityGapItem } from '@/api/projectApi';

const { Text, Paragraph } = Typography;

/**
 * Action Items Card — surfaces open pipeline TODOs from the CapabilityGap
 * table so the user can fix them in their IDE (Trae/Cursor) and then click
 * "Mark as Done" to close. Resolved items disappear from this list.
 *
 * Display philosophy: user-friendly, bilingual (中英文对照), no jargon.
 * The technical fields (GapType, Context, Action hash, RootCauseCode) are
 * NOT shown to the user — only the human-readable SuggestedFix text.
 *
 * GapType → user-friendly grouping:
 *   1-3: Step Builder Issues  / 步骤构建失败
 *   4:   Test Coverage Gaps   / 测试覆盖缺口
 *   5:   Case Failure Hints   / Case 失败提示
 *   6:   Page-Feature Gaps    / 页面-功能匹配缺口
 *   7:   Dry-run Failures    / Dry-run 验证失败
 */

export interface ActionItemsCardProps {
  projectName?: string;
  runGuid?: string | null;
}

// User-friendly group definitions. `icon` is the Fluent-style icon shown
// next to the group title. `labelEn` + `labelZh` are bilingual labels.
const GAP_GROUPS: {
  keys: number[];
  labelEn: string;
  labelZh: string;
  color: string;
  icon: React.ReactNode;
  hint: string;
}[] = [
  {
    keys: [1, 2, 3],
    labelEn: 'Step Builder Issues',
    labelZh: '步骤构建失败',
    color: 'magenta',
    icon: <BugOutlined />,
    hint: 'The harness could not auto-generate executable steps for some cases. Inspect the case step templates (page_template / form_template) and add the missing action handlers.',
  },
  {
    keys: [4],
    labelEn: 'Test Coverage Gaps',
    labelZh: '测试覆盖缺口',
    color: 'orange',
    icon: <FileSearchOutlined />,
    hint: 'Some pages have low test coverage. Add more test cases for the listed pages to improve coverage.',
  },
  {
    keys: [5],
    labelEn: 'Case Failure Hints',
    labelZh: 'Case 失败提示',
    color: 'red',
    icon: <BugOutlined />,
    hint: 'Cases that failed during dry-run validation. Each item shows the failure reason and a suggested fix.',
  },
  {
    keys: [6],
    labelEn: 'Page-Feature Gaps',
    labelZh: '页面-功能匹配缺口',
    color: 'purple',
    icon: <GlobalOutlined />,
    hint: 'The harness detected ontology entries (entities/flows) that do not map to any runtime page, or pages that lack expected UI elements. Fix by aligning the ontology with the actual app structure.',
  },
  {
    keys: [7],
    labelEn: 'Dry-run Failures',
    labelZh: 'Dry-run 验证失败',
    color: 'volcano',
    icon: <ExperimentOutlined />,
    hint: 'Cases that failed the dry-run script execution. Inspect the error and fix the step template or case definition.',
  },
];

const TOOLTIP_TEXT =
  '此卡片显示 harness pipeline 自动检测到的待修复问题。在 Trae/Cursor 中修复后，点击 "标记完成" 关闭。下次 pipeline 运行时如果修复生效，该问题不会再出现。';

/**
 * Extract a short, human-readable title from the gap item.
 *
 * Priority:
 *   1. SuggestedFix (most user-friendly — written by the rule engine)
 *   2. ErrorPattern (contains the detail text, prefixed by gap_type)
 *   3. Action (fallback — may contain a hash suffix, strip it)
 *
 * The title is truncated to 120 chars for display.
 */
function extractTitle(gap: CapabilityGapItem): string {
  let title = gap.SuggestedFix || '';
  if (!title) {
    // ErrorPattern is "gap_type: detail" — take the part after the colon.
    const ep = gap.ErrorPattern || '';
    const colonIdx = ep.indexOf(': ');
    title = colonIdx >= 0 ? ep.substring(colonIdx + 2) : ep;
  }
  if (!title) {
    // Action may contain "#<hash>" suffix — strip it for display.
    title = (gap.Action || '').replace(/#[a-f0-9]{8}$/, '');
  }
  // Truncate to 120 chars with ellipsis.
  return title.length > 120 ? title.substring(0, 117) + '...' : title;
}

/**
 * Extract the fix instruction from the gap item.
 * If SuggestedFix equals the title (already shown above), return empty.
 */
function extractFixInstruction(gap: CapabilityGapItem, title: string): string {
  const fix = gap.SuggestedFix || '';
  // If SuggestedFix was used as the title, don't repeat it.
  if (fix === title) return '';
  return fix;
}

/**
 * P-CaseStage: Map GapType to the pipeline stage that produced it.
 * CapabilityGapEntity is generic (no stage field), so we infer the stage
 * from GapType. This lets the user see which stage produced each todo
 * without adding case-specific fields to the shared entity.
 */
const GAP_TYPE_TO_STAGE: Record<number, { key: string; label: string; color: string }> = {
  1: { key: 'semantic_builder', label: 'Semantic Builder', color: 'blue' },
  2: { key: 'semantic_builder', label: 'Semantic Builder', color: 'blue' },
  3: { key: 'run', label: 'Case Run', color: 'orange' },
  4: { key: 'case_generator', label: 'Case Generator', color: 'cyan' },
  5: { key: 'run', label: 'Case Run', color: 'orange' },
  6: { key: 'semantic_builder', label: 'Semantic Builder', color: 'blue' },
  7: { key: 'validation', label: 'Validation', color: 'red' },
};

function getStageForGap(gap: CapabilityGapItem): { key: string; label: string; color: string } {
  return GAP_TYPE_TO_STAGE[gap.GapType] || { key: 'unknown', label: 'Unknown', color: 'default' };
}

/**
 * Generate a structured AI prompt for fixing a single action item.
 *
 * The prompt is designed to be copy-pasted directly into an AI coding
 * assistant (Trae/Cursor). It includes:
 *   1. Task description
 *   2. Problem context (all diagnostic fields)
 *   3. Suggested fix (from rule engine)
 *   4. SOP reference (case-fail-diagnostic-sop.md)
 *   5. Instructions for the AI (diagnose → fix → verify → mark resolved)
 *
 * The AI should follow the SOP, fix the underlying issue, add a unit test,
 * and then call the resolve API to mark the gap as resolved.
 */
function generateAIPrompt(gap: CapabilityGapItem): string {
  const gapTypeNames: Record<number, string> = {
    1: 'NoBuilder (no template found for this action)',
    2: 'BuilderFailure (template exists but script generation failed)',
    3: 'RecordingDiscovered (gap found during recording)',
    4: 'CoverageGap (page has low or zero test coverage)',
    5: 'FailureClassification (case failed during execution)',
    6: 'OntologyGap (ontology entry does not map to runtime page)',
    7: 'DryRunFailure (case failed dry-run validation)',
  };

  const gapTypeName = gapTypeNames[gap.GapType] || `Unknown (GapType=${gap.GapType})`;
  const lines: string[] = [];

  lines.push('## Task');
  lines.push('Fix the following harness pipeline issue following the Case Failure Diagnostic SOP.');
  lines.push('After fixing, mark the gap as resolved by calling the resolve API.');
  lines.push('');
  lines.push('## Problem Type');
  lines.push(`${gapTypeName}`);
  lines.push('');
  lines.push('## Context');
  lines.push(`- Project: ${gap.Project || 'N/A'}`);
  lines.push(`- Context/Page: ${gap.Context || 'N/A'}`);
  lines.push(`- Action: ${gap.Action || 'N/A'}`);
  lines.push(`- TargetType: ${gap.TargetType || 'N/A'}`);
  lines.push(`- ErrorPattern: ${gap.ErrorPattern || 'N/A'}`);
  lines.push(`- RootCauseCode: ${gap.RootCauseCode || 'N/A'}`);
  lines.push(`- OccurrenceCount: ${gap.OccurrenceCount || 1}`);
  lines.push(`- FirstSeen: ${gap.FirstSeen || 'N/A'}`);
  lines.push(`- LastSeen: ${gap.LastSeen || 'N/A'}`);
  if (gap.RunGuid) lines.push(`- RunGuid: ${gap.RunGuid}`);
  if (gap.StepNo != null) lines.push(`- StepNo: ${gap.StepNo}`);
  if (gap.RootStepNo != null) lines.push(`- RootStepNo: ${gap.RootStepNo}`);
  if (gap.IsCascadedFailure) lines.push(`- IsCascadedFailure: true (this is a cascade from an upstream false-pass)`);

  lines.push('');
  lines.push('## Suggested Fix (from rule engine)');
  lines.push(gap.SuggestedFix || 'No suggestion available — diagnose manually using the SOP.');

  lines.push('');
  lines.push('## Diagnostic SOP (case-fail-diagnostic-sop.md)');
  lines.push('Follow this SOP step by step:');
  lines.push('- Step -1: Call GET http://localhost:5001/TestCaseRunResult/GetAiSuggestion?testCaseId=&suiteId= for AI analysis');
  lines.push('- Step -2: Check harness 不作为 (semantic_snapshot, css_prefix, intent_hint, template else:unsupported)');
  lines.push('- Step 0: For verify failures, query ActualResult from DB (base64 decode, check actual value)');
  lines.push('- Step 1: Check backend log (grep runGuid, find failed step + error message)');
  lines.push('- Step 2: Check MCP log (grep runGuid, find LLM script + Python traceback)');
  lines.push('- Step 3: Check audit-dom JSON (element count, visible state)');
  lines.push('- Step 4: Check CapabilityGap table (project field, ErrorPattern, IsCascadedFailure)');
  lines.push('- Step 4.5: IntentHint consistency check (action vs hint.action, label vs hint.label)');
  lines.push('- Step 5: Locate root cause (not symptom — find the specific function and code line)');
  lines.push('- Step 6: Fix + verify + add unit test (python -m pytest)');

  if (gap.FailedScript) {
    lines.push('');
    lines.push('## Failed Script (from last run)');
    lines.push('```python');
    lines.push(gap.FailedScript);
    lines.push('```');
  }

  if (gap.PageUrl) {
    lines.push('');
    lines.push('## Page URL (at failure time)');
    lines.push(gap.PageUrl);
  }

  if (gap.DomSummary) {
    lines.push('');
    lines.push('## DOM Summary (captured at failure)');
    lines.push('```json');
    lines.push(gap.DomSummary);
    lines.push('```');
  }

  if (gap.IntentSnippet) {
    lines.push('');
    lines.push('## Intent Snippet (LLM input that produced the failed script)');
    lines.push('```json');
    lines.push(gap.IntentSnippet);
    lines.push('```');
  }

  lines.push('');
  lines.push('## Instructions for AI');
  lines.push('1. Diagnose the root cause following the SOP above (do NOT skip steps)');
  lines.push('2. Fix the underlying issue in the codebase (not symptom-level patches)');
  lines.push('3. Add a unit test for the fix (tests/adhoc/test_*.py)');
  lines.push('4. Verify the fix (run the test, check logs)');
  lines.push(`5. Mark this gap as resolved: POST http://localhost:5001/api/capabilitygap/resolve { "Id": ${gap.Id} }`);
  lines.push('6. Or restart the pipeline — backend auto-detects if the issue is fixed');

  return lines.join('\n');
}

export const ActionItemsCard: React.FC<ActionItemsCardProps> = ({
  projectName,
  runGuid,
}) => {
  // runGuid is accepted for future per-run filtering but not used in the
  // current API (the list endpoint is project-scoped only).
  void runGuid;

  const [gaps, setGaps] = useState<CapabilityGapItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [resolvingIds, setResolvingIds] = useState<Set<number>>(new Set());
  const [expandedPromptIds, setExpandedPromptIds] = useState<Set<number>>(new Set());
  const [copiedId, setCopiedId] = useState<number | null>(null);
  const [showResolvedModal, setShowResolvedModal] = useState(false);
  const [resolvedItems, setResolvedItems] = useState<CapabilityGapItem[]>([]);
  const [resolvedLoading, setResolvedLoading] = useState(false);
  const [resolvedFilter, setResolvedFilter] = useState<'all' | 'auto' | 'manual' | 'ai'>('all');

  const fetchGaps = useCallback(async () => {
    if (!projectName) {
      setGaps([]);
      return;
    }
    setLoading(true);
    try {
      const res = await listCapabilityGaps(projectName, 'open');
      // Backend wraps the response in { Tag, Data }. Some deployments may
      // return a raw array — handle both shapes defensively.
      const payload = res?.data?.Data ?? res?.data ?? [];
      setGaps(Array.isArray(payload) ? payload : []);
    } catch (err: any) {
      message.error(`Failed to load action items: ${err?.message || err}`);
    } finally {
      setLoading(false);
    }
  }, [projectName]);

  const fetchResolvedItems = useCallback(async () => {
    if (!projectName) {
      setResolvedItems([]);
      return;
    }
    setResolvedLoading(true);
    try {
      const res: any = await listAllResolved(projectName);
      const payload = res?.data?.Data ?? res?.data ?? [];
      setResolvedItems(Array.isArray(payload) ? payload : []);
    } catch (err: any) {
      message.error(`Failed to load resolved items: ${err?.message || err}`);
    } finally {
      setResolvedLoading(false);
    }
  }, [projectName]);

  const resolvedCount = resolvedItems.length;
  const filteredResolved = resolvedFilter === 'all'
    ? resolvedItems
    : resolvedItems.filter((g) => g.ResolvedBy === resolvedFilter);
  const autoCount = resolvedItems.filter((g) => g.ResolvedBy === 'auto').length;
  const manualCount = resolvedItems.filter((g) => g.ResolvedBy === 'manual').length;
  const aiCount = resolvedItems.filter((g) => g.ResolvedBy === 'ai').length;

  useEffect(() => {
    fetchGaps();
  }, [fetchGaps]);

  const handleResolveOne = async (id: number) => {
    setResolvingIds((prev) => new Set(prev).add(id));
    try {
      await resolveCapabilityGap(id);
      message.success('已标记为完成 / Marked as done. 下次 pipeline 运行时将验证修复。');
      await fetchGaps();
    } catch (err: any) {
      message.error(`Resolve failed: ${err?.message || err}`);
    } finally {
      setResolvingIds((prev) => {
        const next = new Set(prev);
        next.delete(id);
        return next;
      });
    }
  };

  const handleBatchResolve = async (gap: CapabilityGapItem) => {
    setResolvingIds((prev) => new Set(prev).add(gap.Id));
    try {
      await resolveCapabilityGapBatch({
        Project: gap.Project,
        Context: gap.Context,
        Action: gap.Action,
        ErrorPattern: gap.ErrorPattern,
        GapType: gap.GapType,
      });
      message.success(
        `已批量关闭所有同类问题 / Batch resolved all matching gaps.`
      );
      await fetchGaps();
    } catch (err: any) {
      message.error(`Batch resolve failed: ${err?.message || err}`);
    } finally {
      setResolvingIds((prev) => {
        const next = new Set(prev);
        next.delete(gap.Id);
        return next;
      });
    }
  };

  const togglePrompt = (id: number) => {
    setExpandedPromptIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const copyPromptToClipboard = async (gap: CapabilityGapItem) => {
    const prompt = generateAIPrompt(gap);
    try {
      await navigator.clipboard.writeText(prompt);
      setCopiedId(gap.Id);
      message.success('提示词已复制到剪贴板 / Prompt copied to clipboard');
      setTimeout(() => setCopiedId(null), 2000);
    } catch {
      message.error('复制失败 / Copy failed — please select and copy manually');
    }
  };

  const copyGroupPrompts = async (group: { items: CapabilityGapItem[]; labelEn: string }) => {
    const combined = group.items
      .map((gap, idx) => {
        const sep = '═'.repeat(60);
        return `${sep}\n# Item ${idx + 1} of ${group.items.length} (${group.labelEn})\n${sep}\n${generateAIPrompt(gap)}`;
      })
      .join('\n\n');
    try {
      await navigator.clipboard.writeText(combined);
      message.success(`已复制 ${group.items.length} 条提示词 / Copied ${group.items.length} prompts`);
    } catch {
      message.error('批量复制失败 / Batch copy failed');
    }
  };

  const copyAllOpenPrompts = async () => {
    const allItems = grouped.flatMap((g) => g.items);
    if (allItems.length === 0) {
      message.warning('没有待办事项 / No open action items');
      return;
    }
    const sections = grouped.map((group) => {
      const sep = '═'.repeat(60);
      const header = `${sep}\n# Category: ${group.labelZh} / ${group.labelEn} (${group.items.length} items)\n${sep}`;
      const items = group.items
        .map((gap, idx) => {
          const isep = '-'.repeat(40);
          return `${isep}\n## Item ${idx + 1} of ${group.items.length}\n${isep}\n${generateAIPrompt(gap)}`;
        })
        .join('\n\n');
      return header + '\n\n' + items;
    });
    const combined =
      '# Action Items — All Open Gaps\n' +
      `# Project: ${projectName || 'N/A'}\n` +
      `# Total: ${allItems.length} items in ${grouped.length} categories\n` +
      `# Generated: ${new Date().toISOString()}\n\n` +
      sections.join('\n\n');
    try {
      await navigator.clipboard.writeText(combined);
      message.success(`已复制全部 ${allItems.length} 条提示词 / Copied all ${allItems.length} prompts`);
    } catch {
      message.error('复制失败 / Copy failed');
    }
  };

  // Bucket gaps by GapType. Empty buckets are hidden to keep the UI compact.
  const grouped = GAP_GROUPS.map((group) => ({
    ...group,
    items: gaps.filter((g) => group.keys.includes(g.GapType)),
  })).filter((g) => g.items.length > 0);

  const totalOpen = gaps.length;

  return (
    <div style={{ color: '#1f2937' }}>
      {/* Toolbar — title + refresh button */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          marginBottom: 12,
        }}
      >
        <Space>
          <CarryOutOutlined style={{ fontSize: 16, color: '#1890ff' }} />
          <Text strong style={{ color: '#1f2937' }}>
            待办事项 / Action Items
          </Text>
          {totalOpen > 0 && (
            <Badge
              count={totalOpen}
              style={{ backgroundColor: '#fa8c16' }}
            />
          )}
          <Tooltip title={TOOLTIP_TEXT}>
            <InfoCircleOutlined style={{ color: '#1890ff' }} />
          </Tooltip>
        </Space>
        <Space>
          <Button
            size="small"
            icon={<RobotOutlined />}
            onClick={copyAllOpenPrompts}
            disabled={totalOpen === 0}
            style={{ borderColor: '#00359b', color: '#00359b' }}
          >
            复制总提示词 / Copy All Prompts
          </Button>
          <Button
            size="small"
            icon={<CheckOutlined />}
            onClick={() => {
              setShowResolvedModal(true);
              fetchResolvedItems();
            }}
          >
            Resolved Items
            {resolvedCount > 0 && (
              <Badge
                count={resolvedCount}
                style={{ backgroundColor: '#52c41a', marginLeft: 6 }}
              />
            )}
          </Button>
          <Button
            size="small"
            icon={<ReloadOutlined />}
            onClick={fetchGaps}
            loading={loading}
          >
            刷新 / Refresh
          </Button>
        </Space>
      </div>

      <Spin spinning={loading && gaps.length === 0}>
        {gaps.length === 0 ? (
          <Empty
            description={
              projectName
                ? '没有待办事项 — pipeline 状态健康 / No open action items — pipeline is healthy.'
                : '请先选择项目 / Select a project to view action items.'
            }
          />
        ) : (
          <>
            {/* Summary banner — shows total count + what to do */}
            <Alert
              type="info"
              showIcon
              style={{ marginBottom: 12 }}
              message={`检测到 ${totalOpen} 个待修复问题 / ${totalOpen} issue(s) need attention`}
              description={
                <span style={{ fontSize: 12, color: '#1f2937' }}>
                  点击「AI 修复提示词」展开结构化提示词，复制后粘贴到 AI 编程工具即可按 SOP 自动修复。
                  Click "AI Fix Prompt" to expand a structured prompt, copy it to your AI coding assistant to auto-fix following the SOP.
                </span>
              }
            />
            <Collapse
              defaultActiveKey={grouped.map((g) => g.labelEn)}
              items={grouped.map((group) => ({
                key: group.labelEn,
                label: (
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', width: '100%' }}>
                    <Space>
                      {group.icon}
                      <Text strong style={{ color: '#1f2937' }}>
                        {group.labelZh} / {group.labelEn}
                      </Text>
                      <Tag color={group.color}>{group.items.length}</Tag>
                    </Space>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        copyGroupPrompts(group);
                      }}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 4,
                        background: 'transparent',
                        border: '1px solid #00359b',
                        color: '#00359b',
                        borderRadius: 999,
                        padding: '2px 10px',
                        fontSize: 12,
                        cursor: 'pointer',
                      }}
                    >
                      <CopyOutlined />
                      复制全部提示词 / Copy All Prompts
                    </button>
                  </div>
                ),
                children: (
                  <>
                    {/* Group-level hint — explains what this category means */}
                    <Alert
                      type="warning"
                      showIcon
                      style={{ marginBottom: 12, fontSize: 12 }}
                      message={group.hint}
                    />
                    {group.items.map((gap) => {
                      const title = extractTitle(gap);
                      const fixInstruction = extractFixInstruction(gap, title);
                      const isExpanded = expandedPromptIds.has(gap.Id);
                      return (
                        <div
                          key={gap.Id}
                          style={{
                            marginBottom: 12,
                            paddingBottom: 12,
                            borderBottom: '1px dashed #f0f0f0',
                          }}
                        >
                          {/* Main title — the problem description */}
                          <Paragraph
                            style={{
                              marginBottom: 4,
                              fontWeight: 500,
                              color: '#1f2937',
                            }}
                          >
                            {title}
                          </Paragraph>

                          {/* P-CaseStage: show stage + RunGuid for traceability */}
                          <div style={{ marginBottom: 4, display: 'flex', gap: 4, flexWrap: 'wrap', alignItems: 'center' }}>
                            <Tag color={getStageForGap(gap).color} style={{ fontSize: 11 }}>
                              {getStageForGap(gap).label}
                            </Tag>
                            {gap.RunGuid && (
                              <Text type="secondary" style={{ fontSize: 11 }}>
                                Run: {gap.RunGuid.substring(0, 8)}...
                              </Text>
                            )}
                          </div>

                          {/* Fix instruction (if different from title) */}
                          {fixInstruction && (
                            <div
                              style={{
                                marginBottom: 8,
                                padding: '6px 10px',
                                background: '#fffbe6',
                                borderLeft: '3px solid #faad14',
                                borderRadius: 2,
                                fontSize: 12,
                                color: '#595959',
                                lineHeight: 1.6,
                              }}
                            >
                              <Text
                                strong
                                style={{ fontSize: 12, color: '#fa8c16' }}
                              >
                                修复建议 / Fix:{' '}
                              </Text>
                              {fixInstruction}
                            </div>
                          )}

                          {/* Occurrence count (only if > 1) */}
                          {gap.OccurrenceCount > 1 && (
                            <Tag
                              color="orange"
                              style={{ marginBottom: 8 }}
                            >
                              出现 {gap.OccurrenceCount} 次 · {gap.OccurrenceCount} occurrences
                            </Tag>
                          )}

                          {/* Action buttons */}
                          <Space>
                            <button
                              type="button"
                              onClick={() => handleResolveOne(gap.Id)}
                              disabled={resolvingIds.has(gap.Id)}
                              style={{
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: 6,
                                background: '#52c41a',
                                borderColor: '#52c41a',
                                color: '#ffffff',
                                border: '1px solid #52c41a',
                                borderRadius: 999,
                                padding: '4px 14px',
                                fontSize: 13,
                                fontWeight: 500,
                                cursor: resolvingIds.has(gap.Id) ? 'not-allowed' : 'pointer',
                                opacity: resolvingIds.has(gap.Id) ? 0.6 : 1,
                              }}
                            >
                              <CheckOutlined />
                              {resolvingIds.has(gap.Id) ? '处理中…' : '标记完成 / Mark as Done'}
                            </button>
                            <button
                              type="button"
                              onClick={() => handleBatchResolve(gap)}
                              disabled={resolvingIds.has(gap.Id)}
                              style={{
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: 6,
                                background: '#ffffff',
                                borderColor: '#00359b',
                                color: '#00359b',
                                border: '1px solid #00359b',
                                borderRadius: 999,
                                padding: '4px 14px',
                                fontSize: 13,
                                fontWeight: 500,
                                cursor: resolvingIds.has(gap.Id) ? 'not-allowed' : 'pointer',
                                opacity: resolvingIds.has(gap.Id) ? 0.6 : 1,
                              }}
                            >
                              <ClusterOutlined />
                              批量关闭同类 / Batch Resolve
                            </button>
                            <button
                              type="button"
                              onClick={() => togglePrompt(gap.Id)}
                              style={{
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: 6,
                                background: isExpanded ? '#e6f4ff' : 'transparent',
                                borderColor: '#00359b',
                                color: '#00359b',
                                border: '1px solid #00359b',
                                borderRadius: 999,
                                padding: '4px 14px',
                                fontSize: 13,
                                fontWeight: 500,
                                cursor: 'pointer',
                              }}
                            >
                              <RobotOutlined />
                              {isExpanded ? '收起提示词 / Hide Prompt' : 'AI 修复提示词 / AI Fix Prompt'}
                            </button>
                            <button
                              type="button"
                              onClick={() => copyPromptToClipboard(gap)}
                              style={{
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: 6,
                                background: copiedId === gap.Id ? '#52c41a' : 'transparent',
                                borderColor: '#52c41a',
                                color: copiedId === gap.Id ? '#ffffff' : '#52c41a',
                                border: '1px solid #52c41a',
                                borderRadius: 999,
                                padding: '4px 14px',
                                fontSize: 13,
                                fontWeight: 500,
                                cursor: 'pointer',
                              }}
                            >
                              <CopyOutlined />
                              {copiedId === gap.Id ? '已复制 / Copied' : '复制 / Copy'}
                            </button>
                          </Space>

                          {/* AI Prompt display — collapsible */}
                          {isExpanded && (
                            <pre
                              style={{
                                marginTop: 8,
                                padding: 12,
                                background: '#f6f8fa',
                                border: '1px solid #e1e4e8',
                                borderRadius: 6,
                                fontSize: 12,
                                lineHeight: 1.5,
                                color: '#1f2937',
                                overflowX: 'auto',
                                whiteSpace: 'pre-wrap',
                                wordBreak: 'break-word',
                                maxHeight: '400px',
                                overflowY: 'auto',
                              }}
                            >
                              {generateAIPrompt(gap)}
                            </pre>
                          )}
                        </div>
                      );
                    })}
                  </>
                ),
              }))}
            />
          </>
        )}
      </Spin>

      {/* Resolved Items Modal — shows all resolved gaps with filter by resolvedBy */}
      <Modal
        title={
          <span style={{ color: '#1f2937' }}>
            <CheckOutlined style={{ marginRight: 8, color: '#52c41a' }} />
            已完成事项 / Resolved Items
            <Tag color="green" style={{ marginLeft: 8 }}>{resolvedCount}</Tag>
          </span>
        }
        open={showResolvedModal}
        onCancel={() => setShowResolvedModal(false)}
        footer={null}
        width={820}
        styles={{ body: { maxHeight: '70vh', overflowY: 'auto', color: '#1f2937' } }}
      >
        <div style={{ marginBottom: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            onClick={() => setResolvedFilter('all')}
            style={{
              padding: '4px 12px',
              borderRadius: 999,
              border: `1px solid ${resolvedFilter === 'all' ? '#00359b' : '#d9d9d9'}`,
              background: resolvedFilter === 'all' ? '#00359b' : 'transparent',
              color: resolvedFilter === 'all' ? '#fff' : '#00359b',
              cursor: 'pointer',
              fontSize: 12,
            }}
          >
            全部 / All ({resolvedCount})
          </button>
          <button
            onClick={() => setResolvedFilter('auto')}
            style={{
              padding: '4px 12px',
              borderRadius: 999,
              border: `1px solid ${resolvedFilter === 'auto' ? '#52c41a' : '#d9d9d9'}`,
              background: resolvedFilter === 'auto' ? '#52c41a' : 'transparent',
              color: resolvedFilter === 'auto' ? '#fff' : '#52c41a',
              cursor: 'pointer',
              fontSize: 12,
            }}
          >
            自动 / Auto ({autoCount})
          </button>
          <button
            onClick={() => setResolvedFilter('manual')}
            style={{
              padding: '4px 12px',
              borderRadius: 999,
              border: `1px solid ${resolvedFilter === 'manual' ? '#1890ff' : '#d9d9d9'}`,
              background: resolvedFilter === 'manual' ? '#1890ff' : 'transparent',
              color: resolvedFilter === 'manual' ? '#fff' : '#1890ff',
              cursor: 'pointer',
              fontSize: 12,
            }}
          >
            手动 / Manual ({manualCount})
          </button>
          <button
            onClick={() => setResolvedFilter('ai')}
            style={{
              padding: '4px 12px',
              borderRadius: 999,
              border: `1px solid ${resolvedFilter === 'ai' ? '#722ed1' : '#d9d9d9'}`,
              background: resolvedFilter === 'ai' ? '#722ed1' : 'transparent',
              color: resolvedFilter === 'ai' ? '#fff' : '#722ed1',
              cursor: 'pointer',
              fontSize: 12,
            }}
          >
            AI / AI ({aiCount})
          </button>
        </div>

        <Spin spinning={resolvedLoading}>
          {filteredResolved.length === 0 ? (
            <Empty description="没有已解决的事项 / No resolved items" />
          ) : (
            filteredResolved.map((gap) => {
              const title = extractTitle(gap);
              const byLabel = gap.ResolvedBy === 'auto'
                ? 'Pipeline 自动'
                : gap.ResolvedBy === 'manual'
                  ? '手动标记'
                  : gap.ResolvedBy === 'ai'
                    ? 'AI 修复'
                    : (gap.ResolvedBy || '未知');
              const byColor = gap.ResolvedBy === 'auto'
                ? 'green'
                : gap.ResolvedBy === 'manual'
                  ? 'blue'
                  : gap.ResolvedBy === 'ai'
                    ? 'purple'
                    : 'default';
              return (
                <div
                  key={gap.Id}
                  style={{
                    marginBottom: 8,
                    paddingBottom: 8,
                    borderBottom: '1px dashed #f0f0f0',
                  }}
                >
                  <Paragraph style={{ marginBottom: 4, color: '#1f2937' }}>
                    {title}
                  </Paragraph>
                  <Space size="small">
                    <Tag color={byColor}>{byLabel}</Tag>
                    {gap.ResolvedAt && (
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        {new Date(gap.ResolvedAt).toLocaleString()}
                      </Text>
                    )}
                    {gap.ResolvedRunGuid && (
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        Run: {gap.ResolvedRunGuid.substring(0, 8)}...
                      </Text>
                    )}
                  </Space>
                </div>
              );
            })
          )}
        </Spin>
      </Modal>
    </div>
  );
};

export default ActionItemsCard;
