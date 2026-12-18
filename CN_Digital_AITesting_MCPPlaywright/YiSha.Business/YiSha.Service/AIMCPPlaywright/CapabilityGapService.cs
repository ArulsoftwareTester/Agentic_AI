using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：CapabilityGapDetector P2
    /// 日 期：2026-07-02
    /// 描 述：CapabilityGap 服务类 — MCP 上报 + 查询聚合。
    ///         Upsert 语义：同 (Project, Context, Action) 累加 OccurrenceCount。
    /// </summary>
    public class CapabilityGapService : RepositoryFactory
    {
        #region 写入（MCP fire-and-forget 上报）

        /// <summary>
        /// Upsert 一条缺口记录。
        /// P3-BuilderFailure: 聚合 key 扩展为 (Project, Context, Action, GapType, ErrorPattern)，
        /// 这样 NoBuilder 和 BuilderFailure 分开聚合，不同错误模式也分开。
        /// 同 key 已存在 → OccurrenceCount++、更新 LastSeen。
        /// 不存在 → 新增，OccurrenceCount=1，FirstSeen=LastSeen=now。
        /// </summary>
        public virtual async Task<bool> UpsertAsync(CapabilityGapEntity entity)
        {
            if (string.IsNullOrEmpty(entity.Project))
            {
                entity.Project = "unknown";
            }
            if (string.IsNullOrEmpty(entity.Status))
            {
                entity.Status = "open";
            }
            /* P3: GapType 默认 1 (NoBuilder)，ErrorPattern 为空时用空字符串匹配。
             * P2.1-AutoHealLoop: 显式 GapType=0 (AutoHealPattern) 必须保留，不能被强制改为 1。
             *   语义：负数（< 0，未设置）→ 默认 1；0 → 保留为 0（AutoHealPattern）。 */
            int gapType = entity.GapType < 0 ? 1 : entity.GapType;
            string errorPattern = entity.ErrorPattern ?? "";

            var exists = await this.BaseRepository()
                .FindEntity<CapabilityGapEntity>(x =>
                    x.Project == entity.Project
                    && x.Context == entity.Context
                    && x.Action == entity.Action
                    && x.GapType == gapType
                    && x.ErrorPattern == errorPattern
                    && x.BaseIsDelete == 0);
            if (exists != null)
            {
                // Upsert: 累加 count，更新 LastSeen
                exists.OccurrenceCount = exists.OccurrenceCount + 1;
                exists.LastSeen = DateTime.Now;
                if (!string.IsNullOrEmpty(entity.RunGuid))
                {
                    exists.RunGuid = entity.RunGuid;
                }
                if (!string.IsNullOrEmpty(entity.IntentSnippet))
                {
                    exists.IntentSnippet = entity.IntentSnippet;
                }
                if (!string.IsNullOrEmpty(entity.TargetType))
                {
                    exists.TargetType = entity.TargetType;
                }
                if (!string.IsNullOrEmpty(entity.RootCauseCode))
                {
                    exists.RootCauseCode = entity.RootCauseCode;
                }
                /* P8-DiagRich: 诊断字段仅在传入新值时覆盖，保留已有快照。
                 * 原因：upsert 累加 count 时，可能本次没传 DOM 摘要（如非 BuilderFailure 路径），
                 *   不应清空历史诊断。 */
                if (!string.IsNullOrEmpty(entity.FailedScript))
                {
                    exists.FailedScript = entity.FailedScript;
                }
                if (!string.IsNullOrEmpty(entity.PageUrl))
                {
                    exists.PageUrl = entity.PageUrl;
                }
                if (!string.IsNullOrEmpty(entity.DomSummary))
                {
                    exists.DomSummary = entity.DomSummary;
                }
                // 重新打开（如果之前 resolved，新的出现重新打开）
                exists.Status = "open";
                await exists.Modify();
                await this.BaseRepository().Update<CapabilityGapEntity>(exists);
                return false; // updated
            }

            // 新增
            entity.GapType = gapType;
            entity.OccurrenceCount = 1;
            entity.FirstSeen = DateTime.Now;
            entity.LastSeen = DateTime.Now;
            await entity.Create();
            await this.BaseRepository().Insert<CapabilityGapEntity>(entity);
            return true; // inserted
        }

        /// <summary>
        /// P9-CascadeDetect: 仅插入一条级联失败记录，不参与 upsert 聚合（不累加 OccurrenceCount）。
        /// 用途：级联失败是"前序步骤假成功"导致的连锁失败，错误模式本身不是根因。
        /// 若 upsert 聚合会把无关失败也算入统计，污染 CapabilityGap 雷达图。
        /// 现仅插入独立记录，前端可按 IsCascadedFailure=true 过滤展示根因链路。
        /// </summary>
        public virtual async Task<bool> InsertAsync(CapabilityGapEntity entity)
        {
            if (string.IsNullOrEmpty(entity.Project))
            {
                entity.Project = "unknown";
            }
            if (string.IsNullOrEmpty(entity.Status))
            {
                entity.Status = "open";
            }
            /* 级联失败记录 OccurrenceCount=1，不参与聚合统计 */
            entity.OccurrenceCount = 1;
            entity.FirstSeen = DateTime.Now;
            entity.LastSeen = DateTime.Now;
            await entity.Create();
            await this.BaseRepository().Insert<CapabilityGapEntity>(entity);
            return true;
        }

        #endregion

        #region 读取（前端查询）

        /// <summary>
        /// 获取缺口列表（可按 Project / Status 过滤）。
        /// </summary>
        public virtual async Task<List<CapabilityGapEntity>> GetListAsync(string project = null, string status = null)
        {
            var expression = LinqExtensions.True<CapabilityGapEntity>();
            expression = expression.And(x => x.BaseIsDelete == 0);
            if (!string.IsNullOrEmpty(project))
            {
                expression = expression.And(x => x.Project == project);
            }
            if (!string.IsNullOrEmpty(status))
            {
                expression = expression.And(x => x.Status == status);
            }

            var list = await this.BaseRepository().FindList(expression);
            return list.OrderByDescending(x => x.LastSeen ?? DateTime.MinValue).ToList();
        }

        /// <summary>
        /// 获取聚合摘要（按 Project + Context + Action 分组）。
        /// </summary>
        public async Task<List<CapabilityGapEntity>> GetSummaryAsync(string project = null)
        {
            var list = await GetListAsync(project, "open");
            return list
                .OrderByDescending(x => x.OccurrenceCount)
                .ThenByDescending(x => x.LastSeen ?? DateTime.MinValue)
                .ToList();
        }

        /// <summary>获取单条</summary>
        public async Task<CapabilityGapEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<CapabilityGapEntity>(id);
        }

        /// <summary>
        /// P-ResolvedTracking: 获取指定 runGuid resolve 的所有 gap。
        /// 用于前端"本次 Resolved Items"展示。
        /// </summary>
        /// <param name="project">项目名（可选）</param>
        /// <param name="runGuid">runGuid（必填）</param>
        public virtual async Task<List<CapabilityGapEntity>> GetResolvedInRunAsync(
            string project, string runGuid)
        {
            var expression = LinqExtensions.True<CapabilityGapEntity>();
            expression = expression.And(x => x.BaseIsDelete == 0);
            expression = expression.And(x => x.Status == "resolved");
            expression = expression.And(x => x.ResolvedRunGuid == runGuid);
            if (!string.IsNullOrEmpty(project))
                expression = expression.And(x => x.Project == project);

            var list = await this.BaseRepository().FindList(expression);
            return list.OrderByDescending(x => x.ResolvedAt ?? DateTime.MinValue).ToList();
        }

        /// <summary>
        /// P-ResolvedTracking: 获取指定项目所有 resolved 的 gap（不限制 runGuid）。
        /// 用于前端"全部 Resolved Items"展示。
        /// </summary>
        public virtual async Task<List<CapabilityGapEntity>> GetAllResolvedAsync(string project)
        {
            var expression = LinqExtensions.True<CapabilityGapEntity>();
            expression = expression.And(x => x.BaseIsDelete == 0);
            expression = expression.And(x => x.Status == "resolved");
            if (!string.IsNullOrEmpty(project))
                expression = expression.And(x => x.Project == project);

            var list = await this.BaseRepository().FindList(expression);
            return list.OrderByDescending(x => x.ResolvedAt ?? DateTime.MinValue).ToList();
        }

        /// <summary>
        /// P1: 获取供 LLM prompt 注入的历史 Gap 教训。
        ///
        /// 查询规则：
        /// - 按 Project 匹配（必填）
        /// - 可选 Context（同上下文优先）
        /// - 可选 ErrorPattern（同错误模式优先）
        /// - 仅返回 open 状态、GapType=2 (BuilderFailure) 或 GapType=0 (AutoHealPattern) 的记录
        /// - 按 OccurrenceCount 降序、LastSeen 降序排序
        /// - 限制 topN 条
        /// </summary>
        /// <param name="project">项目标识（必填，为空返回空列表）</param>
        /// <param name="context">执行上下文（可选，用于精确匹配）</param>
        /// <param name="errorPattern">错误模式签名（可选，用于精确匹配）</param>
        /// <param name="topN">返回最大条数，默认 3</param>
        public virtual async Task<List<CapabilityGapEntity>> GetForPromptAsync(
            string project, string context = null, string errorPattern = null, int topN = 3)
        {
            if (string.IsNullOrEmpty(project))
                return new List<CapabilityGapEntity>();

            var expression = LinqExtensions.True<CapabilityGapEntity>();
            expression = expression.And(x => x.BaseIsDelete == 0);
            expression = expression.And(x => x.Status == "open");
            expression = expression.And(x => x.Project == project);
            /* GapType=2 (BuilderFailure) 或 GapType=0 (AutoHealPattern) 才有"教训价值"，
             * GapType=1 (NoBuilder) 是缺实现，不是失败教训，不注入 prompt */
            expression = expression.And(x => x.GapType == 2 || x.GapType == 0);
            if (!string.IsNullOrEmpty(context))
                expression = expression.And(x => x.Context == context);
            if (!string.IsNullOrEmpty(errorPattern))
                expression = expression.And(x => x.ErrorPattern == errorPattern);

            var list = await this.BaseRepository().FindList(expression);
            return list
                .OrderByDescending(x => x.OccurrenceCount)
                .ThenByDescending(x => x.LastSeen ?? DateTime.MinValue)
                .Take(topN)
                .ToList();
        }

        #endregion

        #region 更新

        /// <summary>
        /// 标记为已解决。
        /// P-ResolvedTracking: 记录 resolvedBy (auto/manual/ai) + resolvedRunGuid。
        /// </summary>
        /// <param name="id">gap id</param>
        /// <param name="resolvedBy">"auto" / "manual" / "ai"</param>
        /// <param name="resolvedRunGuid">触发 resolve 的 runGuid（auto=成功 run, manual/ai=当前 run 或 null）</param>
        public async Task<bool> ResolveAsync(long id, string resolvedBy = "manual", string resolvedRunGuid = null)
        {
            var entity = await this.BaseRepository().FindEntity<CapabilityGapEntity>(id);
            if (entity == null) return false;
            entity.Status = "resolved";
            entity.ResolvedBy = resolvedBy;
            entity.ResolvedAt = DateTime.Now;
            entity.ResolvedRunGuid = resolvedRunGuid;
            await entity.Modify();
            await this.BaseRepository().Update<CapabilityGapEntity>(entity);
            return true;
        }

        /// <summary>
        /// P1a-BatchResolve: 批量标记为已解决。
        /// 按 (Project, Context, Action, ErrorPattern, GapType) 匹配所有 open 记录，全部置为 resolved。
        /// 用于"修复 builder 后一键清理相关缺口"场景，避免逐条手点。
        /// P-ResolvedTracking: 记录 resolvedBy + resolvedRunGuid。
        /// </summary>
        /// <param name="project">项目标识（可选，为空则不限）</param>
        /// <param name="context">执行上下文（可选）</param>
        /// <param name="action">LLM action（可选）</param>
        /// <param name="errorPattern">错误模式签名（可选，支持精确匹配）</param>
        /// <param name="gapType">缺口类型（可选：0=不限, 1=NoBuilder, 2=BuilderFailure）</param>
        /// <param name="resolvedBy">"auto" / "manual" / "ai"</param>
        /// <param name="resolvedRunGuid">触发 resolve 的 runGuid</param>
        /// <returns>受影响行数</returns>
        public virtual async Task<int> ResolveBatchAsync(string project = null, string context = null,
            string action = null, string errorPattern = null, int gapType = 0,
            string resolvedBy = "manual", string resolvedRunGuid = null)
        {
            var expression = LinqExtensions.True<CapabilityGapEntity>();
            expression = expression.And(x => x.BaseIsDelete == 0);
            expression = expression.And(x => x.Status == "open");
            if (!string.IsNullOrEmpty(project))
                expression = expression.And(x => x.Project == project);
            if (!string.IsNullOrEmpty(context))
                expression = expression.And(x => x.Context == context);
            if (!string.IsNullOrEmpty(action))
                expression = expression.And(x => x.Action == action);
            if (!string.IsNullOrEmpty(errorPattern))
                expression = expression.And(x => x.ErrorPattern == errorPattern);
            if (gapType > 0)
                expression = expression.And(x => x.GapType == gapType);

            var list = await this.BaseRepository().FindList(expression);
            int affected = 0;
            foreach (var entity in list)
            {
                entity.Status = "resolved";
                entity.ResolvedBy = resolvedBy;
                entity.ResolvedAt = DateTime.Now;
                entity.ResolvedRunGuid = resolvedRunGuid;
                await entity.Modify();
                await this.BaseRepository().Update<CapabilityGapEntity>(entity);
                affected++;
            }
            return affected;
        }

        /// <summary>重新打开</summary>
        public async Task<bool> ReopenAsync(long id)
        {
            var entity = await this.BaseRepository().FindEntity<CapabilityGapEntity>(id);
            if (entity == null) return false;
            entity.Status = "open";
            await entity.Modify();
            await this.BaseRepository().Update<CapabilityGapEntity>(entity);
            return true;
        }

        #endregion
    }
}
