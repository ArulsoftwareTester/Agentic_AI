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
    /// CapabilityLearned — 能力沉淀 API（"系统学会了什么"）。
    /// 端点：
    ///   POST /api/capabilitylearned/upsert           — 录制时写入新能力（防线 3 upsert）
    ///   GET  /api/capabilitylearned/query            — 执行时 fast-path 查询（按 Project+Context+Action）
    ///   GET  /api/capabilitylearned/list             — 前端查看已学会的能力（可按 Project/Status 过滤）
    ///   POST /api/capabilitylearned/{id}/strengthen  — 执行成功后强化（Confidence↑ + HitCount++）
    ///   POST /api/capabilitylearned/{id}/degrade     — 执行失败后降级（Confidence↓，&lt;0.3 标记 stale）
    /// 创 建：StepwiseSedimentation Task 1
    /// 日 期：2026-07-08
    /// Spec: stepwise-sedimentation/spec.md §7.6
    /// </summary>
    [Route("api/capabilitylearned")]
    [ApiController]
    [AllowAnonymous]
    public class CapabilityLearnedController
    {
        private readonly CapabilityLearnedBLL _bll;

        public CapabilityLearnedController(CapabilityLearnedBLL bll)
        {
            _bll = bll;
        }

        /// <summary>
        /// POST /api/capabilitylearned/upsert
        /// 录制时写入新能力（upsert：同 Project+Context+Action+TargetType+SelectorHash 已存在 → OccurrenceCount++）。
        /// 防线 3：唯一索引冲突时转更新，不重复插入。
        /// </summary>
        [HttpPost("upsert")]
        public async Task<TData<bool>> Upsert([FromBody] CapabilityLearnedEntity entity)
        {
            LogHelper.Info(
                $"[CapabilityLearned-Upsert] external report: project='{entity?.Project}', " +
                $"context='{entity?.Context}', action='{entity?.Action}', " +
                $"targetType='{entity?.TargetType}', selectorHash='{entity?.SelectorHash}', " +
                $"source='{entity?.Source}'");
            return await _bll.UpsertAsync(entity);
        }

        /// <summary>
        /// GET /api/capabilitylearned/query?project=flow&amp;context=page&amp;action=click&amp;selectorHash=abc123&amp;targetType=button
        /// 双模式查询：
        ///   模式 1（精确查重，write_learned 用）：传入 selectorHash → 按唯一键精确匹配，返回 0 或 1 条。
        ///   模式 2（候选查询，fast-path 用）：不传 selectorHash → 按 (Project, Context, Action) 查 topN 条。
        /// </summary>
        [HttpGet("query")]
        public async Task<TData<List<CapabilityLearnedEntity>>> Query(
            [FromQuery] string project,
            [FromQuery] string context = null,
            [FromQuery] string action = null,
            [FromQuery] string targetType = null,
            [FromQuery] string selectorHash = null,
            [FromQuery] int topN = 5)
        {
            return await _bll.QueryAsync(project, context, action, targetType, selectorHash, topN);
        }

        /// <summary>
        /// GET /api/capabilitylearned/list?project=flow&amp;status=active
        /// 查询能力列表（可按 Project / Status 过滤，前端查看用）。
        /// </summary>
        [HttpGet("list")]
        public async Task<TData<List<CapabilityLearnedEntity>>> List(
            [FromQuery] string project = null,
            [FromQuery] string status = null)
        {
            return await _bll.GetListAsync(project, status);
        }

        /// <summary>
        /// POST /api/capabilitylearned/{id}/strengthen
        /// 执行成功后强化能力：Confidence += 0.15（上限 1.0），HitCount++，LastUsedAt=now。
        /// </summary>
        [HttpPost("{id}/strengthen")]
        public async Task<TData<bool>> Strengthen(long id)
        {
            return await _bll.StrengthenAsync(id);
        }

        /// <summary>
        /// POST /api/capabilitylearned/{id}/degrade
        /// 执行失败后降级能力：Confidence -= 0.3，若 &lt; 0.3 → Status=stale。
        /// </summary>
        [HttpPost("{id}/degrade")]
        public async Task<TData<bool>> Degrade(long id)
        {
            return await _bll.DegradeAsync(id);
        }

        /// <summary>
        /// DELETE /api/capabilitylearned/by-source/{source}
        /// Batch soft-delete records by Source tag.
        /// Used to purge dirty auto-written records (Source="recording") after
        /// disabling auto-write in sedimentation_service. Only AI-reviewed
        /// records should remain in the table.
        /// </summary>
        [HttpDelete("by-source/{source}")]
        public async Task<TData<int>> PurgeBySource(string source)
        {
            return await _bll.PurgeBySourceAsync(source);
        }
    }
}
