using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：StepwiseSedimentation Task 1
    /// 日 期：2026-07-08
    /// 描 述：CapabilityLearned 业务类 — 供 Controller 调用。
    ///         录制时 Upsert 沉淀 + 执行时 fast-path 查询 + 执行后 Confidence 调整。
    /// Spec: stepwise-sedimentation/spec.md §3.1 / §7.3
    /// </summary>
    public class CapabilityLearnedBLL
    {
        private readonly CapabilityLearnedService _service;

        /// <summary>
        /// project key 缓存（pid_xxx → 项目名）。
        /// 与 CapabilityGapBLL._projectKeyCache 同构，避免每次 Upsert 都查 DB。
        /// ConcurrentDictionary 线程安全。
        /// </summary>
        private static readonly ConcurrentDictionary<string, string> _projectKeyCache = new ConcurrentDictionary<string, string>();

        /// <summary>
        /// P-Fix-ActionWhitelist: Only actions with stable business semantics should be
        /// sedimented to CapabilityLearned. scroll/wait/navigate have no business
        /// meaning and risk hijacking steps (e.g. cap#997 scroll hijacked Step 9).
        /// Reference: Case 失败诊断 SOP感想 #7
        /// </summary>
        private static readonly HashSet<string> _ACTION_BLACKLIST = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        {
            "scroll", "wait", "navigate", "hover", "blur", "focus"
        };

        public CapabilityLearnedBLL() : this(new CapabilityLearnedService()) { }

        /// <summary>测试用：允许注入 mock service</summary>
        internal CapabilityLearnedBLL(CapabilityLearnedService service)
        {
            _service = service ?? new CapabilityLearnedService();
        }

        #region 写入（录制时沉淀）

        /// <summary>
        /// 将 project 字段 normalize 为项目名（如 "oneforma"/"flow"）。
        /// 防御性编程：无论上报者传 "pid_xxx" 还是项目名，BLL 层统一转换。
        /// pid_xxx 格式 → 解析 projectId → 查 ProjectEntity.Name → normalize。
        /// 已是项目名格式 → 原样返回。
        /// 查询失败 → 返回 "unknown"（不阻塞上报）。
        /// 与 CapabilityGapBLL.NormalizeProjectKey 同构，复用 CapabilityGapBLL.NormalizeProjectName。
        /// </summary>
        private string NormalizeProjectKey(string project)
        {
            if (string.IsNullOrEmpty(project)) return "unknown";
            /* 已是项目名格式（不以 "pid_" 开头），直接返回 */
            if (!project.StartsWith("pid_", StringComparison.OrdinalIgnoreCase)) return project;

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
                    /* 复用 CapabilityGapBLL 的项目名标准化逻辑（internal static） */
                    return CapabilityGapBLL.NormalizeProjectName(entity.Data.Name);
                }
                catch
                {
                    return "unknown";
                }
            });
        }

        /// <summary>
        /// Upsert 一条能力沉淀记录（防线 3：重复写入防护）。
        /// 同 Project+Context+Action+TargetType+SelectorHash 已存在 → OccurrenceCount++ + LastUsedAt 更新。
        /// P1b-CapGap 对齐：自动将 pid_xxx 格式的 project normalize 为项目名。
        /// </summary>
        public async Task<TData<bool>> UpsertAsync(CapabilityLearnedEntity entity)
        {
            var obj = new TData<bool>();
            if (entity == null || string.IsNullOrEmpty(entity.Context) || string.IsNullOrEmpty(entity.Action))
            {
                obj.Tag = 0;
                obj.Message = "Context 和 Action 不能为空";
                return obj;
            }

            /* P-Fix-ActionWhitelist: Reject actions without business semantics.
             * scroll/wait/navigate/hover/blur/focus should not be sedimented —
             * they are page-state operations, not business capabilities.
             * Root cause of cap#997 hijacking Step 9 (2026-07-14). */
            /* P-Fix-LLM-Sediment (Task 8): Bypass blacklist for LLM-fallback sediments.
             * lock is a runtime capability. When step execution source is "execution"
             * (LLM fallback script), AutoLock must not reject sedimentation — even for
             * scroll/wait/navigate/hover/blur/focus actions. These are LLM-generated
             * capabilities that need to be locked for future FastPath reuse.
             * Spec: llm-fallback-classifier-rule-resync/spec.md (Task 8) */
            bool isLlmExecutionSource = string.Equals(entity.Source, "execution", StringComparison.OrdinalIgnoreCase);
            if (!isLlmExecutionSource && _ACTION_BLACKLIST.Contains(entity.Action))
            {
                obj.Tag = 0;
                obj.Message = $"Action '{entity.Action}' is blacklisted (no business semantics, not sedimented)";
                LogHelper.Info($"[CapabilityLearned-Blacklist] rejected action='{entity.Action}' (project={entity.Project}, context={entity.Context}, source={entity.Source})");
                return obj;
            }
            if (isLlmExecutionSource && _ACTION_BLACKLIST.Contains(entity.Action))
            {
                LogHelper.Info($"[CapabilityLearned-Blacklist-Bypass] action='{entity.Action}' allowed (source=execution, LLM fallback sediment)");
            }

            /* 防御性 normalize — 无论上报者传什么格式，统一为项目名 */
            string originalProject = entity.Project;
            entity.Project = NormalizeProjectKey(entity.Project);
            if (originalProject != entity.Project)
            {
                LogHelper.Info($"[CapabilityLearned-Normalize] project '{originalProject}' → '{entity.Project}' (context={entity.Context}, action={entity.Action})");
            }

            bool inserted = await _service.UpsertAsync(entity);
            obj.Data = inserted;
            obj.Tag = 1;
            obj.Message = inserted ? "inserted" : "updated (occurrence++)";
            return obj;
        }

        /// <summary>
        /// C1-Fix: Sediment a verified_run intent_hint after an LLM-routed step passes.
        /// Dedup by Project+Context+Action+TargetType. If an existing record (any source)
        /// is found → upgrade it to verified_run with the higher-quality IntentHintJson.
        /// If none → insert a new verified_run record.
        /// Spec: recording-human-in-the-loop/spec.md §10.1 断点 C1
        ///
        /// P5 (v6 Spec): <paramref name="templateHash"/> is the current MCP-side template hash.
        /// Stored on insert and refreshed on update — this is the primary re-sediment path
        /// that keeps records bound to the current template version.
        /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354)
        /// </summary>
        /// <param name="project">Project key (pid_xxx or normalized name)</param>
        /// <param name="context">Execution context (e.g. "form")</param>
        /// <param name="action">Action type (e.g. "click")</param>
        /// <param name="targetType">Target element type (e.g. "button")</param>
        /// <param name="intentHintJson">Serialized IntentHint JSON (human-reviewed → LLM → execution-verified)</param>
        /// <param name="templateHash">
        /// Current MCP-side template hash (optional). Pass null when caller has no MCP
        /// connectivity; the record will be created/updated with empty hash (wildcard
        /// match in FastPath until next re-sediment).
        /// </param>
        public async Task<TData<bool>> UpsertVerifiedRunAsync(
            string project, string context, string action,
            string targetType, string intentHintJson, string templateHash = null)
        {
            var obj = new TData<bool>();
            if (string.IsNullOrEmpty(context) || string.IsNullOrEmpty(action))
            {
                obj.Tag = 0;
                obj.Message = "Context and Action cannot be empty";
                return obj;
            }
            /* Normalize project key — same defensive pattern as UpsertAsync */
            string normalizedProject = NormalizeProjectKey(project);
            obj.Data = await _service.UpsertVerifiedRunAsync(
                normalizedProject, context, action, targetType, intentHintJson, templateHash);
            obj.Tag = 1;
            obj.Message = obj.Data ? "inserted" : "updated (verified_run)";
            return obj;
        }

        #endregion

        #region 读取

        /// <summary>
        /// 查询能力沉淀（双模式）。
        /// 模式 1（精确查重）：传入 selectorHash → 按唯一键精确匹配（write_learned 用）。
        /// 模式 2（候选查询）：不传 selectorHash → 按 (Project, Context, Action) 查 topN 条（fast-path 用）。
        ///
        /// P5 (v6 Spec): <paramref name="templateHash"/> enables stale-cache detection in
        /// candidate mode (FastPath). Records whose stored hash differs from the current
        /// hash are filtered out (with wildcard fallback for pre-P5 records).
        /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354)
        /// </summary>
        public async Task<TData<List<CapabilityLearnedEntity>>> QueryAsync(
            string project, string context = null, string action = null,
            string targetType = null, string selectorHash = null, int topN = 5,
            string templateHash = null)
        {
            var obj = new TData<List<CapabilityLearnedEntity>>();
            if (string.IsNullOrEmpty(project))
            {
                obj.Tag = 0;
                obj.Message = "project 不能为空";
                return obj;
            }
            /* 查询时也 normalize，保证与写入侧 key 一致 */
            string normalizedProject = NormalizeProjectKey(project);
            obj.Data = await _service.QueryAsync(
                normalizedProject, context, action, targetType, selectorHash, topN, templateHash);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        /// <summary>获取能力列表（可按 Project / Status 过滤，前端查看用）</summary>
        public async Task<TData<List<CapabilityLearnedEntity>>> GetListAsync(string project = null, string status = null)
        {
            var obj = new TData<List<CapabilityLearnedEntity>>();
            string normalizedProject = string.IsNullOrEmpty(project) ? null : NormalizeProjectKey(project);
            obj.Data = await _service.GetListAsync(normalizedProject, status);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        /// <summary>获取单条</summary>
        public async Task<TData<CapabilityLearnedEntity>> GetEntity(long id)
        {
            var obj = new TData<CapabilityLearnedEntity>();
            obj.Data = await _service.GetEntity(id);
            obj.Tag = obj.Data != null ? 1 : 0;
            return obj;
        }

        #endregion

        #region 更新（执行后 Confidence 调整 — Phase 2 消费侧）

        /// <summary>
        /// 执行成功后强化能力。
        /// Confidence += 0.15（上限 1.0），HitCount++，LastUsedAt=now。
        /// </summary>
        public async Task<TData<bool>> StrengthenAsync(long id)
        {
            var obj = new TData<bool>();
            obj.Data = await _service.StrengthenAsync(id);
            obj.Tag = obj.Data ? 1 : 0;
            obj.Message = obj.Data ? "strengthened" : "not found";
            return obj;
        }

        /// <summary>
        /// 执行失败后降级能力。
        /// Confidence -= 0.3，若 &lt; 0.3 → Status=stale。
        /// </summary>
        public async Task<TData<bool>> DegradeAsync(long id)
        {
            var obj = new TData<bool>();
            obj.Data = await _service.DegradeAsync(id);
            obj.Tag = obj.Data ? 1 : 0;
            obj.Message = obj.Data ? "degraded" : "not found";
            return obj;
        }

        /// <summary>
        /// Delete a fast-path capability after failure (closed-loop delete).
        /// Unlike DegradeAsync (confidence -=0.3, disable at <0.3), this immediately
        /// soft-deletes the record. Next fast-path query misses → LLM routing → on
        /// success UpsertAsync re-sediments → fast-path can hit again.
        /// Closed loop: delete → LLM → re-sediment → re-hit.
        /// </summary>
        public async Task<TData<bool>> DeleteAsync(long id)
        {
            var obj = new TData<bool>();
            obj.Data = await _service.DeleteAsync(id);
            obj.Tag = obj.Data ? 1 : 0;
            obj.Message = obj.Data ? "deleted" : "not found";
            return obj;
        }

        /// <summary>
        /// P-Fix-Lazy-Invalidation (Task 4): Migrate the TemplateHash of an existing
        /// capability record to the current MCP-side hash after a successful lazy
        /// execution (cached script ran successfully despite hash mismatch).
        ///
        /// Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md
        ///       MODIFIED Requirement: FastPath 缓存失效策略
        ///
        /// Called by OrchestratorStepExecutor after a FastPath hit with hash mismatch
        /// and the cached script executed successfully. Migrates the record's hash
        /// so subsequent queries match directly (no more lazy-invalidation needed).
        /// </summary>
        /// <param name="id">CapabilityLearnedEntity id</param>
        /// <param name="newHash">Current MCP-side template hash</param>
        public async Task<TData<bool>> UpdateTemplateHashAsync(long id, string newHash)
        {
            var obj = new TData<bool>();
            obj.Data = await _service.UpdateTemplateHashAsync(id, newHash);
            obj.Tag = obj.Data ? 1 : 0;
            obj.Message = obj.Data ? "migrated" : "not found";
            return obj;
        }

        #endregion

        #region 清理（AI 审查流程触发 — 禁用自动写入后清理脏数据）

        /// <summary>
        /// Batch soft-delete records by Source tag.
        /// Used to purge dirty auto-written records after disabling auto-write in
        /// sedimentation_service. Only AI-reviewed records should remain.
        /// </summary>
        public async Task<TData<int>> PurgeBySourceAsync(string source)
        {
            var obj = new TData<int>();
            if (string.IsNullOrEmpty(source))
            {
                obj.Tag = 0;
                obj.Message = "source cannot be empty";
                return obj;
            }
            obj.Data = await _service.PurgeBySourceAsync(source);
            obj.Tag = 1;
            obj.Message = $"purged {obj.Data} records with Source='{source}'";
            LogHelper.Info($"[CapabilityLearned-Purge] source='{source}' → {obj.Data} records soft-deleted");
            return obj;
        }

        #endregion
    }
}
