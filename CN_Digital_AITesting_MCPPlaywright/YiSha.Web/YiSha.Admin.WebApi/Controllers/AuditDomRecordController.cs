using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// AuditDomRecord — DOM 采集记录 API。
    /// 端点：
    ///   POST /api/auditdom/record        — Probe 写入一条记录（去重）
    ///   GET  /api/auditdom/latest        — SemanticMemory 读取最新记录（Layer A）
    ///   GET  /api/auditdom/max-captured  — SemanticMemory cache versioning（Layer C）
    ///   GET  /api/auditdom/{id}          — 获取单条
    ///   GET  /api/auditdom/unmerged      — Merge Job 可选导出时使用
    /// 创 建：LMSL P1
    /// 日 期：2026-06-30
    /// </summary>
    [Route("api/auditdom")]
    [ApiController]
    [AllowAnonymous]
    public class AuditDomRecordController
    {
        AuditDomRecordBLL _bll = new AuditDomRecordBLL();

        /// <summary>
        /// POST /api/auditdom/record
        /// Probe 或失败捕获 hook 写入一条 DOM 采集记录（去重：同 Project+UrlHash+Category+RunGuid 跳过）。
        /// </summary>
        [HttpPost("record")]
        public async Task<TData<bool>> Record([FromBody] AuditDomRecordEntity entity)
        {
            return await _bll.TryInsertAsync(entity);
        }

        /// <summary>
        /// GET /api/auditdom/latest?project=flow&amp;pageKey=task_edit&amp;category=form
        /// SemanticMemory Layer A — 获取 (Project, PageKey, Category) 最新一条记录。
        /// 不指定 category 时返回所有类别（page/table/form 各一条）。
        /// </summary>
        [HttpGet("latest")]
        public async Task<TData<List<AuditDomRecordEntity>>> Latest(
            [FromQuery] string project,
            [FromQuery] string pageKey,
            [FromQuery] string category = null)
        {
            if (string.IsNullOrEmpty(project) || string.IsNullOrEmpty(pageKey))
            {
                return new TData<List<AuditDomRecordEntity>>
                {
                    Tag = 0,
                    Message = "project 和 pageKey 不能为空"
                };
            }
            return await _bll.GetLatestAsync(project, pageKey, category);
        }

        /// <summary>
        /// GET /api/auditdom/max-captured?project=flow&amp;pageKey=task_edit&amp;category=form
        /// SemanticMemory Layer C — 获取 (Project, PageKey, Category) 最新 CapturedAt。
        /// 用于 cache versioning 比对（~2ms 索引查询），变了才重读 Layer A。
        /// </summary>
        [HttpGet("max-captured")]
        public async Task<TData<DateTime?>> MaxCapturedAt(
            [FromQuery] string project,
            [FromQuery] string pageKey,
            [FromQuery] string category)
        {
            if (string.IsNullOrEmpty(project) || string.IsNullOrEmpty(pageKey) || string.IsNullOrEmpty(category))
            {
                return new TData<DateTime?>
                {
                    Tag = 0,
                    Message = "project, pageKey, category 都不能为空"
                };
            }
            return await _bll.GetMaxCapturedAtAsync(project, pageKey, category);
        }

        /// <summary>
        /// GET /api/auditdom/unmerged?project=flow
        /// Merge Job 可选导出时使用 — 获取项目下所有未合并的记录。
        /// </summary>
        [HttpGet("unmerged")]
        public async Task<TData<List<AuditDomRecordEntity>>> Unmerged([FromQuery] string project)
        {
            var data = await _bll.GetUnmergedAsync(project);
            return new TData<List<AuditDomRecordEntity>> { Tag = 1, Data = data, Total = data.Count };
        }

        /// <summary>
        /// POST /api/auditdom/mark-merged
        /// Merge Job 标记记录已合并（body: {ids: [...], mergeBatchId: "..."}）。
        /// </summary>
        [HttpPost("mark-merged")]
        public async Task<TData> MarkMerged([FromBody] MarkMergedRequest req)
        {
            if (req?.Ids == null || req.Ids.Count == 0)
            {
                return new TData { Tag = 0, Message = "ids 不能为空" };
            }
            await _bll.MarkMergedAsync(req.Ids, req.MergeBatchId);
            return new TData { Tag = 1, Message = "marked" };
        }

        /// <summary>请求体：标记已合并</summary>
        public class MarkMergedRequest
        {
            /// <summary>记录 ID 列表</summary>
            public List<long> Ids { get; set; }

            /// <summary>合并批次 ID（flow.yaml._merge_meta.version）</summary>
            public string MergeBatchId { get; set; }
        }
    }
}
