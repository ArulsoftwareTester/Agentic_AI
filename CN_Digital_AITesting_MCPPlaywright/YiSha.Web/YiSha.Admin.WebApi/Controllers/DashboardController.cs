using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using System;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    [Route("[controller]/[action]")]
    [ApiController]
    [AllowAnonymous]
    public class DashboardController : ControllerBase
    {
        private readonly DashboardBLL _dashboardBLL;

        public DashboardController(DashboardBLL dashboardBLL)
        {
            _dashboardBLL = dashboardBLL;
        }

        [HttpGet]
        public async Task<IActionResult> GetDashboardStatistics([FromQuery] long? projectId)
        {
            var obj = await _dashboardBLL.GetDashboardStatisticsAsync(projectId);
            return Ok(obj);
        }

        [HttpGet]
        public async Task<IActionResult> GetPipelineRunReport([FromQuery] long? projectId)
        {
            var obj = await _dashboardBLL.GetPipelineRunReportAsync(projectId);
            return Ok(obj);
        }
    }
}
