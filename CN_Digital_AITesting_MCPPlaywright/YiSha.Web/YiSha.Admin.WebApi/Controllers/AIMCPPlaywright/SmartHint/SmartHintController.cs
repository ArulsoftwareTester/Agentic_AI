using System.Threading.Tasks;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// SmartHint — inline hints that assist case authors and debuggers.
    /// Endpoints:
    ///   GET /api/smarthint/ghost?testCaseId={id}&amp;environmentId={id}
    ///     — surfaces the failed step's IntentHint when a step has failed in 3+
    ///       recent finished runs, so the user can confirm what the executor attempted.
    ///   GET /api/smarthint/daily  — static tips from StaticSmartTips.json.
    /// 创 建：ghost-intent-hint-and-smart-tips Phase 1
    /// 日 期：2026-07-09
    /// Spec: ghost-intent-hint-and-smart-tips/spec.md §"Ghost Hint API Endpoint"
    /// </summary>
    [Route("api/smarthint")]
    [ApiController]
    [AllowAnonymous]
    public class SmartHintController
    {
        private readonly SmartHintBLL _bll;

        public SmartHintController(SmartHintBLL bll)
        {
            _bll = bll;
        }

        /// <summary>
        /// GET /api/smarthint/ghost?testCaseId={id}&amp;environmentId={id}
        /// Returns the ghost hint payload, or { showGhost: false } when no step has
        /// failed in 3+ recent finished runs or the failed step has no IntentHint.
        /// </summary>
        [HttpGet("ghost")]
        public async Task<TData<GhostHintResult>> Ghost([FromQuery] long testCaseId, [FromQuery] long environmentId)
        {
            if (testCaseId <= 0)
            {
                LogHelper.Warn($"[SmartHint] Ghost called with invalid testCaseId={testCaseId}");
                var bad = new TData<GhostHintResult> { Tag = 1, Data = new GhostHintResult { ShowGhost = false } };
                return bad;
            }
            return await _bll.GetGhostHintAsync(testCaseId, environmentId);
        }

        /// <summary>
        /// GET /api/smarthint/daily
        /// Returns the static tips from the embedded StaticSmartTips.json resource.
        /// </summary>
        [HttpGet("daily")]
        public async Task<TData<DailyTipsResult>> GetDailyTips()
        {
            return await _bll.GetDailyTipsAsync();
        }
    }
}
