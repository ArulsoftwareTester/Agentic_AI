using Microsoft.AspNetCore.Mvc;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    [Route("[controller]/[action]")]
    [ApiController]
    public class ExecutionTraceController : ControllerBase
    {
        private readonly ExecutionTraceBLL _executionTraceBLL;

        public ExecutionTraceController(ExecutionTraceBLL executionTraceBLL)
        {
            _executionTraceBLL = executionTraceBLL;
        }

        [HttpGet]
        public async Task<TData<List<ExecutionTraceEntity>>> GetList([FromQuery] ExecutionTraceListParam param)
        {
            return await _executionTraceBLL.GetList(param);
        }

        [HttpGet]
        public async Task<TData<ExecutionTraceEntity>> Get(long id)
        {
            return await _executionTraceBLL.GetEntity(id);
        }

        [HttpGet]
        public async Task<TData<List<ExecutionTraceEntity>>> GetByRunGuid(string runGuid)
        {
            return await _executionTraceBLL.GetByRunGuidAsync(runGuid);
        }

        [HttpGet]
        public async Task<TData<ExecutionTraceEntity>> GetLastFailureTrace(long testCaseId, long suiteId)
        {
            return await _executionTraceBLL.GetLastFailureTraceAsync(testCaseId, suiteId);
        }

        [HttpGet]
        public async Task<TData<List<ExecutionTraceEntity>>> GetByRunBatchGuid(string runBatchGuid)
        {
            return await _executionTraceBLL.GetByRunBatchGuidAsync(runBatchGuid);
        }

        [HttpPost]
        public async Task<TData<string>> SaveForm([FromBody] ExecutionTraceEntity entity)
        {
            return await _executionTraceBLL.SaveForm(entity);
        }

        [HttpPost]
        public async Task<TData> DeleteForm([FromBody] string ids)
        {
            return await _executionTraceBLL.DeleteForm(ids);
        }
    }
}
