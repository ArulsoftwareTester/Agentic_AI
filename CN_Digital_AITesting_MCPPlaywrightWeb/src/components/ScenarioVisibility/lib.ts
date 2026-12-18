/**
 * Spec: visualize-complex-scenario-process — pure helpers shared by the
 * ScenarioVisibility components (no React, no antd — easy to reason about).
 */
import type {
  CaseSemanticAudit,
  FaultSkipRecord,
  JourneySkipRecord,
  RejectedCasesArtifact,
  ResolvedCase,
  ResolvedStep,
  StageFunnel,
  SupervisionReport,
} from './types';

/** Cases above this step count are flagged as "长旅程 Long Journey". */
export const LONG_JOURNEY_THRESHOLD = 12;

/**
 * Bilingual scenario-family names (mirrors backend
 * `semantic_harness._50_scenarios.scenario_templates.SCENARIO_NAMES`).
 * The yield matrix only carries bare IDs ("P1", "P17", "NJ-2") — humans
 * cannot be expected to memorize the registry, so every render site goes
 * through {@link scenarioLabel} to show the name next to the ID.
 */
export const SCENARIO_NAMES: Record<string, string> = {
  // ── Page-level flows (P1-P29) ────────────────────────────────────────
  P1: 'Create Entity 创建实体',
  P2: 'Update Entity 更新实体',
  P3: 'Delete Entity 删除实体',
  P4: 'Search/Filter 搜索/筛选',
  P5: 'Modal Operation 弹窗操作',
  P6: 'Upload File 上传文件',
  P7: 'Multi-step Form 多步表单',
  P8: 'Chained Navigation 链式导航',
  P9: 'Table Interaction 表格交互',
  P10: 'Form Submit + Verify 表单提交+验证',
  P11: 'Tab Switch Tab 切换',
  P12: 'Pagination 分页',
  P13: 'Export/Download 导出/下载',
  P14: 'Bulk Action 批量操作',
  P15: 'Progressive Validation 渐进校验',
  P16: 'Cancel No Side Effect 取消无副作用',
  P17: 'Bidirectional Sort 双向排序',
  P18: 'Empty State 空状态',
  P19: 'Error State 错误状态',
  P20: 'Notification 通知提醒',
  P21: 'Settings/Preferences 设置/偏好',
  P22: 'Refresh/Reload 刷新/重载',
  P23: 'Confirmation Both Paths 确认双路径',
  P24: 'Copy/Clone 复制/克隆',
  P25: 'Status Filter 状态筛选',
  P26: 'Navigation Breadcrumb 面包屑导航',
  P27: 'Per-Field Search 逐字段搜索',
  P28: 'Modal CRUD 弹窗 CRUD',
  P29: 'Bulk Select + Action 批量选择+操作',
  // ── Element-level checks (P30-P47) ───────────────────────────────────
  P30: 'Field Boundary Empty 字段边界-空值',
  P31: 'Field Boundary MaxLength 字段边界-最大长度',
  P32: 'Field Boundary SpecialChar 字段边界-特殊字符',
  P33: 'Field Verify Required 字段验证-必填',
  P34: 'Field Verify Format 字段验证-格式',
  P35: 'Field Verify Range 字段验证-范围',
  P36: 'Column Sort Asc 列排序-升序',
  P37: 'Column Sort Desc 列排序-降序',
  P38: 'Column Filter 列筛选',
  P39: 'Column Verify Cell 列校验-单元格',
  P40: 'Button Click With Precondition 按钮点击-前置条件',
  P41: 'Button Verify Disabled 按钮验证-禁用',
  P42: 'Button Verify Enabled 按钮验证-可用',
  P43: 'Tab Switch Verify Content Tab 切换-验证内容',
  P44: 'Tab Switch Verify URL Tab 切换-验证 URL',
  P45: 'Search Valid 搜索-有效输入',
  P46: 'Search No Result 搜索-无结果',
  P47: 'Search SpecialChar 搜索-特殊字符',
  // ── Scenario variants (edge cases of a base flow) ────────────────────
  'P1-Boundary': 'Create Entity - Boundary 创建实体-边界值',
  'P1-Duplicate': 'Create Entity - Duplicate 创建实体-重名',
  'P3-Cancel': 'Delete Entity - Cancel 删除实体-取消',
  'P4-NoResult': 'Search/Filter - NoResult 搜索-无结果',
  'P2-Update-Cancel': 'Update Entity - Update-Cancel 更新实体-取消',
  'P5-Modal-Cancel': 'Modal Operation - Modal-Cancel 弹窗操作-取消',
  'P11-Tab-DeepLink': 'Tab Switch - Tab-DeepLink Tab 切换-深链',
  'P12-Pagination-Boundary': 'Pagination - Pagination-Boundary 分页-边界',
  'P13-Export-Empty': 'Export/Download - Export-Empty 导出-空数据',
  'P17-Sort-Restore': 'Bidirectional Sort - Sort-Restore 双向排序-还原',
  'P24-Clone-Then-Edit': 'Copy/Clone - Clone-Then-Edit 复制/克隆-克隆后编辑',
  'P29-BulkSelect-Cancel': 'Bulk Select + Action - BulkSelect-Cancel 批量选择-取消',
  // ── Cross-object (P50-P55) ───────────────────────────────────────────
  P50: 'Cross-Object Create Parent+Child 跨对象-父子创建',
  P51: 'Cross-Object Delete Cascade 跨对象-级联删除',
  P52: 'Cross-Object Navigate Parent to Child 跨对象-父子导航',
  P53: 'Cross-Object Create in A Verify in B 跨页-A 创建 B 验证',
  P54: 'Cross-Object Update in B Verify in A 跨页-B 更新 A 验证',
  P55: 'Cross-Object Delete in B Verify Gone in A 跨页-B 删除 A 验证',
  // ── Fault-injection writes (P56-P59) ─────────────────────────────────
  P56: 'Duplicate-Name Create 重名创建',
  P57: 'Required Field Empty Submit 必填为空提交',
  P58: 'Boundary Value Submit 边界值提交',
  P59: 'Illegal Format Submit 非法格式提交',
  // ── Composite scenarios (P60-P62) ────────────────────────────────────
  P60: 'Search + Sort 搜索+排序',
  P61: 'Filter + Export 筛选+导出',
  P62: 'Filter + Paginate + BulkSelect 筛选+分页+批量选择',
  // ── Journeys (P70/P71) ───────────────────────────────────────────────
  P70: 'Full-Lifecycle Journey 全生命周期旅程',
  'P70-Wall': 'Full-Lifecycle Journey (Wall) 全生命周期旅程-只读墙',
  P71: 'Narrative Journey Approval 叙事旅程审批',
};

