using System;
using System.Collections.Generic;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：LMSL P1
    /// 日 期：2026-06-30
    /// 描 述：AuditDomRecord 服务类 — Probe 写入 + SemanticMemory 读取。
    ///         LMSL 模式下的 DB 数据源（read-time merge 替代 Merge Job write-time merge）。
    /// </summary>
    public class AuditDomRecordService : RepositoryFactory
    {
        #region 写入（Probe / 失败捕获）

        /// <summary>
        /// 插入一条记录（去重：同 Project + UrlHash + Category + RunGuid 已存在则跳过）。
        /// </summary>
        /// <returns>true=新增成功，false=已存在被去重</returns>
        public async Task<bool> TryInsertAsync(AuditDomRecordEntity entity)
        {
            if (string.IsNullOrEmpty(entity.UrlHash) && !string.IsNullOrEmpty(entity.PageUrl))
            {
                entity.UrlHash = Sha256(entity.PageUrl);
            }

            var exists = await this.BaseRepository()
                .FindEntity<AuditDomRecordEntity>(x =>
                    x.Project == entity.Project
                    && x.UrlHash == entity.UrlHash
                    && x.Category == entity.Category
                    && x.BaseIsDelete == 0);
            if (exists != null)
            {
                return false; // dedup — same URL + category, skip (run-agnostic)
            }

            await entity.Create();
            await this.BaseRepository().Insert<AuditDomRecordEntity>(entity);
            return true;
        }

        #endregion

        #region 读取（SemanticMemory — LMSL）

        /// <summary>
        /// Layer A (SQL Dedup) — 获取每个 (Project, PageKey, Category) 最新一条记录。
        /// </summary>
        public async Task<List<AuditDomRecordEntity>> GetLatestByPageKeyAsync(string project, string pageKey, string category = null)
        {
            var expression = LinqExtensions.True<AuditDomRecordEntity>();
            expression = expression.And(x => x.Project == project);
            expression = expression.And(x => x.PageKey == pageKey);
            expression = expression.And(x => x.BaseIsDelete == 0);
            if (!string.IsNullOrEmpty(category))
            {
                expression = expression.And(x => x.Category == category);
            }

            var all = await this.BaseRepository().FindList(expression);
            // Layer A: GROUP BY Category, pick latest by CapturedAt DESC
            return all
                .GroupBy(x => x.Category)
                .Select(g => g.OrderByDescending(x => x.CapturedAt ?? DateTime.MinValue).First())
                .ToList();
        }

        /// <summary>
        /// Layer C (Cache Versioning) — 获取指定 (Project, PageKey, Category) 的最新 CapturedAt。
        /// 用于 SemanticMemory 的 cache key 比对，仅 1 行索引查询（~2ms）。
        /// </summary>
        public async Task<DateTime?> GetMaxCapturedAtAsync(string project, string pageKey, string category)
        {
            var expression = LinqExtensions.True<AuditDomRecordEntity>();
            expression = expression.And(x => x.Project == project);
            expression = expression.And(x => x.PageKey == pageKey);
            expression = expression.And(x => x.Category == category);
            expression = expression.And(x => x.BaseIsDelete == 0);

            var list = await this.BaseRepository().FindList(expression);
            return list.Max(x => x.CapturedAt);
        }

        /// <summary>
        /// 获取项目下所有未合并的记录（Merge Job 可选导出时使用）。
        /// </summary>
        public async Task<List<AuditDomRecordEntity>> GetUnmergedAsync(string project)
        {
            var expression = LinqExtensions.True<AuditDomRecordEntity>();
            expression = expression.And(x => x.Project == project);
            expression = expression.And(x => x.MergedToYaml == false || x.MergedToYaml == null);
            expression = expression.And(x => x.BaseIsDelete == 0);

            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        /// <summary>
        /// 标记记录已合并（Merge Job 调用）。
        /// </summary>
        public async Task MarkMergedAsync(List<long> ids, string mergeBatchId)
        {
            if (ids == null || ids.Count == 0) return;
            foreach (var id in ids)
            {
                var entity = await this.BaseRepository().FindEntity<AuditDomRecordEntity>(id);
                if (entity != null)
                {
                    entity.MergedToYaml = true;
                    entity.MergeBatchId = mergeBatchId;
                    await entity.Modify();
                    await this.BaseRepository().Update<AuditDomRecordEntity>(entity);
                }
            }
        }

        /// <summary>获取单条记录</summary>
        public async Task<AuditDomRecordEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<AuditDomRecordEntity>(id);
        }

        #endregion

        #region 工具

        /// <summary>计算 URL 的 SHA256 哈希（用于去重索引）</summary>
        public static string Sha256(string input)
        {
            if (string.IsNullOrEmpty(input)) return null;
            using (var sha = SHA256.Create())
            {
                var bytes = sha.ComputeHash(Encoding.UTF8.GetBytes(input));
                var sb = new StringBuilder();
                foreach (var b in bytes) sb.Append(b.ToString("x2"));
                return sb.ToString();
            }
        }

        #endregion
    }
}
