using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// CapabilityGap — 能力缺口 API。
    /// 端点：
    ///   POST /api/capabilitygap/record   — MCP fire-and-forget 上报（upsert）
    ///   GET  /api/capabilitygap/list     — 查询缺口列表（可按 Project/Status 过滤）
    ///   GET  /api/capabilitygap/summary  — 聚合摘要（按出现次数排序）
    ///   GET  /api/capabilitygap/{id}     — 获取单条
    ///   POST /api/capabilitygap/resolve  — 标记已解决
    ///   POST /api/capabilitygap/reopen   — 重新打开
    /// 创 建：CapabilityGapDetector P2
    /// 日 期：2026-07-02
    /// </summary>
    [Route("api/capabilitygap")]
    [ApiController]
    [AllowAnonymous]
    public class CapabilityGapController
    {
        CapabilityGapBLL _bll = new CapabilityGapBLL();

        /// <summary>
        /// POST /api/capabilitygap/record
        /// MCP fire-and-forget 上报一条能力缺口（upsert：同 Project+Context+Action 累加 count）。
        /// P1b-CapGap: 加诊断日志，记录外部上报源（用于定位 pid_xxx 格式来源）。
        /// </summary>
        [HttpPost("record")]
        public async Task<TData<bool>> Record([FromBody] CapabilityGapEntity entity)
        {
            /* P1b-CapGap: 诊断日志 — 记录外部上报的 project 格式，定位 pid_xxx 来源 */
            LogHelper.Info(
                $"[CapabilityGap-Record] external report: project='{entity?.Project}', " +
                $"context='{entity?.Context}', action='{entity?.Action}', gapType={entity?.GapType}, " +
                $"runGuid='{entity?.RunGuid}'");
            return await _bll.UpsertAsync(entity);
        }

        /// <summary>
        /// GET /api/capabilitygap/list?project=flow&amp;status=open
        /// 查询缺口列表（可按 Project / Status 过滤）。
        /// </summary>
        [HttpGet("list")]
        public async Task<TData<List<CapabilityGapEntity>>> List(
            [FromQuery] string project = null,
            [FromQuery] string status = null)
        {
            return await _bll.GetListAsync(project, status);
        }

        /// <summary>
        /// GET /api/capabilitygap/summary?project=flow
        /// 聚合摘要（按出现次数降序排序，只返回 open 状态）。
        /// </summary>
        [HttpGet("summary")]
        public async Task<TData<List<CapabilityGapEntity>>> Summary([FromQuery] string project = null)
        {
            return await _bll.GetSummaryAsync(project);
        }

        /// <summary>
        /// GET /api/capabilitygap/{id}
        /// 获取单条缺口详情。
        /// </summary>
        [HttpGet("{id}")]
        public async Task<TData<CapabilityGapEntity>> Get(long id)
        {
            return await _bll.GetEntity(id);
        }

        /// <summary>
        /// POST /api/capabilitygap/resolve
        /// 标记缺口为已解决（body: {id: 123, resolvedBy: "manual"}）。
        /// P-ResolvedTracking: resolvedBy 可选值 "manual" (用户) / "ai" (AI 工具)。
        /// </summary>
        [HttpPost("resolve")]
        public async Task<TData<bool>> Resolve([FromBody] ResolveRequest req)
        {
            if (req == null || req.Id <= 0)
            {
                return new TData<bool> { Tag = 0, Message = "id 必须大于 0" };
            }
            string resolvedBy = string.IsNullOrEmpty(req.ResolvedBy) ? "manual" : req.ResolvedBy;
            return await _bll.ResolveAsync(req.Id, resolvedBy);
        }

        /// <summary>
        /// POST /api/capabilitygap/resolve-batch
        /// P1a-BatchResolve: 批量标记为已解决。
        /// 按 (Project, Context, Action, ErrorPattern) 匹配 open 记录批量 resolved。
        /// 用于"修复 builder 后一键清理相关缺口"场景。
        /// body: { "project": "pid_1", "context": "form", "action": "fill", "errorPattern": "...", "resolvedBy": "manual" }
        /// 至少需要 1 个过滤条件，防止误清空全部。
        /// </summary>
        [HttpPost("resolve-batch")]
        public async Task<TData<int>> ResolveBatch([FromBody] BatchResolveRequest req)
        {
            if (req == null)
            {
                return new TData<int> { Tag = 0, Message = "请求体不能为空" };
            }
            string resolvedBy = string.IsNullOrEmpty(req.ResolvedBy) ? "manual" : req.ResolvedBy;
            return await _bll.ResolveBatchAsync(req.Project, req.Context, req.Action, req.ErrorPattern, req.GapType, resolvedBy);
        }

        /// <summary>
        /// GET /api/capabilitygap/resolved-in-run?project=flow&amp;runGuid=abc123
        /// P-ResolvedTracking: 获取本次 run resolve 的所有 gap。
        /// 前端"Resolved Items (本次)"展示用。
        /// </summary>
        [HttpGet("resolved-in-run")]
        public async Task<TData<List<CapabilityGapEntity>>> ResolvedInRun(
            [FromQuery] string project,
            [FromQuery] string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return new TData<List<CapabilityGapEntity>> { Tag = 0, Message = "runGuid is required" };
            }
            return await _bll.GetResolvedInRunAsync(project, runGuid);
        }

        /// <summary>
        /// GET /api/capabilitygap/all-resolved?project=flow
        /// P-ResolvedTracking: 获取项目所有 resolved 的 gap。
        /// 前端"Resolved Items (全部)"展示用。
        /// </summary>
        [HttpGet("all-resolved")]
        public async Task<TData<List<CapabilityGapEntity>>> AllResolved([FromQuery] string project)
        {
            return await _bll.GetAllResolvedAsync(project);
        }

        /// <summary>
        /// POST /api/capabilitygap/reopen
        /// 重新打开已解决的缺口（body: {id: 123}）。
        /// </summary>
        [HttpPost("reopen")]
        public async Task<TData<bool>> Reopen([FromBody] ResolveRequest req)
        {
            if (req == null || req.Id <= 0)
            {
                return new TData<bool> { Tag = 0, Message = "id 必须大于 0" };
            }
            return await _bll.ReopenAsync(req.Id);
        }

        /// <summary>请求体：标记/重新打开</summary>
        public class ResolveRequest
        {
            /// <summary>缺口记录 ID</summary>
            public long Id { get; set; }
            /// <summary>P-ResolvedTracking: 谁标记的 — "manual" (用户) / "ai" (AI 工具)</summary>
            public string ResolvedBy { get; set; }
        }

        /// <summary>请求体：批量标记已解决</summary>
        public class BatchResolveRequest
        {
            /// <summary>项目标识（可选，为空则不限）</summary>
            public string Project { get; set; }
            /// <summary>执行上下文（可选）</summary>
            public string Context { get; set; }
            /// <summary>LLM action（可选）</summary>
            public string Action { get; set; }
            /// <summary>错误模式签名（可选，精确匹配）</summary>
            public string ErrorPattern { get; set; }
            /// <summary>缺口类型（可选：0=不限, 1=NoBuilder, 2=BuilderFailure）</summary>
            public int GapType { get; set; }
            /// <summary>P-ResolvedTracking: 谁标记的 — "manual" / "ai"</summary>
            public string ResolvedBy { get; set; }
        }
    }
}
