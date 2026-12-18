using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：LMSL P1
    /// 日 期：2026-06-30
    /// 描 述：AuditDomRecord 业务类 — 供 Controller 和 MCP Python 端（通过 REST）调用。
    ///         Probe 写入 + SemanticMemory 读取（LMSL 模式）。
    /// </summary>
    public class AuditDomRecordBLL
    {
        private readonly AuditDomRecordService _service = new AuditDomRecordService();

        #region 写入

        /// <summary>
        /// 插入一条 DOM 采集记录（去重：同 Project + UrlHash + Category + RunGuid 跳过）。
        /// </summary>
        public async Task<TData<bool>> TryInsertAsync(AuditDomRecordEntity entity)
        {
            var obj = new TData<bool>();
            if (entity == null || string.IsNullOrEmpty(entity.Project) || string.IsNullOrEmpty(entity.PageKey))
            {
                obj.Tag = 0;
                obj.Message = "Project 和 PageKey 不能为空";
                return obj;
            }
            if (string.IsNullOrEmpty(entity.Category))
            {
                entity.Category = "page"; // 默认值（兼容历史 probe 旧版写入）
            }
            if (entity.CapturedAt == null)
            {
                entity.CapturedAt = DateTime.Now;
            }

            obj.Data = await _service.TryInsertAsync(entity);
            obj.Tag = 1;
            obj.Message = obj.Data ? "inserted" : "deduped (skipped)";
            return obj;
        }

        #endregion

        #region 读取（SemanticMemory）

        /// <summary>
        /// Layer A — 获取 (Project, PageKey, Category) 最新一条记录。
        /// </summary>
        public async Task<TData<List<AuditDomRecordEntity>>> GetLatestAsync(string project, string pageKey, string category = null)
        {
            var obj = new TData<List<AuditDomRecordEntity>>();
            obj.Data = await _service.GetLatestByPageKeyAsync(project, pageKey, category);
            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// Layer C — 获取 (Project, PageKey, Category) 最新 CapturedAt（cache versioning）。
        /// </summary>
        public async Task<TData<DateTime?>> GetMaxCapturedAtAsync(string project, string pageKey, string category)
        {
            var obj = new TData<DateTime?>();
            obj.Data = await _service.GetMaxCapturedAtAsync(project, pageKey, category);
            obj.Tag = 1;
            return obj;
        }

        /// <summary>获取单条记录</summary>
        public async Task<TData<AuditDomRecordEntity>> GetEntity(long id)
        {
            var obj = new TData<AuditDomRecordEntity>();
            obj.Data = await _service.GetEntity(id);
            obj.Tag = obj.Data != null ? 1 : 0;
            return obj;
        }

        /// <summary>获取未合并记录（Merge Job 可选用）</summary>
        public async Task<List<AuditDomRecordEntity>> GetUnmergedAsync(string project)
        {
            return await _service.GetUnmergedAsync(project);
        }

        /// <summary>标记合并</summary>
        public async Task MarkMergedAsync(List<long> ids, string mergeBatchId)
        {
            await _service.MarkMergedAsync(ids, mergeBatchId);
        }

        #endregion
    }
}