/**
 * Legend entries explaining the scenario-ID ranges, shown above the yield
 * matrix so a first-time reader understands the P-numbering scheme.
 */
export const SCENARIO_LEGEND: { range: string; label: string }[] = [
  { range: 'P1-P29', label: 'Page-level flows 页面级流程' },
  { range: 'P30-P47', label: 'Element-level checks 元素级验证' },
  { range: 'P50-P55', label: 'Cross-object & cross-page 跨对象/跨页' },
  { range: 'P56-P59', label: 'Fault-injection writes 容错注入' },
  { range: 'P60-P62', label: 'Composite scenarios 组合场景' },
  { range: 'P70/P71/NJ-*', label: 'Complex & narrative journeys 长旅程/叙事' },
];

/**
 * "P1" → "P1 · Create Entity 创建实体" (English first); unknown IDs
 * (e.g. "NJ-2") fall back to a prefix-appropriate label so nothing ever
 * renders as a bare code.
 */
export const scenarioLabel = (scenarioId: string): string => {
  const id = (scenarioId || '').trim();
  if (!id) return '(Unassigned 未分配)';
  const known = SCENARIO_NAMES[id];
  if (known) return `${id} · ${known}`;
  if (/^NJ/i.test(id)) return `${id} · Narrative Journey 叙事旅程`;
  return id;
};

