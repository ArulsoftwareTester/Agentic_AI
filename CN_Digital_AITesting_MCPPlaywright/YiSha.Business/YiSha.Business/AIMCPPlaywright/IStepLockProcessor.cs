using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    public interface IStepLockProcessor
    {
        Task<TData> LockStepAsync(long testCaseId, int stepNo, LockTestCaseQueryEntity lockData);
        Task<TData> UnlockStepAsync(long testCaseId, int stepNo);
        Task<TData<CascadeUnlockResult>> CascadeUnlockAsync(long testCaseId, int fromStepNo);
        Task<TData<SelectiveUnlockResult>> SelectiveUnlockAsync(long testCaseId, List<int> stepNos);
        Task SelectiveUnlockByStepNosAsync(long testCaseId, List<int> stepNos, string trigger, LockClearingPolicyEnum policy);
    }
}
