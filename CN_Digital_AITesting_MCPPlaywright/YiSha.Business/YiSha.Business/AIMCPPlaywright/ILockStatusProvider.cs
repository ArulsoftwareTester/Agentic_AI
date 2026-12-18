using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    public interface ILockStatusProvider
    {
        /// <param name="suiteId">Tier B: &gt;0 仅查当前 Suite；0 保留兼容旧调用（跨 Suite，不推荐）。</param>
        Task<TData<StepLockStatusResult>> GetStepLockStatusAsync(long testCaseId, long suiteId = 0);
        Task<bool> IsFullyLockedAsync(long testCaseId, long suiteId = 0);
        Task<string> GetLockedStepScriptAsync(long testCaseId, int stepNo, long suiteId = 0);
        Task<TData<List<LockTestCaseQueryEntity>>> GetLockedStepsAsync(long testCaseId, long suiteId = 0);
    }
}