/**
 * Narrow an unknown artifact payload to a plain object. Artifacts whose JSON
 * was corrupt arrive as raw strings — this guards every consumer.
 */
export const asObject = <T extends object>(value: unknown): T | null =>
  value && typeof value === 'object' && !Array.isArray(value) ? (value as T) : null;

/** Narrow an unknown artifact payload to a plain array (missing → []). */
export const asArray = <T>(value: unknown): T[] => (Array.isArray(value) ? (value as T[]) : []);

/** P70 / P71 / NJ-* rows carry the "复杂场景 Complex" highlight badge. */
export const isComplexScenario = (scenarioId: string): boolean =>
  /^NJ/i.test(scenarioId) || scenarioId === 'P70' || scenarioId === 'P71';

/**
 * Normalize a raw drop reason into a GROUP KEY.
 * Identical reasons must aggregate (e.g. "threshold_gate × 19"); verbose
 * per-case suffixes after ": " are cut so e.g. the 41 precheck failures that
 * differ only in the case-specific message merge into one bucket, while short
 * tails that carry real meaning ("Rejected by case_quality_gate: ...") stay.
 */
export const normalizeDropReason = (reason: string): string => {
  const idx = reason.indexOf(': ');
  if (idx === -1) return reason;
  return reason.slice(idx + 2).length > 60 ? reason.slice(0, idx) : reason;
};

/**
 * Synthetic drop ids ("flow A → B (P70)" from journey_skip, "page X (P59)"
 * from fault_skip) are display labels, NOT real case_name values — clicking
 * them must not open the JourneyDetailModal.
 */
export const isSyntheticDropId = (id: string): boolean => /^(flow|page) /.test(id);

// ─── Drop drill-down: collect + merge across sources ────────────────────────

export type DropSource =
  | 'stage_funnel'
  | 'supervision'
  | 'semantic_audit'
  | 'rejected'
  | 'journey_skip'
  | 'fault_skip';

/** Bilingual labels for the drop-data sources (English first). */
export const DROP_SOURCE_LABEL: Record<DropSource, string> = {
  stage_funnel: 'Stage funnel 阶段漏斗',
  supervision: 'Supervision gate 监督门',
  semantic_audit: 'Semantic audit 语义审计',
  rejected: 'Rejected artifact 拒绝工件',
  journey_skip: 'Journey skip 旅程跳过',
  fault_skip: 'Fault skip 故障模板跳过',
};

export interface DropEntry {
  caseId: string;
  reason: string;
  groupKey: string;
  source: DropSource;
  stage?: string;
  severity?: string;
  /** Optional human-readable explanation shown under the id in the drawer. */
  detail?: string;
}

/**
 * Merge dropped cases from every artifact into one flat list:
 *   - stage_funnel.json    stages[].dropped[] {case_id, reason}
 *   - supervision_report.json  failed checks → check_name + failed_cases
 *   - case_semantic_audit.json case_audits[].passed=false → first failure text
 *   - rejected_cases.json  string items or {case_id, reason} objects
 *   - journey_skip_records.json / fault_skip_records.json  generator-level
 *     per-FLOW skips (no case exists yet — a synthetic display id is built
 *     from the flow descriptor; scenario_id appended as "(SID)" so the
 *     matrix-row filter keeps working)
 * Reasons already carry stage prefixes like "whole_case_validation:threshold_gate".
 */
