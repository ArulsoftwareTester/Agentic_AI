using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Mvc;
using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.APIInput.Cli;
using YiSha.Model.Result.AIMCPPlaywright.Cli;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    [Route("Cli")]
    [ApiController]
    public class CliController : ControllerBase
    {
        private readonly CliRunBLL _cliRunBLL;
        private readonly TestCaseRunResultBLL _runResultBll;

        private const string MIN_CLI_VERSION = "0.0.0";
        private const string CLI_USER_AGENT_PREFIX = "mcp-test/";
        private const string HEADER_MIN_VERSION = "X-MCP-CLI-Min-Version";

        public CliController(CliRunBLL cliRunBLL, TestCaseRunResultBLL runResultBll)
        {
            _cliRunBLL = cliRunBLL;
            _runResultBll = runResultBll;
        }

        [HttpPost]
        [Route("Run")]
        public async Task<TData<CliTriggerRunResponse>> Run([FromBody] CliTriggerRunRequest request)
        {
            AddMinVersionHeader();
            var versionError = CheckCliVersion<CliTriggerRunResponse>();
            if (versionError != null) return versionError;

            return await _cliRunBLL.TriggerBatchRunAsync(request);
        }

        [HttpGet]
        [Route("Run/{batchRunId}/Status")]
        public async Task<TData<CliBatchStatusModel>> GetStatus(string batchRunId)
        {
            AddMinVersionHeader();
            var versionError = CheckCliVersion<CliBatchStatusModel>();
            if (versionError != null) return versionError;

            var id = batchRunId.ParseToLong();
            if (id <= 0)
            {
                return new TData<CliBatchStatusModel> { Tag = 0, Message = "Invalid batchRunId" };
            }
            return await _cliRunBLL.GetBatchRunStatusAsync(id);
        }

        [HttpGet]
        [Route("Run/{batchRunId}/Results")]
        public async Task<TData<CliBatchResultModel>> GetResults(string batchRunId)
        {
            AddMinVersionHeader();
            var versionError = CheckCliVersion<CliBatchResultModel>();
            if (versionError != null) return versionError;

            var id = batchRunId.ParseToLong();
            if (id <= 0)
            {
                return new TData<CliBatchResultModel> { Tag = 0, Message = "Invalid batchRunId" };
            }
            
            var token = HttpContext.Request.Headers["ApiToken"].ParseToString();
            if (string.IsNullOrEmpty(token))
            {
                token = HttpContext.Request.Query["token"].ParseToString();
            }
            
            return await _cliRunBLL.GetBatchRunResultsAsync(id, token);
        }

        [HttpPost]
        [Route("Run/{batchRunId}/Cancel")]
        public async Task<TData<int>> Cancel(string batchRunId)
        {
            AddMinVersionHeader();
            var versionError = CheckCliVersion<int>();
            if (versionError != null) return versionError;

            var id = batchRunId.ParseToLong();
            if (id <= 0)
            {
                return new TData<int> { Tag = 0, Message = "Invalid batchRunId" };
            }
            return await _cliRunBLL.CancelBatchRunAsync(id);
        }

        [HttpGet]
        [Route("Modules")]
        public async Task<TData<List<CliModuleModel>>> GetModules([FromQuery] long projectId)
        {
            AddMinVersionHeader();
            var versionError = CheckCliVersion<List<CliModuleModel>>();
            if (versionError != null) return versionError;

            if (projectId <= 0)
            {
                return new TData<List<CliModuleModel>> { Tag = 0, Message = "Invalid projectId" };
            }
            return await _cliRunBLL.GetModulesAsync(projectId);
        }

        [HttpGet]
        [Route("Environments")]
        public async Task<TData<List<CliEnvironmentModel>>> GetEnvironments([FromQuery] long projectId)
        {
            AddMinVersionHeader();
            var versionError = CheckCliVersion<List<CliEnvironmentModel>>();
            if (versionError != null) return versionError;

            if (projectId <= 0)
            {
                return new TData<List<CliEnvironmentModel>> { Tag = 0, Message = "Invalid projectId" };
            }
            return await _cliRunBLL.GetEnvironmentsAsync(projectId);
        }

        [HttpGet]
        [Route("Suites")]
        public async Task<TData<List<CliSuiteModel>>> GetSuites([FromQuery] long projectId)
        {
            AddMinVersionHeader();
            var versionError = CheckCliVersion<List<CliSuiteModel>>();
            if (versionError != null) return versionError;

            if (projectId <= 0)
            {
                return new TData<List<CliSuiteModel>> { Tag = 0, Message = "Invalid projectId" };
            }
            return await _cliRunBLL.GetSuitesAsync(projectId);
        }

        [HttpGet]
        [Route("Projects")]
        public async Task<TData<List<CliProjectModel>>> GetProjects()
        {
            AddMinVersionHeader();
            var versionError = CheckCliVersion<List<CliProjectModel>>();
            if (versionError != null) return versionError;

            return await _cliRunBLL.GetProjectsAsync();
        }

        /// <summary>
        /// 手动触发测试（部署完成后调用）
        /// </summary>
        /// <param name="projectId">项目ID</param>
        /// <param name="modules">模块列表（逗号分隔）</param>
        /// <param name="suiteId">套件ID（可选）</param>
        /// <param name="testCaseIds">测试用例ID列表（逗号分隔，可选）</param>
        /// <returns></returns>
        [HttpPost]
        [Route("Trigger")]
        public async Task<TData<CliTriggerRunResponse>> TriggerManual([FromQuery] long projectId, 
            [FromQuery] string modules = "", 
            [FromQuery] long? suiteId = null,
            [FromQuery] string testCaseIds = "")
        {
            AddMinVersionHeader();
            var versionError = CheckCliVersion<CliTriggerRunResponse>();
            if (versionError != null) return versionError;

            if (projectId <= 0)
            {
                return new TData<CliTriggerRunResponse> { Tag = 0, Message = "Invalid projectId" };
            }

            var request = new CliTriggerRunRequest
            {
                ProjectId = projectId,
                Modules = modules,
                SuiteId = suiteId,
                TestCaseIds = testCaseIds,
                TriggerType = "manual" // 标记为手动触发
            };

            return await _cliRunBLL.TriggerBatchRunAsync(request);
        }

        private void AddMinVersionHeader()
        {
            Response.Headers[HEADER_MIN_VERSION] = MIN_CLI_VERSION;
        }

        private TData<T> CheckCliVersion<T>()
        {
            var userAgent = Request.Headers["User-Agent"].ToString();
            if (!string.IsNullOrEmpty(userAgent) && userAgent.StartsWith(CLI_USER_AGENT_PREFIX))
            {
                var versionPart = userAgent.Substring(CLI_USER_AGENT_PREFIX.Length);
                var semicolonIndex = versionPart.IndexOf('/');
                if (semicolonIndex > 0)
                    versionPart = versionPart.Substring(0, semicolonIndex);

                if (MIN_CLI_VERSION != "0.0.0" && CompareVersions(versionPart, MIN_CLI_VERSION) < 0)
                {
                    Response.StatusCode = StatusCodes.Status426UpgradeRequired;
                    return new TData<T> { Tag = 0, Message = $"CLI version {versionPart} is below minimum required version {MIN_CLI_VERSION}. Please upgrade." };
                }
            }

            return null;
        }

        private static int CompareVersions(string version1, string version2)
        {
            var v1Parts = version1.Split('.');
            var v2Parts = version2.Split('.');

            int maxParts = Math.Max(v1Parts.Length, v2Parts.Length);
            for (int i = 0; i < maxParts; i++)
            {
                int v1 = i < v1Parts.Length && int.TryParse(v1Parts[i], out var n1) ? n1 : 0;
                int v2 = i < v2Parts.Length && int.TryParse(v2Parts[i], out var n2) ? n2 : 0;

                if (v1 < v2) return -1;
                if (v1 > v2) return 1;
            }
            return 0;
        }

        /// <summary>
        /// 保存视频URL（MCP异步上传视频后回调）
        /// 方案B：close_browser 延迟2分钟关闭时上传视频，上传成功后回调此端点更新 end 步骤的 DomeFileUrl。
        /// 前端通过 TestCaseRunResultEntity.DomeFileUrl 字段获取视频URL（仅 end 步骤记录视频URL）。
        /// </summary>
        /// <param name="runGuid">运行唯一标识</param>
        /// <param name="videoUrl">视频文件URL</param>
        /// <returns></returns>
        [HttpPost]
        [Route("SaveVideoUrl")]
        public async Task<TData<int>> SaveVideoUrl([FromQuery] string runGuid, [FromQuery] string videoUrl)
        {
            if (string.IsNullOrWhiteSpace(runGuid))
            {
                return new TData<int> { Tag = 0, Message = "runGuid is required" };
            }
            if (string.IsNullOrWhiteSpace(videoUrl))
            {
                return new TData<int> { Tag = 0, Message = "videoUrl is required" };
            }

            try
            {
                var result = await _runResultBll.UpdateDomeFileUrlByRunGuidAsync(runGuid, videoUrl);
                int updated = result.Data;
                if (updated == 0)
                {
                    return new TData<int> { Tag = 0, Message = $"No end-step record found for runGuid={runGuid}" };
                }
                return new TData<int> { Tag = 1, Data = updated, Message = $"Updated {updated} record(s) for runGuid={runGuid}" };
            }
            catch (Exception ex)
            {
                return new TData<int> { Tag = 0, Message = $"Failed to update video url: {ex.Message}" };
            }
        }
    }
}
