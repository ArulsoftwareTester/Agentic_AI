using System.Threading.Tasks;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// CaseRun — Case 运行生命周期管理 API。
    ///
    /// 端点：
    ///   POST /api/caserun/complete?runGuid=xxx  — close_browser 时 MCP 通知 case 结束，清理 TestCaseCurrentRunning
    ///
    /// 创 建：P2.1
    /// 日 期：2026-06-30
    /// </summary>
    [Route("api/caserun")]
    [ApiController]
    [AllowAnonymous]
    public class CaseRunController
    {
        TestCaseCurrentRunningBLL _runningBll = new TestCaseCurrentRunningBLL();

        /// <summary>
        /// POST /api/caserun/complete?runGuid=xxx
        ///
        /// close_browser 时 MCP 调用此端点通知后端 case 结束。
        /// 后端按 RunGuid 删除 TestCaseCurrentRunningEntity 记录，避免：
        ///   - 进程异常退出后 running 记录残留导致"并发已满"假象
        ///   - close_browser 未通知后端导致状态不一致
        ///
        /// 幂等：找不到 RunGuid 也返回 Tag=1。
        /// </summary>
        [HttpPost("complete")]
        public async Task<TData<int>> Complete([FromQuery] string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return new TData<int>
                {
                    Tag = 0,
                    Message = "runGuid 不能为空"
                };
            }
            return await _runningBll.DeleteByRunGuid(runGuid);
        }
    }
}