export const collectDrops = (
  stageFunnel: StageFunnel | null,
  supervision: SupervisionReport | null,
  semantic: CaseSemanticAudit | null,
  rejected: RejectedCasesArtifact | null,
  journeySkips?: JourneySkipRecord[] | null,
  faultSkips?: FaultSkipRecord[] | null,
): DropEntry[] => {
  const entries: DropEntry[] = [];

  (stageFunnel?.stages ?? []).forEach((stage) => {
    (stage.dropped ?? []).forEach((d) => {
      if (!d || typeof d.case_id !== 'string') return;
      const reason = typeof d.reason === 'string' && d.reason ? d.reason : 'unknown';
      entries.push({
        caseId: d.case_id,
        reason,
        groupKey: normalizeDropReason(reason),
        source: 'stage_funnel',
        stage: stage.name,
      });
    });
  });

  (supervision?.checks ?? []).forEach((check) => {
    if (check.passed) return;
    (check.failed_cases ?? []).forEach((caseId) => {
      const reason = `supervision_gate:${check.check_name}`;
      entries.push({
        caseId,
        reason,
        groupKey: reason,
        source: 'supervision',
        severity: check.severity,
      });
    });
  });

  (semantic?.case_audits ?? []).forEach((audit) => {
    if (audit.passed) return;
    const firstFailure =
      (audit.steps ?? []).flatMap((s) => s.failures ?? [])[0] ||
      (audit.steps ?? []).flatMap((s) => s.warnings ?? [])[0] ||
      'semantic_audit_failed';
    const reason = `semantic_audit:${firstFailure}`;
    entries.push({
      caseId: audit.case_name,
      reason,
      groupKey: normalizeDropReason(reason),
      source: 'semantic_audit',
    });
  });

  (Array.isArray(rejected?.rejected_cases) ? rejected.rejected_cases : []).forEach((item) => {
    if (typeof item === 'string') {
      entries.push({ caseId: item, reason: 'rejected_cases', groupKey: 'rejected_cases', source: 'rejected' });
    } else if (item && typeof item === 'object') {
      const obj = item as Record<string, unknown>;
      const caseId =
        typeof obj.case_id === 'string'
          ? obj.case_id
          : typeof obj.case_name === 'string'
            ? obj.case_name
            : JSON.stringify(obj).slice(0, 80);
      const reason = typeof obj.reason === 'string' && obj.reason ? obj.reason : 'rejected_cases';
      entries.push({ caseId, reason, groupKey: normalizeDropReason(reason), source: 'rejected' });
    }
  });

  // Generator-level per-FLOW skips (matrix "journey_skip" reason): no case_id
  // exists — synthesise "flow A → B (SID)" display ids from the descriptor.
  (journeySkips ?? []).forEach((r) => {
    if (!r || typeof r !== 'object') return;
    const sid = typeof r.scenario_id === 'string' ? r.scenario_id : '';
    const flow =
      r.parent_page || r.child_page
        ? `flow ${r.parent_page || '?'} → ${r.child_page || '?'}`
        : 'flow (unattributed)';
    const subReason = typeof r.reason === 'string' && r.reason ? r.reason : 'skipped';
    entries.push({
      caseId: `${flow} (${sid})`,
      reason: `journey_skip:${subReason}`,
      groupKey: `journey_skip:${subReason}`,
      source: 'journey_skip',
      detail: typeof r.detail === 'string' ? r.detail : undefined,
    });
  });

  // Generator-level per-PAGE fault-template skips (matrix "fault_gate" reason).
  (faultSkips ?? []).forEach((r) => {
    if (!r || typeof r !== 'object') return;
    const sid = typeof r.scenario_id === 'string' ? r.scenario_id : '';
    const pageDesc = r.page ? `page ${r.page}` : 'page (unattributed)';
    const subReason = typeof r.reason === 'string' && r.reason ? r.reason : 'skipped';
    entries.push({
      caseId: `${pageDesc} (${sid})`,
      reason: `fault_skip:${subReason}`,
      groupKey: `fault_skip:${subReason}`,
      source: 'fault_skip',
      detail: typeof r.detail === 'string' ? r.detail : undefined,
    });
  });

  return entries;
};

export interface DropGroup {
  groupKey: string;
  /** Number of drop occurrences (a case can be dropped at several stages). */
  count: number;
  sources: DropSource[];
  severities: string[];
  stages: string[];
  /** Unique case names under this reason group (first-seen order). */
  caseIds: string[];
}

