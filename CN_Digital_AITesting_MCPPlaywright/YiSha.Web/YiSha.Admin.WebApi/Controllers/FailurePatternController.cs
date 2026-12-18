using Microsoft.AspNetCore.Mvc;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    [Route("[controller]/[action]")]
    [ApiController]
    public class FailurePatternController : ControllerBase
    {
        private readonly FailurePatternBLL _failurePatternBLL;

        public FailurePatternController(FailurePatternBLL failurePatternBLL)
        {
            _failurePatternBLL = failurePatternBLL;
        }

        [HttpGet]
        public async Task<TData<List<FailurePatternGroup>>> Analyze(long? projectId, long? suiteId, int recentDays = 30)
        {
            return await _failurePatternBLL.AnalyzeFailurePatternsAsync(projectId, suiteId, recentDays);
        }

        [HttpGet]
        public TData<List<FailurePatternDefinition>> Patterns()
        {
            var result = new TData<List<FailurePatternDefinition>>();
            result.Data = _failurePatternBLL.GetPatternDefinitions();
            result.Tag = 1;
            return result;
        }
    }
}
