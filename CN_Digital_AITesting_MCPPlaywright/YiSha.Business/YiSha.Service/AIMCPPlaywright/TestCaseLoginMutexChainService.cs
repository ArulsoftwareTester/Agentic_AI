using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// Data access for TestCaseLoginMutexChain.
    /// Provides predecessor/successor lookups for the linear linked list.
    /// </summary>
    public class TestCaseLoginMutexChainService : RepositoryFactory
    {
        public async Task SaveForm(TestCaseLoginMutexChainEntity entity)
        {
            if (entity.Id > 0)
            {
                await this.BaseRepository().Update(entity);
            }
            else
            {
                await entity.Create();
                await this.BaseRepository().Insert(entity);
            }
        }

        public async Task SaveBatchAsync(List<TestCaseLoginMutexChainEntity> chains)
        {
            foreach (var chain in chains)
            {
                await SaveForm(chain);
            }
        }

        /// <summary>
        /// Get the chain node for a specific test case in a batch.
        /// </summary>
        public async Task<TestCaseLoginMutexChainEntity> GetByTestCaseIdAsync(
            long testCaseId, string runBatchGuid)
        {
            var list = await this.BaseRepository().FindList<TestCaseLoginMutexChainEntity>(
                e => e.TestCaseId == testCaseId
                     && e.RunBatchGuid == runBatchGuid
                     && e.BaseIsDelete == 0);
            return list?.FirstOrDefault();
        }

        /// <summary>
        /// Get the successor (next case in chain) for a given test case.
        /// Returns null if currentCaseId is the chain tail.
        /// </summary>
        public async Task<TestCaseLoginMutexChainEntity> GetSuccessorAsync(
            long currentTestCaseId, string runBatchGuid)
        {
            // First find current node to know its LoginKey (chain identity)
            var currentNode = await GetByTestCaseIdAsync(currentTestCaseId, runBatchGuid);
            if (currentNode == null)
                return null;

            // Find nodes whose predecessor is the current case, in the same batch
            var successors = await this.BaseRepository().FindList<TestCaseLoginMutexChainEntity>(
                e => e.PredecessorTestCaseId == currentTestCaseId
                     && e.RunBatchGuid == runBatchGuid
                     && e.BaseIsDelete == 0);

            return successors?.FirstOrDefault();
        }

        /// <summary>
        /// Get all chain nodes for a specific LoginKey (group) in a batch,
        /// ordered by ChainOrder.
        /// </summary>
        public async Task<List<TestCaseLoginMutexChainEntity>> GetChainByLoginKeyAsync(
            string loginKey, string runBatchGuid)
        {
            var list = await this.BaseRepository().FindList<TestCaseLoginMutexChainEntity>(
                e => e.LoginKey == loginKey
                     && e.RunBatchGuid == runBatchGuid
                     && e.BaseIsDelete == 0);

            return list?.OrderBy(e => e.ChainOrder).ToList() ?? new List<TestCaseLoginMutexChainEntity>();
        }

        /// <summary>
        /// Get all chain nodes for a batch (all groups).
        /// </summary>
        public async Task<List<TestCaseLoginMutexChainEntity>> GetBatchChainsAsync(string runBatchGuid)
        {
            var list = await this.BaseRepository().FindList<TestCaseLoginMutexChainEntity>(
                e => e.RunBatchGuid == runBatchGuid
                     && e.BaseIsDelete == 0);

            return list?.OrderBy(e => e.LoginKey).ThenBy(e => e.ChainOrder).ToList()
                   ?? new List<TestCaseLoginMutexChainEntity>();
        }

        /// <summary>
        /// Delete all chain nodes for a batch (used for cleanup / re-enqueue).
        /// </summary>
        public async Task<int> DeleteBatchAsync(string runBatchGuid)
        {
            var chains = await this.BaseRepository().FindList<TestCaseLoginMutexChainEntity>(
                e => e.RunBatchGuid == runBatchGuid
                     && e.BaseIsDelete == 0);

            if (chains == null || !chains.Any())
                return 0;

            foreach (var chain in chains)
            {
                await this.BaseRepository().Delete(chain);
            }
            return chains.Count();
        }
    }
}
