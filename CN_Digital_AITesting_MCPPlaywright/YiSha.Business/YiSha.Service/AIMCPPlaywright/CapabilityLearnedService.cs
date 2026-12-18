using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Newtonsoft.Json.Linq;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：StepwiseSedimentation Task 1
    /// 日 期：2026-07-08
    /// 描 述：CapabilityLearned 服务类 — 录制时写入 + 执行时 fast-path 查询 + Confidence 调整。
    ///         Upsert 语义（防线 3）：同 (Project, Context, Action, TargetType, SelectorHash) 已存在 →
    ///         OccurrenceCount++ + LastUsedAt 更新，不重复插入。
    /// Spec: stepwise-sedimentation/spec.md §3.1 / §7.3
    /// </summary>
    public class CapabilityLearnedService : RepositoryFactory
    {
        /// <summary>录制初始置信度</summary>
        private const decimal InitialConfidence = 0.7m;
        /// <summary>执行成功后单次强化增量</summary>
        private const decimal StrengthenStep = 0.15m;
        /// <summary>置信度上限</summary>
        private const decimal MaxConfidence = 1.0m;
        /// <summary>执行失败后单次降级量</summary>
        private const decimal DegradeStep = 0.3m;
        /// <summary>stale 阈值：低于此值标记为 stale</summary>
        private const decimal StaleThreshold = 0.3m;

        #region 写入（录制时沉淀）

        /// <summary>
        /// Upsert 一条能力沉淀记录（防线 3：重复写入防护）。
        /// 唯一键：Project + Context + Action + TargetType + SelectorHash
        /// 已存在 → OccurrenceCount++ + LastUsedAt 更新 + 诊断字段覆盖（仅传入新值时）。
        /// 不存在 → 新增，Confidence=0.7（录制初始），Source=recording，HitCount=0。
        /// Spec: stepwise-sedimentation/spec.md §7.3 防线 3
        /// </summary>
        /// <returns>true=inserted, false=updated(已存在)</returns>
        public virtual async Task<bool> UpsertAsync(CapabilityLearnedEntity entity)
        {
            if (string.IsNullOrEmpty(entity.Project))
            {
                entity.Project = "unknown";
            }
            if (string.IsNullOrEmpty(entity.Status))
            {
                entity.Status = "active";
            }
            if (string.IsNullOrEmpty(entity.Source))
            {
                entity.Source = "recording";
            }
            if (entity.Confidence <= 0)
            {
                entity.Confidence = InitialConfidence;
            }
            /* SelectorHash 为空时按空字符串匹配，保证唯一键一致性 */
            string selectorHash = entity.SelectorHash ?? "";

            /* 防线 3：写入前先按唯一键查询，避免重复插入 */
            var exists = await this.BaseRepository()
                .FindEntity<CapabilityLearnedEntity>(x =>
                    x.Project == entity.Project
                    && x.Context == entity.Context
                    && x.Action == entity.Action
                    && x.TargetType == (entity.TargetType ?? "")
                    && x.SelectorHash == selectorHash
                    && x.BaseIsDelete == 0);
            if (exists != null)
            {
                /* 已存在：累加 OccurrenceCount + 更新 LastUsedAt（录制也算一次使用） */
                exists.OccurrenceCount = exists.OccurrenceCount + 1;
                exists.LastUsedAt = DateTime.Now;
                /* 诊断字段仅在传入新值时覆盖，保留已有快照（与 CapabilityGap Upsert 一致） */
                if (!string.IsNullOrEmpty(entity.Selector))
                {
                    exists.Selector = entity.Selector;
                }
                if (!string.IsNullOrEmpty(entity.IntentHintJson))
                {
                    exists.IntentHintJson = entity.IntentHintJson;
                }
                if (!string.IsNullOrEmpty(entity.ElementFeatures))
                {
                    exists.ElementFeatures = entity.ElementFeatures;
                }
                if (!string.IsNullOrEmpty(entity.TemplateSnippet))
                {
                    exists.TemplateSnippet = entity.TemplateSnippet;
                }
                /* P5 (v6 Spec): refresh TemplateHash on every recording write so
                 * the record stays bound to the current template version. Without
                 * this, a stale-hash record could keep getting hits (and strengthened)
                 * after a template change, defeating the stale-cache detection.
                 * Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354) */
                if (!string.IsNullOrEmpty(entity.TemplateHash))
                {
                    exists.TemplateHash = entity.TemplateHash;
                }
                /* 重新激活（如果之前 stale，新的录制重新标记 active） */
                exists.Status = "active";
                await exists.Modify();
                await this.BaseRepository().Update<CapabilityLearnedEntity>(exists);
                return false; // updated
            }

            /* 新增 */
            entity.SelectorHash = selectorHash;
            entity.OccurrenceCount = 1;
            entity.HitCount = 0;
            entity.LastUsedAt = DateTime.Now;
            await entity.Create();
            await this.BaseRepository().Insert<CapabilityLearnedEntity>(entity);
            return true; // inserted
        }

        /// <summary>
        /// C1-Fix: Upsert a verified_run intent_hint record.
        /// Dedup key: Project + Context + Action + TargetType (regardless of SelectorHash).
        /// If an existing record (any source) is found → upgrade it to verified_run with the
        /// higher-quality IntentHintJson. If none → insert a new verified_run record.
        /// Spec: recording-human-in-the-loop/spec.md §10.1 断点 C1
        ///
        /// P5 (v6 Spec): <paramref name="templateHash"/> is stored on insert and refreshed
        /// on update. This binds the record to the current template version, so subsequent
        /// FastPath queries (which filter by TemplateHash) match correctly.
        /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354)
        /// </summary>
        /// <param name="project">Normalized project key (e.g. "flow")</param>
        /// <param name="context">Execution context (e.g. "form")</param>
        /// <param name="action">Action type (e.g. "click")</param>
        /// <param name="targetType">Target element type (e.g. "button")</param>
        /// <param name="intentHintJson">Serialized IntentHint JSON (human-reviewed → LLM → execution-verified)</param>
        /// <param name="templateHash">
        /// Current MCP-side template hash (optional). Stored on insert, refreshed on update.
        /// Pass null only if the caller has no MCP connectivity (legacy path); the record will
        /// match as a wildcard in FastPath queries until next successful re-sediment.
        /// </param>
        /// <returns>true=inserted, false=updated(existing record upgraded)</returns>
        public virtual async Task<bool> UpsertVerifiedRunAsync(
            string project, string context, string action,
            string targetType, string intentHintJson, string templateHash = null)
        {
            if (string.IsNullOrEmpty(project)) project = "unknown";
            if (string.IsNullOrEmpty(context)) context = "page";
            string normalizedTargetType = targetType ?? "";

            /* P-Fix-SedimentLabelGate: 提取传入 intentHintJson 的 label，用于五元组匹配。
             * 根因：4-tuple (Project, Context, Action, TargetType) 不含 Label，同一四元组下
             * 不同 Label 的元素（如 "Project Name" 和 "Due Date" 都是 form/fill/input）会
             * 互相覆盖，导致缓存污染——sediment Due Date 的 fill cap 覆盖了 Project Name 的。
             * 修复：写入时按 Label 二次过滤，镜像 FastPath label gate 语义。
             * Evidence: runGuid=6ba58638 Step5 — sediment fill/Due Date 时 update 了
             *   fill/Project Name 的 cap（Id=999343396508147712），Due Date 的 fill cap
             *   从未入库，导致 Run From Start 时 FastPath 命中 click cap 而非 fill cap。*/
            string incomingLabel = ExtractLabelFromIntentHint(intentHintJson);

            /* Query existing by 4-tuple key (any source, any selectorHash) */
            var expression = LinqExtensions.True<CapabilityLearnedEntity>();
            expression = expression.And(x => x.BaseIsDelete == 0);
            expression = expression.And(x => x.Project == project);
            expression = expression.And(x => x.Context == context);
            expression = expression.And(x => x.Action == action);
            expression = expression.And(x => x.TargetType == normalizedTargetType);

            var list = await this.BaseRepository().FindList(expression);
            /* P-Fix-SedimentLabelGate: 按 Label 二次过滤，避免不同 Label 的 cap 互相覆盖。
             * 匹配规则（镜像 FastPath label gate 语义）：
             *   - 双方都有 label：必须匹配（不区分大小写 + Trimmed）
             *   - 一方有 label 另一方没有：不匹配（不同元素）
             *   - 双方都没有 label：匹配（如 navigate 等无目标元素操作） */
            var existing = list
                .Where(x => LabelMatches(ExtractLabelFromIntentHint(x.IntentHintJson), incomingLabel))
                .OrderBy(x => x.Source == "verified_run" ? 0 : 1)
                .ThenByDescending(x => x.Confidence)
                .FirstOrDefault();

            if (existing != null)
            {
                /* Upgrade existing record with verified intent_hint (higher quality) */
                existing.IntentHintJson = intentHintJson;
                existing.Source = "verified_run";
                /* Keep confidence if already >= 0.7, otherwise raise to 0.7 */
                if (existing.Confidence < InitialConfidence)
                {
                    existing.Confidence = InitialConfidence;
                }
                /* P5 (v6 Spec): refresh TemplateHash on every verified_run upsert so
                 * the record stays bound to the current template version. This is the
                 * primary re-sediment path: every successful LLM execution re-stamps
                 * the hash, ensuring stale-cache detection remains effective. */
                if (!string.IsNullOrEmpty(templateHash))
                {
                    existing.TemplateHash = templateHash;
                }
                existing.Status = "active";
                existing.LastUsedAt = DateTime.Now;
                await existing.Modify();
                await this.BaseRepository().Update<CapabilityLearnedEntity>(existing);
                return false; // updated
            }

            /* Insert new verified_run record (LLM path has no fixed selector) */
            var entity = new CapabilityLearnedEntity
            {
                Project = project,
                Context = context,
                Action = action,
                TargetType = normalizedTargetType,
                Selector = "",
                SelectorHash = "",
                IntentHintJson = intentHintJson,
                Confidence = InitialConfidence,
                Source = "verified_run",
                HitCount = 0,
                OccurrenceCount = 1,
                Status = "active",
                /* P5 (v6 Spec): stamp the current template hash on insert. */
                TemplateHash = templateHash ?? "",
                LastUsedAt = DateTime.Now
            };
            await entity.Create();
            await this.BaseRepository().Insert<CapabilityLearnedEntity>(entity);
            return true; // inserted
        }

        /// <summary>
        /// P-Fix-SedimentLabelGate: 从 IntentHintJson 提取 label 字段（兼容 camelCase/PascalCase）。
        /// </summary>
        private static string ExtractLabelFromIntentHint(string json)
        {
            if (string.IsNullOrWhiteSpace(json)) return "";
            try
            {
                var jo = JObject.Parse(json);
                return (jo["label"] ?? jo["Label"])?.Value<string>()?.Trim() ?? "";
            }
            catch { return ""; }
        }

        /// <summary>
        /// P-Fix-SedimentLabelGate: Label 双向严格匹配（镜像 FastPath label gate 语义）。
        /// </summary>
        private static bool LabelMatches(string cachedLabel, string incomingLabel)
        {
            bool cachedHas = !string.IsNullOrEmpty(cachedLabel);
            bool incomingHas = !string.IsNullOrEmpty(incomingLabel);
            if (cachedHas && incomingHas)
                return string.Equals(cachedLabel, incomingLabel, StringComparison.OrdinalIgnoreCase);
            if (cachedHas != incomingHas)
                return false;
            return true; // 双方都没有 label
        }

        #endregion

        #region 读取（执行时 fast-path 查询）

        /// <summary>
        /// 查询能力沉淀记录（双模式）。
        /// 模式 1（精确查重，录制侧 write_learned 用）：传入 selectorHash + targetType → 按唯一键精确匹配。
        /// 模式 2（候选查询，执行侧 fast-path 用）：不传 selectorHash → 按 (Project, Context, Action) 查 topN 条。
        /// Spec: stepwise-sedimentation/spec.md §5 / §7.3
        ///
        /// P5 (v6 Spec): TemplateHash stale-cache detection.
        /// In candidate mode (FastPath), when <paramref name="templateHash"/> is provided,
        /// records are filtered by TemplateHash match semantics:
        ///   - stored.TemplateHash == templateHash → match (same template version)
        ///   - stored.TemplateHash == "" or null → wildcard match (pre-P5 records or
        ///     freshly migrated; they hit once then get re-sedimented with new hash
        ///     on next successful execution via UpsertVerifiedRunAsync)
        ///   - stored.TemplateHash != templateHash → MISS (template changed → skip)
        ///
        /// In precise dedup mode (selectorHash provided), TemplateHash filter is NOT applied.
        /// Rationale: recording-side dedup must find existing records regardless of template
        /// version (otherwise we'd insert duplicates instead of updating the existing record).
        /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354)
        /// </summary>
        /// <param name="project">项目标识（必填）</param>
        /// <param name="context">执行上下文（可选）</param>
        /// <param name="action">操作类型（可选）</param>
        /// <param name="targetType">目标类型（可选，精确查重时传入）</param>
        /// <param name="selectorHash">选择器哈希（可选，传入时切换为精确查重模式）</param>
        /// <param name="topN">候选查询返回最大条数，默认 5</param>
        /// <param name="templateHash">
        /// 当前 MCP 端 template hash（可选，仅 candidate 模式生效）。
        /// 传入时启用 stale-cache 检测：stored hash 不匹配的记录会被过滤掉。
        /// 不传（null）则不启用 hash 过滤（向后兼容旧调用方）。
        /// </param>
        public virtual async Task<List<CapabilityLearnedEntity>> QueryAsync(
            string project, string context = null, string action = null,
            string targetType = null, string selectorHash = null, int topN = 5,
            string templateHash = null)
        {
            if (string.IsNullOrEmpty(project))
                return new List<CapabilityLearnedEntity>();

            var expression = LinqExtensions.True<CapabilityLearnedEntity>();
            expression = expression.And(x => x.BaseIsDelete == 0);
            expression = expression.And(x => x.Project == project);
            expression = expression.And(x => x.Status == "active");
            if (!string.IsNullOrEmpty(context))
                expression = expression.And(x => x.Context == context);
            if (!string.IsNullOrEmpty(action))
                expression = expression.And(x => x.Action == action);
            /* P-Fix-FastPath: filter by targetType in BOTH modes (candidate + precise).
             * Previously targetType was only filtered in precise dedup mode (when
             * selectorHash was provided). Candidate mode (fast-path) did not filter
             * by targetType, causing click:button records to be returned for click:link
             * steps. Now both modes filter by targetType when it's provided. */
            if (!string.IsNullOrEmpty(targetType))
                expression = expression.And(x => x.TargetType == targetType);
            /* Precise dedup mode: when selectorHash is provided, also match exact
               selectorHash (used by write_learned for防线 3 dedup check). */
            if (!string.IsNullOrEmpty(selectorHash))
            {
                expression = expression.And(x => x.SelectorHash == selectorHash);
            }
            /* P5 (v6 Spec): TemplateHash stale-cache filter — only in candidate mode.
             * Match semantics: stored hash == current hash OR stored hash is empty/null
             * (wildcard for pre-P5 records that haven't been re-sedimented yet).
             * Skipped in precise dedup mode so recording-side dedup can still find
             * existing records regardless of template version. */
            if (string.IsNullOrEmpty(selectorHash) && !string.IsNullOrEmpty(templateHash))
            {
                expression = expression.And(x =>
                    x.TemplateHash == templateHash ||
                    x.TemplateHash == null ||
                    x.TemplateHash == "");
            }

            var list = await this.BaseRepository().FindList(expression);
            /* Precise mode returns all matches (expect 0 or 1); candidate
               mode returns topN sorted by source priority + Confidence + LastUsedAt. */
            if (!string.IsNullOrEmpty(selectorHash))
                return list.ToList();
            /* C1-Fix: prioritize verified_run (human-reviewed + execution-verified)
             * over recording (DOM-inferred) so fast-path prefers higher-quality
             * intent_hint when both exist for the same (Project, Context, Action, TargetType).
             * Spec: recording-human-in-the-loop/spec.md §10.1 */
            return list
                .OrderBy(x => x.Source == "verified_run" ? 0 : x.Source == "recording" ? 1 : 2)
                .ThenByDescending(x => x.Confidence)
                .ThenByDescending(x => x.LastUsedAt ?? DateTime.MinValue)
                .Take(topN)
                .ToList();
        }

        /// <summary>获取能力列表（可按 Project / Status 过滤，前端查看用）</summary>
        public virtual async Task<List<CapabilityLearnedEntity>> GetListAsync(string project = null, string status = null)
        {
            var expression = LinqExtensions.True<CapabilityLearnedEntity>();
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
            return list.OrderByDescending(x => x.LastUsedAt ?? DateTime.MinValue).ToList();
        }

        /// <summary>获取单条</summary>
        public async Task<CapabilityLearnedEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<CapabilityLearnedEntity>(id);
        }

        #endregion

        #region 更新（执行后 Confidence 调整）

        /// <summary>
        /// 执行成功后强化能力（Phase 2 消费侧）。
        /// Confidence += 0.15（上限 1.0），HitCount++，LastUsedAt=now。
        /// Spec: stepwise-sedimentation/spec.md §5 Scenario: 执行成功后强化能力
        /// </summary>
        /// <returns>true=成功, false=记录不存在</returns>
        public virtual async Task<bool> StrengthenAsync(long id)
        {
            var entity = await this.BaseRepository().FindEntity<CapabilityLearnedEntity>(id);
            if (entity == null) return false;

            /* Confidence 提升（上限 1.0） */
            entity.Confidence = Math.Min(entity.Confidence + StrengthenStep, MaxConfidence);
            entity.HitCount = entity.HitCount + 1;
            entity.LastUsedAt = DateTime.Now;
            /* 强化后确保 active */
            entity.Status = "active";
            await entity.Modify();
            await this.BaseRepository().Update<CapabilityLearnedEntity>(entity);
            return true;
        }

        /// <summary>
        /// 执行失败后降级能力（Phase 2 消费侧）。
        /// Confidence -= 0.3，若 &lt; 0.3 → Status=stale（不再用于 fast-path）。
        /// Spec: stepwise-sedimentation/spec.md §5 Scenario: 执行失败后降级能力
        /// </summary>
        /// <returns>true=成功, false=记录不存在</returns>
        public virtual async Task<bool> DegradeAsync(long id)
        {
            var entity = await this.BaseRepository().FindEntity<CapabilityLearnedEntity>(id);
            if (entity == null) return false;

            /* Confidence 降级 */
            entity.Confidence = entity.Confidence - DegradeStep;
            /* 低于阈值标记 stale，不再用于 fast-path */
            if (entity.Confidence < StaleThreshold)
            {
                entity.Status = "stale";
            }
            await entity.Modify();
            await this.BaseRepository().Update<CapabilityLearnedEntity>(entity);
            return true;
        }

        /// <summary>
        /// Hard-remove a capability after fast-path failure (closed-loop delete).
        /// Unlike DegradeAsync (which lowers confidence by 0.3 and only disables at
        /// &lt;0.3), DeleteAsync immediately soft-deletes the record. Next fast-path
        /// query (BaseIsDelete == 0 filter) will MISS → falls through to LLM routing.
        /// On LLM success, UpsertAsync creates a fresh record → fast-path can hit
        /// again. This forms the closed loop: delete → LLM → re-sediment → re-hit.
        /// </summary>
        /// <returns>true=deleted, false=not found</returns>
        public virtual async Task<bool> DeleteAsync(long id)
        {
            var entity = await this.BaseRepository().FindEntity<CapabilityLearnedEntity>(id);
            if (entity == null) return false;
            await this.BaseRepository().Delete<CapabilityLearnedEntity>(entity);
            return true;
        }

        /// <summary>
        /// P-Fix-Lazy-Invalidation (Task 4): Migrate the TemplateHash of an existing
        /// capability record to the current MCP-side hash after a successful lazy
        /// execution (cached script still ran successfully despite hash mismatch).
        ///
        /// Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md
        ///       MODIFIED Requirement: FastPath 缓存失效策略
        ///
        /// Old behavior: template_hash mismatch at query time → records filtered out
        /// → fallback to LLM → 429 avalanche under parallel case load.
        /// New behavior: query returns all candidates; on hash mismatch the cached
        /// script is still attempted (try-execute). On success, this method migrates
        /// the record's hash to the current hash so subsequent queries match directly.
        /// On failure, the closed-loop DeleteAsync already handles removal.
        /// </summary>
        /// <param name="id">CapabilityLearnedEntity id</param>
        /// <param name="newHash">Current MCP-side template hash (non-empty)</param>
        /// <returns>true=migrated, false=not found</returns>
        public virtual async Task<bool> UpdateTemplateHashAsync(long id, string newHash)
        {
            var entity = await this.BaseRepository().FindEntity<CapabilityLearnedEntity>(id);
            if (entity == null) return false;
            /* Only persist when newHash differs from the stored hash to avoid
             * unnecessary write traffic when wildcard (empty) record is re-sedimented. */
            if (string.Equals(entity.TemplateHash ?? "", newHash ?? "", StringComparison.Ordinal))
                return true;
            entity.TemplateHash = newHash ?? "";
            await entity.Modify();
            await this.BaseRepository().Update<CapabilityLearnedEntity>(entity);
            return true;
        }

        #endregion

        #region 清理（AI 审查流程触发）

        /// <summary>
        /// Batch soft-delete records by Source.
        /// Used to purge dirty auto-written records (e.g. Source="recording") after
        /// disabling auto-write in sedimentation_service. AI review path will write
        /// clean, validated records separately.
        /// </summary>
        /// <param name="source">Source tag to purge (e.g. "recording")</param>
        /// <returns>Number of records soft-deleted</returns>
        public virtual async Task<int> PurgeBySourceAsync(string source)
        {
            if (string.IsNullOrEmpty(source)) return 0;
            var expression = LinqExtensions.True<CapabilityLearnedEntity>();
            expression = expression.And(x => x.BaseIsDelete == 0);
            expression = expression.And(x => x.Source == source);
            var list = await this.BaseRepository().FindList(expression);
            var entities = list.ToList();
            int count = 0;
            foreach (var entity in entities)
            {
                await this.BaseRepository().Delete<CapabilityLearnedEntity>(entity);
                count++;
            }
            return count;
        }

        #endregion
    }
}