/** Aggregate entries by groupKey: "reason × N" with case names underneath. */
export const groupDrops = (entries: DropEntry[]): DropGroup[] => {
  const map = new Map<string, DropGroup>();
  entries.forEach((e) => {
    let g = map.get(e.groupKey);
    if (!g) {
      g = { groupKey: e.groupKey, count: 0, sources: [], severities: [], stages: [], caseIds: [] };
      map.set(e.groupKey, g);
    }
    g.count += 1;
    if (!g.sources.includes(e.source)) g.sources.push(e.source);
    if (e.severity && !g.severities.includes(e.severity)) g.severities.push(e.severity);
    if (e.stage && !g.stages.includes(e.stage)) g.stages.push(e.stage);
    if (!g.caseIds.includes(e.caseId)) g.caseIds.push(e.caseId);
  });
  return [...map.values()].sort((a, b) => b.count - a.count);
};

/**
 * Does a dropped-case name belong to a matrix scenario family?
 * Case names embed the family as a suffix: "... (P4)", "... (P70)",
 * "[NJ] Deal lifecycle: ... (NJ-2)". The P71 family materialises as [NJ]
 * narrative cases, so P71 also matches any "(NJ-…)" name.
 */
export const caseMatchesScenario = (caseId: string, scenarioId: string): boolean => {
  if (!scenarioId) return true;
  if (caseId.includes(`(${scenarioId})`)) return true;
  if (scenarioId === 'P71' && /\(NJ-/.test(caseId)) return true;
  return false;
};

// ─── Journey detail: semantic step grouping ──────────────────────────────────

export interface JourneyGroup {
  title: string;
  steps: ResolvedStep[];
}

const stepAction = (s: ResolvedStep): string => s.intent_hint?.action || s.intent || '';

/**
 * Group a case's steps into readable semantic phases (heuristic, per spec):
 *   - P70  : entry-nav → field fills → create submit → cross-page verify
 *            (grouped by intent_hint.action category, first-seen order)
 *   - NJ-* : narrative phases — split at each verify step (act → verify)
 *   - any other case with >12 steps: same verify-split heuristic
 *   - everything else: one single group
 * If steps ever carry an explicit phase field in intent hints, that branch
 * can be added here without touching the components.
 */
export const groupJourneySteps = (c: ResolvedCase): JourneyGroup[] => {
  const steps = c.steps ?? [];
  if (steps.length === 0) return [];
  const sid = (c.scenario_id || '').toUpperCase();
  const isNarrative = sid.startsWith('NJ') || c.template_type === 'narrative_journey';
  const isP70 = sid === 'P70';
  const isLong = steps.length > LONG_JOURNEY_THRESHOLD;

  if (!isNarrative && !isP70 && !isLong) {
    return [{ title: 'All Steps 全部步骤', steps }];
  }

  if (isP70) {
    const labelFor = (act: string): string => {
      if (act === 'navigate') return 'Entry Navigation 入口导航';
      if (act === 'fill') return 'Field Fills 字段填充';
      if (act === 'click') return 'Click Actions 页面操作';
      if (act === 'submit') return 'Create Submit 创建提交';
      if (act === 'verify') return 'Cross-page Verify 跨页验证';
      return 'Other Steps 其他步骤';
    };
    const order: string[] = [];
    const buckets = new Map<string, ResolvedStep[]>();
    steps.forEach((s) => {
      const label = labelFor(stepAction(s));
      let bucket = buckets.get(label);
      if (!bucket) {
        bucket = [];
        buckets.set(label, bucket);
        order.push(label);
      }
      bucket.push(s);
    });
    return order.map((label) => ({ title: label, steps: buckets.get(label)! }));
  }

  // Narrative journeys + other long journeys: split at verify steps.
  const groups: JourneyGroup[] = [];
  let current: ResolvedStep[] = [];
  steps.forEach((s) => {
    current.push(s);
    if (stepAction(s) === 'verify') {
      groups.push({ title: `Phase ${groups.length + 1} 阶段 ${groups.length + 1}`, steps: current });
      current = [];
    }
  });
  if (current.length > 0) {
    groups.push({ title: `Phase ${groups.length + 1} 阶段 ${groups.length + 1}`, steps: current });
  }
  return groups.length > 0 ? groups : [{ title: 'All Steps 全部步骤', steps }];
};
