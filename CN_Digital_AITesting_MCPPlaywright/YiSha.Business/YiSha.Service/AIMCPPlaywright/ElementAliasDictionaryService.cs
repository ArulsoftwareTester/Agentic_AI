using System;
using System.Collections.Generic;
using System.Data.Common;
using System.Linq;
using System.Linq.Expressions;
using System.Threading.Tasks;
using Microsoft.Data.SqlClient;
using Newtonsoft.Json;
using YiSha.Data;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：auto-healing
    /// 日 期：2026-06-23
    /// 描 述：ElementAliasDictionary 服务类 — 元素别名字典的 CRUD + Smart Match + 自动学习
    /// </summary>
    public class ElementAliasDictionaryService : RepositoryFactory
    {
        #region 获取数据

        public async Task<List<ElementAliasDictionaryEntity>> GetList(ElementAliasDictionaryListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<ElementAliasDictionaryEntity>> GetPageList(ElementAliasDictionaryListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<ElementAliasDictionaryEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<ElementAliasDictionaryEntity>(id);
        }

        /// <summary>
        /// 按 Alias + ProjectId + Context 查询单条记录（硬覆盖时使用）。
        /// Context 为空时匹配全局记录。
        /// </summary>
        public async Task<ElementAliasDictionaryEntity> QueryAsync(long projectId, string alias, string context = null)
        {
            if (string.IsNullOrEmpty(alias)) return null;

            var expression = LinqExtensions.True<ElementAliasDictionaryEntity>();
            expression = expression.And(x => x.ProjectId == projectId);
            expression = expression.And(x => x.Alias == alias);
            expression = expression.And(x => x.BaseIsDelete == 0);

            if (!string.IsNullOrEmpty(context))
            {
                // 优先匹配 Context 完全相等
                var ctxExpression = LinqExtensions.True<ElementAliasDictionaryEntity>();
                ctxExpression = ctxExpression.And(x => x.Context == context);
                var ctxList = await this.BaseRepository().FindList(expression.And(ctxExpression));
                var ctxEntity = ctxList.FirstOrDefault();
                if (ctxEntity != null) return ctxEntity;
            }

            // 兜底匹配 Context 为空的全局记录
            var globalExpression = expression.And(x => x.Context == null || x.Context == "");
            var globalList = await this.BaseRepository().FindList(globalExpression);
            var globalEntity = globalList.FirstOrDefault();
            if (globalEntity != null) return globalEntity;

            // P5-扩展: 单复数模糊匹配 fallback
            // 场景: 用户输入 "group" (单数), 库里是 "groups" (复数), 精确查不到
            // 规则: alias±"s" 再查, 优先 Context, 后全局
            return await QueryPluralFallbackAsync(projectId, alias, context);
        }

        /// <summary>
        /// P5-扩展: 单复数模糊匹配。
        /// 当精确 alias 查不到时, 尝试 alias±"s" 再查。
        /// 覆盖 group↔groups, user↔users 等常见单复数别名场景。
        /// 命中后走原置信度判断 (manual+success>=1 才硬覆盖), 低置信只 IncrementHitCount, 安全。
        /// </summary>
        private async Task<ElementAliasDictionaryEntity> QueryPluralFallbackAsync(long projectId, string alias, string context)
        {
            var candidates = new List<string>();
            // 单数→复数: group → groups
            if (!alias.EndsWith("s", StringComparison.OrdinalIgnoreCase))
                candidates.Add(alias + "s");
            // 复数→单数: groups → group
            if (alias.EndsWith("s", StringComparison.OrdinalIgnoreCase) && alias.Length > 1)
                candidates.Add(alias.Substring(0, alias.Length - 1));

            foreach (var candidate in candidates)
            {
                var expression = LinqExtensions.True<ElementAliasDictionaryEntity>();
                expression = expression.And(x => x.ProjectId == projectId);
                expression = expression.And(x => x.Alias == candidate);
                expression = expression.And(x => x.BaseIsDelete == 0);

                if (!string.IsNullOrEmpty(context))
                {
                    var ctxExpression = LinqExtensions.True<ElementAliasDictionaryEntity>();
                    ctxExpression = ctxExpression.And(x => x.Context == context);
                    var ctxList = await this.BaseRepository().FindList(expression.And(ctxExpression));
                    var ctxEntity = ctxList.FirstOrDefault();
                    if (ctxEntity != null) return ctxEntity;
                }

                var globalExpression = expression.And(x => x.Context == null || x.Context == "");
                var globalList = await this.BaseRepository().FindList(globalExpression);
                var globalEntity = globalList.FirstOrDefault();
                if (globalEntity != null) return globalEntity;
            }
            return null;
        }

        /// <summary>
        /// 增加命中计数（HitCount++）。
        /// </summary>
        public async Task IncrementHitCountAsync(long id)
        {
            string sql = "UPDATE [dbo].[ElementAliasDictionaryEntity] SET HitCount = HitCount + 1 WHERE Id = @Id";
            await this.BaseRepository().ExecuteBySql(sql, new[] { new SqlParameter("@Id", id) });
        }

        /// <summary>
        /// 增加成功/失败计数（执行结果回写）。
        /// </summary>
        public async Task UpdateResultCountAsync(long id, bool isSuccess)
        {
            string sql = isSuccess
                ? "UPDATE [dbo].[ElementAliasDictionaryEntity] SET SuccessCount = SuccessCount + 1 WHERE Id = @Id"
                : "UPDATE [dbo].[ElementAliasDictionaryEntity] SET FailureCount = FailureCount + 1 WHERE Id = @Id";
            await this.BaseRepository().ExecuteBySql(sql, new[] { new SqlParameter("@Id", id) });
        }

        #endregion

        #region 提交数据

        public async Task SaveForm(ElementAliasDictionaryEntity entity)
        {
            if (entity.Id.IsNullOrZero())
            {
                await entity.Create();
                await this.BaseRepository().Insert(entity);
            }
            else
            {
                await entity.Modify();
                await this.BaseRepository().Update(entity);
            }
        }

        public async Task DeleteForm(string ids)
        {
            long[] idArr = TextHelper.SplitToArray<long>(ids, ',');
            await this.BaseRepository().Delete<ElementAliasDictionaryEntity>(idArr);
        }

        /// <summary>
        /// 自动学习（P3）：仅当 failureType == "label_mismatch" 时才创建/更新记录。
        /// 已存在相同 Alias + ProjectId + Context 的记录时，更新 ActualLabel 和 DomSignature。
        ///
        /// P4.7-fix: dom_signature_only path must NOT write ActualLabel.
        ///   Structural learning (DomSignature) and label learning (ActualLabel) are separate concerns.
        ///   Writing ActualLabel=Alias when no real label was discovered creates misleading
        ///   "Alias == ActualLabel" records that make hard-override a no-op.
        ///   Fix: dom_signature_only only updates DomSignature column, leaves ActualLabel untouched.
        /// </summary>
        public async Task AutoLearnAsync(ElementAliasAutoLearnParam param)
        {
            // P5-扩展: navigate_timeout 时允许 ActualLabel 为空 (用 Alias 兜底, 创建低置信留痕记录)
            if (param == null || string.IsNullOrEmpty(param.Alias))
                return;

            // P3: 只在 label_mismatch 时学习，避免网络/超时等噪声
            // P4.7: 扩展接受 dom_signature_only — 仅更新 DomSignature 列（结构化相似度学习）
            // P5-扩展: 接受 navigate_timeout — navigate 超时留痕 (低置信, 待后续 actual_label 补充)
            if (!string.IsNullOrEmpty(param.FailureType)
                && param.FailureType != "label_mismatch"
                && param.FailureType != "dom_signature_only"
                && param.FailureType != "navigate_timeout")
                return;

            // P4.7-fix: dom_signature_only is structural-only learning.
            // It must NOT fabricate ActualLabel=Alias (creates fake "Alias == ActualLabel" records).
            bool isDomSignatureOnly = param.FailureType == "dom_signature_only";

            // P5-扩展: navigate_timeout 时 ActualLabel 可为空, 用 Alias 兜底
            string actualLabel = param.ActualLabel;
            if (string.IsNullOrEmpty(actualLabel))
            {
                if (param.FailureType == "navigate_timeout")
                    actualLabel = param.Alias;
                else if (!isDomSignatureOnly)
                    return;
                // dom_signature_only: allow null actualLabel, will skip ActualLabel update below
            }

            long projectId = param.ProjectId.ParseToLong();
            if (projectId == 0) return;

            var existing = await QueryAsync(projectId, param.Alias, param.Context);
            if (existing != null)
            {
                // P4.7-fix: dom_signature_only path only updates DomSignature, NOT ActualLabel.
                // This prevents "Alias == ActualLabel" fake records that make hard-override ineffective.
                if (!isDomSignatureOnly)
                {
                    existing.ActualLabel = actualLabel;
                }
                if (!string.IsNullOrEmpty(param.DomSignature))
                    existing.DomSignature = param.DomSignature;
                // P-Fix-ContainerAnchor: update container anchor if provided.
                if (!string.IsNullOrEmpty(param.ContainerAnchorJson))
                    existing.ContainerAnchorJson = param.ContainerAnchorJson;
                existing.Source = param.FailureType == "navigate_timeout" ? "auto_learn_navigate_fail"
                    : (isDomSignatureOnly ? "auto_learn_dom_sig" : "auto_learn");
                await existing.Modify();
                await this.BaseRepository().Update(existing);
            }
            else
            {
                // P4.7-fix: dom_signature_only path should NOT create a new record without ActualLabel.
                // A record with Alias == ActualLabel would make future hard-override a no-op.
                // Skip creation; wait for label_mismatch or navigate_timeout to create the record.
                if (isDomSignatureOnly)
                {
                    LogHelper.Info(
                        $"[EAD-AutoLearn] Skip create for dom_signature_only (Alias='{param.Alias}', " +
                        $"ProjectId={projectId}): no ActualLabel, waiting for label_mismatch to create record");
                    return;
                }

                // 新建：自动学习记录，IsManual=0，需后续多次验证才能硬覆盖
                var entity = new ElementAliasDictionaryEntity
                {
                    ProjectId = projectId,
                    Alias = param.Alias,
                    ActualLabel = actualLabel,
                    Context = param.Context ?? "",
                    DomSignature = param.DomSignature ?? "",
                    // P-Fix-ContainerAnchor: store container anchor from recording.
                    ContainerAnchorJson = param.ContainerAnchorJson ?? "",
                    HitCount = 0,
                    SuccessCount = 0,
                    FailureCount = 0,
                    IsManual = 0,
                    Source = param.FailureType == "navigate_timeout" ? "auto_learn_navigate_fail" : "auto_learn",
                    Remark = param.FailureType == "navigate_timeout"
                        ? $"Navigate-fail logged on {DateTime.Now:yyyy-MM-dd HH:mm} (awaiting actual_label)"
                        : $"Auto-learned on {DateTime.Now:yyyy-MM-dd HH:mm}"
                };
                await entity.Create();
                await this.BaseRepository().Insert(entity);
            }
        }

        #endregion

        #region Smart Match (P2.5 + P4)

        /// <summary>
        /// Smart Match：测试人员输入 alias，返回候选匹配列表。
        /// 优先级：精确 Alias 匹配 > ActualLabel 包含匹配 > DomSignature 结构化相似度匹配 (P4)。
        /// </summary>
        public async Task<List<ElementAliasDictionaryEntity>> SmartMatchAsync(ElementAliasSmartMatchParam param)
        {
            if (param == null || string.IsNullOrEmpty(param.Alias)) return new List<ElementAliasDictionaryEntity>();

            long projectId = param.ProjectId.ParseToLong();
            if (projectId == 0) return new List<ElementAliasDictionaryEntity>();

            var results = new List<ElementAliasDictionaryEntity>();

            // 1. 精确 Alias 匹配（大小写不敏感）
            var exactExpression = LinqExtensions.True<ElementAliasDictionaryEntity>();
            exactExpression = exactExpression.And(x => x.ProjectId == projectId);
            exactExpression = exactExpression.And(x => x.BaseIsDelete == 0);
            exactExpression = exactExpression.And(x => x.Alias.ToLower() == param.Alias.ToLower());
            if (!string.IsNullOrEmpty(param.Context))
            {
                exactExpression = exactExpression.And(x => x.Context == param.Context || x.Context == null || x.Context == "");
            }
            var exactList = await this.BaseRepository().FindList(exactExpression);
            results.AddRange(exactList);

            // 2. ActualLabel 包含匹配
            var labelExpression = LinqExtensions.True<ElementAliasDictionaryEntity>();
            labelExpression = labelExpression.And(x => x.ProjectId == projectId);
            labelExpression = labelExpression.And(x => x.BaseIsDelete == 0);
            labelExpression = labelExpression.And(x => x.ActualLabel.Contains(param.Alias));
            if (!string.IsNullOrEmpty(param.Context))
            {
                labelExpression = labelExpression.And(x => x.Context == param.Context || x.Context == null || x.Context == "");
            }
            var labelList = await this.BaseRepository().FindList(labelExpression);
            foreach (var item in labelList)
            {
                if (!results.Any(r => r.Id == item.Id))
                    results.Add(item);
            }

            // 3. P4: DomSignature 结构化相似度匹配
            if (param.IncludeDomSignature && !string.IsNullOrEmpty(param.DomSignature))
            {
                var allExpression = LinqExtensions.True<ElementAliasDictionaryEntity>();
                allExpression = allExpression.And(x => x.ProjectId == projectId);
                allExpression = allExpression.And(x => x.BaseIsDelete == 0);
                allExpression = allExpression.And(x => x.DomSignature != null && x.DomSignature != "");
                var allWithSig = await this.BaseRepository().FindList(allExpression);
                foreach (var item in allWithSig)
                {
                    if (results.Any(r => r.Id == item.Id)) continue;
                    double similarity = DomSignatureSimilarityCalculator.Calculate(param.DomSignature, item.DomSignature);
                    if (similarity >= 0.8)
                    {
                        results.Add(item);
                    }
                }
            }

            return results;
        }

        #endregion

        #region 私有方法

        private Expression<Func<ElementAliasDictionaryEntity, bool>> ListFilter(ElementAliasDictionaryListParam param)
        {
            var expression = LinqExtensions.True<ElementAliasDictionaryEntity>();
            if (param != null)
            {
                expression = expression.And(x => x.BaseIsDelete == 0);

                if (!string.IsNullOrEmpty(param.ProjectId))
                {
                    long pid = param.ProjectId.ParseToLong();
                    expression = expression.And(x => x.ProjectId == pid);
                }
                if (!string.IsNullOrEmpty(param.Alias))
                {
                    expression = expression.And(x => x.Alias.Contains(param.Alias));
                }
                if (!string.IsNullOrEmpty(param.ActualLabel))
                {
                    expression = expression.And(x => x.ActualLabel.Contains(param.ActualLabel));
                }
                if (!string.IsNullOrEmpty(param.Context))
                {
                    expression = expression.And(x => x.Context == param.Context);
                }
                if (!string.IsNullOrEmpty(param.Source))
                {
                    expression = expression.And(x => x.Source == param.Source);
                }
                if (param.IsManual.HasValue)
                {
                    expression = expression.And(x => x.IsManual == param.IsManual.Value);
                }
            }
            return expression;
        }

        #endregion
    }

    /// <summary>
    /// P4: DomSignature 结构化相似度计算器。
    /// 加权：role(0.4 精确) + classes(0.3 Jaccard) + aria_pattern(0.3 归一化模式)。
    /// 阈值 >= 0.8 认为匹配。
    /// </summary>
    public static class DomSignatureSimilarityCalculator
    {
        public static double Calculate(string sig1Json, string sig2Json)
        {
            if (string.IsNullOrEmpty(sig1Json) || string.IsNullOrEmpty(sig2Json)) return 0.0;

            try
            {
                var sig1 = JsonConvert.DeserializeObject<DomSignature>(sig1Json);
                var sig2 = JsonConvert.DeserializeObject<DomSignature>(sig2Json);
                if (sig1 == null || sig2 == null) return 0.0;

                // 1. role: 精确匹配得 0.4 分
                double roleScore = 0.0;
                if (!string.IsNullOrEmpty(sig1.Role) && !string.IsNullOrEmpty(sig2.Role)
                    && string.Equals(sig1.Role, sig2.Role, StringComparison.OrdinalIgnoreCase))
                {
                    roleScore = 0.4;
                }

                // 2. classes: Jaccard 相似度 × 0.3
                double classScore = 0.0;
                var classes1 = ParseClasses(sig1.Classes);
                var classes2 = ParseClasses(sig2.Classes);
                if (classes1.Count > 0 && classes2.Count > 0)
                {
                    var intersection = classes1.Intersect(classes2, StringComparer.OrdinalIgnoreCase).Count();
                    var union = classes1.Union(classes2, StringComparer.OrdinalIgnoreCase).Count();
                    if (union > 0)
                    {
                        classScore = ((double)intersection / union) * 0.3;
                    }
                }

                // 3. aria_pattern: 归一化模式匹配 × 0.3
                double ariaScore = 0.0;
                if (!string.IsNullOrEmpty(sig1.AriaPattern) && !string.IsNullOrEmpty(sig2.AriaPattern))
                {
                    string pattern1 = NormalizeAriaPattern(sig1.AriaPattern);
                    string pattern2 = NormalizeAriaPattern(sig2.AriaPattern);
                    if (pattern1 == pattern2)
                    {
                        ariaScore = 0.3;
                    }
                    else
                    {
                        // 部分匹配：共同 token 占比
                        var tokens1 = pattern1.Split(',').Where(s => !string.IsNullOrEmpty(s)).ToHashSet();
                        var tokens2 = pattern2.Split(',').Where(s => !string.IsNullOrEmpty(s)).ToHashSet();
                        if (tokens1.Count > 0 && tokens2.Count > 0)
                        {
                            var common = tokens1.Intersect(tokens2).Count();
                            var total = tokens1.Union(tokens2).Count();
                            ariaScore = ((double)common / total) * 0.3;
                        }
                    }
                }

                return roleScore + classScore + ariaScore;
            }
            catch
            {
                return 0.0;
            }
        }

        private static List<string> ParseClasses(string classes)
        {
            if (string.IsNullOrEmpty(classes)) return new List<string>();
            return classes.Split(new[] { ' ', ',' }, StringSplitOptions.RemoveEmptyEntries)
                          .Select(c => c.Trim())
                          .Where(c => !string.IsNullOrEmpty(c))
                          .ToList();
        }

        /// <summary>
        /// 归一化 aria_pattern：保留属性名，移除值（如 aria-controls="xxx" → aria-controls）。
        /// 这样同类型控件即使 id 不同也能匹配。
        /// </summary>
        private static string NormalizeAriaPattern(string ariaPattern)
        {
            if (string.IsNullOrEmpty(ariaPattern)) return "";
            // 移除 ="..." 部分，只保留属性名
            var tokens = ariaPattern.Split(new[] { ' ', ',' }, StringSplitOptions.RemoveEmptyEntries);
            var names = new List<string>();
            foreach (var token in tokens)
            {
                string name = token;
                int eqIdx = name.IndexOf('=');
                if (eqIdx > 0) name = name.Substring(0, eqIdx);
                if (!string.IsNullOrEmpty(name)) names.Add(name);
            }
            names.Sort(StringComparer.OrdinalIgnoreCase);
            return string.Join(",", names);
        }
    }

    /// <summary>
    /// DOM 签名结构（P4）：用于结构化相似度匹配。
    /// </summary>
    public class DomSignature
    {
        [JsonProperty("role")]
        public string Role { get; set; }

        [JsonProperty("classes")]
        public string Classes { get; set; }

        [JsonProperty("aria_pattern")]
        public string AriaPattern { get; set; }
    }
}
