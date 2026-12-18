using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：CapabilityGapDetector P2
    /// 日 期：2026-07-02
    /// 描 述：CapabilityGap 业务类 — 供 Controller 调用。
    ///         MCP fire-and-forget 上报 + 前端查询/标记。
    /// </summary>
    public class CapabilityGapBLL
    {
        private readonly CapabilityGapService _service;

        /// <summary>
        /// P1b-CapGap: project key 缓存（pid_xxx → 项目名）。
        /// 避免每次 Upsert 都查 DB。ConcurrentDictionary 线程安全。
        /// </summary>
        private static readonly ConcurrentDictionary<string, string> _projectKeyCache = new ConcurrentDictionary<string, string>();

        public CapabilityGapBLL() : this(new CapabilityGapService()) { }

        /// <summary>测试用：允许注入 mock service</summary>
        internal CapabilityGapBLL(CapabilityGapService service)
        {
            _service = service ?? new CapabilityGapService();
        }

        #region 写入（MCP 上报）

        /// <summary>
        /// P1b-CapGap: 将 project 字段 normalize 为项目名（如 "oneforma"/"flow"）。
        /// 防御性编程：无论上报者传 "pid_xxx" 还是项目名，BLL 层统一转换。
        /// pid_xxx 格式 → 解析 projectId → 查 ProjectEntity.Name → normalize。
        /// 已是项目名格式 → 原样返回。
        /// 查询失败 → 返回 "unknown"（不阻塞上报）。
        /// </summary>
        private string NormalizeProjectKey(string project)
        {
            if (string.IsNullOrEmpty(project)) return "unknown";
            /* 已是项目名格式（不以 "pid_" 开头），直接返回 */
            if (!project.StartsWith("pid_", StringComparison.OrdinalIgnoreCase))
            {
                // P-TodoCollector: normalize display name to canonical form
                // so "Testing Coworker" (from frontend Select) matches
                // "testing_coworker" (stored by RecordAsync). Convert to
                // lowercase and replace spaces with underscores. Already-
                // canonical names (e.g., "testing_coworker") are unchanged.
                // P-Fix-CopyDrift: delegate to canonical ProjectService rule.
                return ProjectService.NormalizeProjectName(project);
            }

            return _projectKeyCache.GetOrAdd(project, key =>
            {
                try
                {
                    /* 解析 pid_ 后面的数字 */
                    string idStr = key.Substring(4);
                    if (!long.TryParse(idStr, out long projectId) || projectId <= 0) return "unknown";

                    var projectBll = new ProjectBLL();
                    var entity = projectBll.GetEntity(projectId).GetAwaiter().GetResult();
                    if (entity?.Data == null || string.IsNullOrEmpty(entity.Data.Name))
                        return "unknown";
                    return NormalizeProjectName(entity.Data.Name);
                }
                catch
                {
                    return "unknown";
                }
            });
        }

        /// <summary>
        /// Known MCP project keys — mirrors the src/mcp_server/projects/ directory
        /// names (CMP repo). Keep in sync when a new MCP project folder is added.
        /// </summary>
        internal static readonly HashSet<string> KnownMcpProjectKeys = new HashSet<string>(StringComparer.Ordinal)
        {
            "centrifuge_pricing", "dealforce", "flow", "intune",
            "oneforma", "testing_coworker", "ups", "wcx",
        };

        /// <summary>
        /// P1b-CapGap: 项目名标准化（canonical 实现，OrchestratorStepExecutor 委托到此）。
        /// Hybrid rule (P-Fix-MultiWordProjectName):
        ///   1. Underscore slug（"Testing Coworker" → "testing_coworker"），
        ///      与 MCP projects/ 目录 + ProjectService/HarnessBLL slug 规则一致；
        ///      若命中 KnownMcpProjectKeys 直接返回。
        ///   2. 首词 + 移除 -prod/-qa/-test 后缀（"Flow TMS-prod" → "flow"），
        ///      兼容旧版带后缀展示名；若命中 KnownMcpProjectKeys 返回。
        ///   3. 默认返回 underscore slug（新多词项目保持可区分）。
        /// Bug evidence: 旧首词截断规则把 "Testing Coworker" 截成 "testing"，
        /// MCP 按 "testing" 找不到项目目录 → 加载空语义快照 → CSS 前缀回退
        /// .ant-（实际为 .ai-testing-）→ modal 定位失败。
        /// </summary>
        internal static string NormalizeProjectName(string name)
        {
            if (string.IsNullOrEmpty(name)) return "unknown";
            /* underscores → spaces first so slug input ("testing_coworker") also works */
            string lower = name.Trim().ToLowerInvariant().Replace('_', ' ');
            /* Rule 1: underscore slug */
            string slug = lower.Replace(' ', '_');
            if (KnownMcpProjectKeys.Contains(slug)) return slug;
            /* Rule 2: first word + strip -prod/-qa/-test suffix */
            int spaceIdx = lower.IndexOf(' ');
            string firstWord = spaceIdx > 0 ? lower.Substring(0, spaceIdx) : lower;
            int dashIdx = firstWord.IndexOf('-');
            if (dashIdx > 0) firstWord = firstWord.Substring(0, dashIdx);
            if (KnownMcpProjectKeys.Contains(firstWord)) return firstWord;
            /* Rule 3: default underscore slug */
            return string.IsNullOrEmpty(slug) ? "unknown" : slug;
        }

        /// <summary>
        /// Upsert 一条缺口记录（同 Project+Context+Action 累加 count）。
        /// P1b-CapGap: 自动将 pid_xxx 格式的 project normalize 为项目名，
        /// 确保同一项目的 gap 记录不会因格式不同而分散。
        /// </summary>
        public async Task<TData<bool>> UpsertAsync(CapabilityGapEntity entity)
        {
            var obj = new TData<bool>();
            if (entity == null || string.IsNullOrEmpty(entity.Context) || string.IsNullOrEmpty(entity.Action))
            {
                obj.Tag = 0;
                obj.Message = "Context 和 Action 不能为空";
                return obj;
            }

            /* P1b-CapGap: 防御性 normalize — 无论上报者传什么格式，统一为项目名 */
            string originalProject = entity.Project;
            entity.Project = NormalizeProjectKey(entity.Project);
            if (originalProject != entity.Project)
            {
                LogHelper.Info($"[CapabilityGap-Normalize] project '{originalProject}' → '{entity.Project}' (context={entity.Context}, action={entity.Action})");
            }

            obj.Data = await _service.UpsertAsync(entity);
            obj.Tag = 1;
            obj.Message = obj.Data ? "inserted" : "updated (count++)";
            return obj;
        }

        /// <summary>
        /// P3-BuilderFailure: 上报 builder 失败缺口。
        /// executor 失败时（有 _root_cause）调用此方法，聚合 (Project,Context,Action,ErrorPattern)。
        /// 当 OccurrenceCount >= threshold 时返回告警标记，前端雷达可高亮。
        /// </summary>
        /// <param name="project">项目标识</param>
        /// <param name="context">执行上下文（如 "flow_modal"）</param>
        /// <param name="action">LLM 请求的 action（如 "verify"）</param>
        /// <param name="targetType">target.type（如 "radio"）</param>
        /// <param name="errorPattern">错误模式签名（如 "Expected text not found in table"）</param>
        /// <param name="rootCauseCode">根因码（如 "ASSERTION_FAILED"）</param>
        /// <param name="runGuid">批次运行 ID</param>
        /// <param name="intentSnippet">intent 片段（前 256 字符）</param>
        /// <param name="threshold">告警阈值，默认 3 次</param>
        /// <param name="failedScript">P8-DiagRich: 失败时 LLM 生成的脚本内容（前 2000 字符）</param>
        /// <param name="pageUrl">P8-DiagRich: 失败时的页面 URL（前 512 字符）</param>
        /// <param name="domSummary">P8-DiagRich: 失败时的 DOM 结构化摘要（前 2000 字符）</param>
        /// <param name="isCascadedFailure">P9-CascadeDetect: 是否为级联失败（前序步骤假成功导致）</param>
        /// <param name="stepNo">P9-CascadeDetect: 本步骤号</param>
        /// <param name="rootStepNo">P9-RootStepTrace: 真正根因步骤号（级联时指向上游假成功步骤）</param>
        /// <returns>Tag=1 且 Data=true 表示触发告警（count>=threshold）</returns>
        public async Task<TData<bool>> ReportBuilderFailureAsync(
            string project, string context, string action, string targetType,
            string errorPattern, string rootCauseCode, string runGuid,
            string intentSnippet = null, int threshold = 3,
            string failedScript = null, string pageUrl = null, string domSummary = null,
            bool isCascadedFailure = false, int? stepNo = null, int? rootStepNo = null)
        {
            var obj = new TData<bool>();
            if (string.IsNullOrEmpty(context) || string.IsNullOrEmpty(action))
            {
                obj.Tag = 0;
                obj.Message = "Context 和 Action 不能为空";
                return obj;
            }

            var entity = new CapabilityGapEntity
            {
                Project = project,
                Context = context,
                Action = action,
                TargetType = targetType,
                GapType = 2, /* BuilderFailure */
                ErrorPattern = errorPattern,
                RootCauseCode = rootCauseCode,
                RunGuid = runGuid,
                IntentSnippet = intentSnippet,
                /* P8-DiagRich: 诊断快照字段，供开发者直接定位"脚本哪里错 + 在哪个页面 + 页面上有什么" */
                FailedScript = failedScript,
                PageUrl = pageUrl,
                DomSummary = domSummary,
                /* P9-CascadeDetect: 级联失败标记 + 根因步骤号 */
                IsCascadedFailure = isCascadedFailure,
                StepNo = stepNo,
                RootStepNo = rootStepNo ?? stepNo,  /* 非级联时 RootStepNo = 本步骤号 */
                Status = "open"
            };

            /* P9-CascadeDetect: 级联失败不参与聚合统计（避免污染 OccurrenceCount）
             * 仅插入记录供分析，不触发 upsert count++ */
            if (isCascadedFailure)
            {
                await _service.InsertAsync(entity);
                obj.Data = false;
                obj.Tag = 1;
                obj.Message = $"cascaded-failure recorded (step={stepNo}, rootStep={rootStepNo}, NOT counted)";
                return obj;
            }

            await _service.UpsertAsync(entity);

            /* 查询当前聚合 count，判断是否触发告警 */
            var list = await _service.GetListAsync(project, "open");
            var matched = list.Find(e =>
                e.Context == context && e.Action == action && e.GapType == 2
                && e.ErrorPattern == errorPattern);
            int count = matched?.OccurrenceCount ?? 0;

            obj.Data = count >= threshold;
            obj.Tag = 1;
            obj.Message = count >= threshold
                ? $"ALERT: BuilderFailure '{errorPattern}' reached {count} (>= threshold {threshold})"
                : $"reported (count={count}, threshold={threshold})";
            return obj;
        }

        /// <summary>
        /// P3-阈值告警: 获取所有达到阈值的 BuilderFailure 缺口（供前端雷达高亮展示）。
        /// </summary>
        public async Task<TData<List<CapabilityGapEntity>>> GetThresholdAlertsAsync(string project = null, int threshold = 3)
        {
            var obj = new TData<List<CapabilityGapEntity>>();
            var list = await _service.GetListAsync(project, "open");
            /* 筛选 BuilderFailure 类型且 count >= threshold */
            obj.Data = list.FindAll(e => e.GapType == 2 && e.OccurrenceCount >= threshold);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        #endregion

        #region 读取

        /// <summary>获取缺口列表（可按 Project / Status 过滤）</summary>
        public async Task<TData<List<CapabilityGapEntity>>> GetListAsync(string project = null, string status = null)
        {
            var obj = new TData<List<CapabilityGapEntity>>();
            // P-TodoCollector: normalize project name so "Testing Coworker"
            // (display name from frontend Select) matches "testing_coworker"
            // (canonical name stored by RecordAsync). Without this, the
            // ActionItemsCard badge always shows 0.
            var normalized = NormalizeProjectKey(project);
            obj.Data = await _service.GetListAsync(normalized, status);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        /// <summary>获取聚合摘要（按出现次数排序）</summary>
        public async Task<TData<List<CapabilityGapEntity>>> GetSummaryAsync(string project = null)
        {
            var obj = new TData<List<CapabilityGapEntity>>();
            obj.Data = await _service.GetSummaryAsync(project);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        /// <summary>获取单条</summary>
        public async Task<TData<CapabilityGapEntity>> GetEntity(long id)
        {
            var obj = new TData<CapabilityGapEntity>();
            obj.Data = await _service.GetEntity(id);
            obj.Tag = obj.Data != null ? 1 : 0;
            return obj;
        }

        /// <summary>
        /// P-ResolvedTracking: 获取本次 run resolve 的所有 gap。
        /// 前端"Resolved Items (本次)"展示用。
        /// </summary>
        public async Task<TData<List<CapabilityGapEntity>>> GetResolvedInRunAsync(
            string project, string runGuid)
        {
            var obj = new TData<List<CapabilityGapEntity>>();
            var normalized = NormalizeProjectKey(project);
            obj.Data = await _service.GetResolvedInRunAsync(normalized, runGuid);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// P-ResolvedTracking: 获取项目所有 resolved 的 gap。
        /// 前端"Resolved Items (全部)"展示用。
        /// </summary>
        public async Task<TData<List<CapabilityGapEntity>>> GetAllResolvedAsync(string project)
        {
            var obj = new TData<List<CapabilityGapEntity>>();
            var normalized = NormalizeProjectKey(project);
            obj.Data = await _service.GetAllResolvedAsync(normalized);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// P1: 获取供 LLM prompt 注入的历史 Gap 教训（auditClue）。
        ///
        /// 用途：
        /// - StandardizeTestSteps 阶段：注入 context 信息，避免 LLM 重复犯错
        /// - GeneratePlaywrightScript 阶段：注入 auditClue，引导脚本生成避开已知坑
        /// - AutoHealScript 阶段：注入 Gap 上下文，提升自愈成功率
        ///
        /// 返回值：已格式化的 auditClue 字符串，可直接拼接到 prompt 中。
        /// 单条 Gap 格式：[context={Context}, action={Action}] {ErrorPattern} (count={OccurrenceCount})
        /// 截断策略：单条 Gap 不超过 500 字符，整体不超过 topN=3 条。
        /// </summary>
        /// <param name="project">项目标识（必填）</param>
        /// <param name="context">执行上下文（可选，同上下文优先）</param>
        /// <param name="errorPattern">错误模式签名（可选，同错误模式优先）</param>
        /// <param name="topN">返回最大条数，默认 3</param>
        public virtual async Task<string> GetAuditClueForPromptAsync(
            string project, string context = null, string errorPattern = null, int topN = 3)
        {
            if (string.IsNullOrEmpty(project))
                return string.Empty;

            try
            {
                var gaps = await _service.GetForPromptAsync(project, context, errorPattern, topN);
                if (gaps == null || gaps.Count == 0)
                    return string.Empty;

                var lines = new List<string>();
                foreach (var gap in gaps)
                {
                    /* 单条 Gap 格式：[context=xxx, action=yyy] errorPattern (count=N) */
                    string snippet = !string.IsNullOrEmpty(gap.IntentSnippet) && gap.IntentSnippet.Length > 100
                        ? gap.IntentSnippet.Substring(0, 100) + "..."
                        : (gap.IntentSnippet ?? "");
                    string errorInfo = !string.IsNullOrEmpty(gap.ErrorPattern) ? gap.ErrorPattern : snippet;
                    string line = $"[context={gap.Context}, action={gap.Action}] {errorInfo} (count={gap.OccurrenceCount})";
                    /* 截断 500 字符，超长加 ...(truncated) */
                    if (line.Length > 500)
                        line = line.Substring(0, 497) + "...";
                    lines.Add(line);
                }
                return string.Join("\n", lines);
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[CapabilityGap-GetAuditClue] project={project}, context={context}: {ex.Message}");
                return string.Empty;
            }
        }

        #endregion

        #region 更新

        /// <summary>
        /// P-AutoResolve: Auto-resolve stale gaps after a successful pipeline run.
        ///
        /// Called after a pipeline run completes successfully (all test cases passed).
        /// Resolves all open gaps for the project whose LastSeen is older than
        /// the run start time — meaning the error did NOT recur in this run,
        /// so the underlying issue is likely fixed.
        ///
        /// Only auto-resolves failure-related gap types (2=BuilderFailure,
        /// 5=FailureClassification, 7=DryRunFailure). CoverageGap (4) and
        /// OntologyGap (6) require manual verification.
        ///
        /// Called from OrchestratorResultService.FinalizeRunStatus when isSuccess=true.
        /// </summary>
        /// <param name="project">Project name (will be normalized)</param>
        /// <param name="runStartTime">When the pipeline run started</param>
        /// <param name="runGuid">RunGuid of the successful run (for ResolvedRunGuid tracking)</param>
        /// <returns>Tag=1, Data=count of auto-resolved gaps</returns>
        public async Task<TData<int>> AutoResolveGapsAfterSuccessfulRunAsync(
            string project, DateTime runStartTime, string runGuid = null)
        {
            var obj = new TData<int>();
            if (string.IsNullOrEmpty(project))
            {
                obj.Tag = 0;
                obj.Message = "project is required";
                return obj;
            }

            var normalized = NormalizeProjectKey(project);
            var openGaps = await _service.GetListAsync(normalized, "open");
            if (openGaps == null || openGaps.Count == 0)
            {
                obj.Data = 0;
                obj.Tag = 1;
                obj.Message = "no open gaps to auto-resolve";
                return obj;
            }

            /* Only auto-resolve failure-related gaps (2, 5, 7).
             * CoverageGap (4) and OntologyGap (6) require manual verification. */
            var autoResolvableTypes = new HashSet<int> { 2, 5, 7 };
            var staleGaps = openGaps
                .Where(g => autoResolvableTypes.Contains(g.GapType)
                            && g.LastSeen.HasValue
                            && g.LastSeen.Value < runStartTime)
                .ToList();

            int resolvedCount = 0;
            foreach (var gap in staleGaps)
            {
                try
                {
                    await _service.ResolveAsync(gap.Id ?? 0, "auto", runGuid);
                    resolvedCount++;
                    LogHelper.Info(
                        $"[CapabilityGap-AutoResolve] gap Id={gap.Id} auto-resolved " +
                        $"(project={normalized}, type={gap.GapType}, " +
                        $"lastSeen={gap.LastSeen}, runStart={runStartTime}, runGuid={runGuid})");
                }
                catch (Exception ex)
                {
                    LogHelper.Warn(
                        $"[CapabilityGap-AutoResolve] failed to resolve gap Id={gap.Id}: {ex.Message}");
                }
            }

            obj.Data = resolvedCount;
            obj.Tag = 1;
            obj.Message = resolvedCount > 0
                ? $"auto-resolved {resolvedCount} gap(s) after successful run"
                : "no stale gaps to auto-resolve";
            return obj;
        }

        /// <summary>
        /// 标记为已解决。
        /// P-ResolvedTracking: 记录 resolvedBy (manual/ai)。
        /// </summary>
        /// <param name="id">gap id</param>
        /// <param name="resolvedBy">"manual" (用户点按钮) / "ai" (AI 编程工具)</param>
        public async Task<TData<bool>> ResolveAsync(long id, string resolvedBy = "manual")
        {
            var obj = new TData<bool>();
            obj.Data = await _service.ResolveAsync(id, resolvedBy);
            obj.Tag = obj.Data ? 1 : 0;
            obj.Message = obj.Data ? "resolved" : "not found";
            return obj;
        }

        /// <summary>
        /// P1a-BatchResolve: 批量标记为已解决。
        /// 按 (Project, Context, Action, ErrorPattern, GapType) 匹配 open 记录批量 resolved。
        /// 至少需要 1 个过滤条件，防止误清空全部。
        /// P-ResolvedTracking: 记录 resolvedBy (manual/ai)。
        /// </summary>
        /// <param name="gapType">缺口类型（0=不限, 1=NoBuilder, 2=BuilderFailure）</param>
        /// <param name="resolvedBy">"manual" / "ai"</param>
        /// <returns>Tag=1, Data=受影响行数</returns>
        public async Task<TData<int>> ResolveBatchAsync(string project = null, string context = null,
            string action = null, string errorPattern = null, int gapType = 0,
            string resolvedBy = "manual")
        {
            var obj = new TData<int>();
            /* 安全护栏：至少 1 个过滤条件，防止清空全部 open 记录 */
            if (string.IsNullOrEmpty(project) && string.IsNullOrEmpty(context)
                && string.IsNullOrEmpty(action) && string.IsNullOrEmpty(errorPattern)
                && gapType <= 0)
            {
                obj.Tag = 0;
                obj.Message = "至少需要 1 个过滤条件 (project/context/action/errorPattern/gapType)";
                return obj;
            }

            obj.Data = await _service.ResolveBatchAsync(project, context, action, errorPattern, gapType, resolvedBy);
            obj.Tag = 1;
            obj.Message = $"resolved {obj.Data} record(s)";
            return obj;
        }

        /// <summary>重新打开</summary>
        public async Task<TData<bool>> ReopenAsync(long id)
        {
            var obj = new TData<bool>();
            obj.Data = await _service.ReopenAsync(id);
            obj.Tag = obj.Data ? 1 : 0;
            obj.Message = obj.Data ? "reopened" : "not found";
            return obj;
        }

        #endregion
    }
}
