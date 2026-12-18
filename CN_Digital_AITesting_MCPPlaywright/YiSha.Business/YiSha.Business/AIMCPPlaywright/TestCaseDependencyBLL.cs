using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    public class TestCaseDependencyBLL
    {
        private readonly TestCaseDependencyService _service = new TestCaseDependencyService();

        public async Task SaveBatchAsync(List<TestCaseDependencyEdge> edges)
        {
            foreach (var edge in edges)
            {
                await _service.SaveForm(edge);
            }
        }

        // virtual to match GetUpstreamEdges: allows Moq interception in unit tests
        // (DownstreamTriggerService failure cascade calls this per BFS level).
        public virtual async Task<List<TestCaseDependencyEdge>> GetDownstreamEdges(long upstreamCaseId, string runBatchGuid)
        {
            return await _service.GetDownstreamEdges(upstreamCaseId, runBatchGuid);
        }

        public virtual async Task<List<TestCaseDependencyEdge>> GetUpstreamEdges(long testCaseId, string runBatchGuid)
        {
            return await _service.GetUpstreamEdges(testCaseId, runBatchGuid);
        }

        public async Task MarkResolvedAsync(long upstreamCaseId, string runBatchGuid)
        {
            await _service.MarkResolved(upstreamCaseId, runBatchGuid);
        }

        public async Task<bool> AreAllUpstreamsResolvedAsync(long testCaseId, string runBatchGuid)
        {
            return await _service.AreAllUpstreamsResolved(testCaseId, runBatchGuid);
        }

        public async Task<List<long>> FindReadyDownstreamAsync(long upstreamCaseId, string runBatchGuid)
        {
            await MarkResolvedAsync(upstreamCaseId, runBatchGuid);

            var downstreamEdges = await GetDownstreamEdges(upstreamCaseId, runBatchGuid);
            if (downstreamEdges == null || !downstreamEdges.Any())
                return new List<long>();

            var readyCaseIds = new List<long>();
            var downstreamGroups = downstreamEdges.GroupBy(e => e.TestCaseId);

            foreach (var group in downstreamGroups)
            {
                bool allResolved = await AreAllUpstreamsResolvedAsync(group.Key, runBatchGuid);
                if (allResolved)
                {
                    readyCaseIds.Add(group.Key);
                }
            }

            return readyCaseIds;
        }
    }
}