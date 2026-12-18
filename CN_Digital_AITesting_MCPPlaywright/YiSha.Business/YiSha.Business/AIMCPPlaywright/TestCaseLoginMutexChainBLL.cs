using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// Business logic for TestCaseLoginMutexChain.
    /// Manages the linear linked list of cases sharing the same LoginKey (RoleId).
    ///
    /// 注意：方法标记为 virtual 以支持单元测试 mock（与 TestCaseBLL.GetEntity 模式一致）。
    /// </summary>
    public class TestCaseLoginMutexChainBLL
    {
        private readonly TestCaseLoginMutexChainService _service = new();

        public virtual async Task SaveChainAsync(List<TestCaseLoginMutexChainEntity> chains)
        {
            await _service.SaveBatchAsync(chains ?? new List<TestCaseLoginMutexChainEntity>());
        }

        public virtual async Task<TestCaseLoginMutexChainEntity> GetByTestCaseIdAsync(
            long testCaseId, string runBatchGuid)
        {
            return await _service.GetByTestCaseIdAsync(testCaseId, runBatchGuid);
        }

        public virtual async Task<TestCaseLoginMutexChainEntity> GetSuccessorAsync(
            long currentTestCaseId, string runBatchGuid)
        {
            return await _service.GetSuccessorAsync(currentTestCaseId, runBatchGuid);
        }

        public virtual async Task<List<TestCaseLoginMutexChainEntity>> GetChainByLoginKeyAsync(
            string loginKey, string runBatchGuid)
        {
            return await _service.GetChainByLoginKeyAsync(loginKey, runBatchGuid);
        }

        public virtual async Task<List<TestCaseLoginMutexChainEntity>> GetBatchChainsAsync(string runBatchGuid)
        {
            return await _service.GetBatchChainsAsync(runBatchGuid);
        }

        public virtual async Task<int> DeleteBatchAsync(string runBatchGuid)
        {
            return await _service.DeleteBatchAsync(runBatchGuid);
        }
    }
}
