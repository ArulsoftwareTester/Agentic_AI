using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright
{
    public class TestCaseDependencyService : RepositoryFactory
    {
        public async Task SaveForm(TestCaseDependencyEdge entity)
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

        public async Task<List<TestCaseDependencyEdge>> GetDownstreamEdges(long upstreamCaseId, string runBatchGuid)
        {
            var list = await this.BaseRepository().FindList<TestCaseDependencyEdge>(
                e => e.UpstreamCaseId == upstreamCaseId && e.RunBatchGuid == runBatchGuid && e.BaseIsDelete == 0);
            return list.ToList();
        }

        public async Task<List<TestCaseDependencyEdge>> GetUpstreamEdges(long testCaseId, string runBatchGuid)
        {
            var list = await this.BaseRepository().FindList<TestCaseDependencyEdge>(
                e => e.TestCaseId == testCaseId && e.RunBatchGuid == runBatchGuid && e.BaseIsDelete == 0);
            return list.ToList();
        }

        public async Task MarkResolved(long upstreamCaseId, string runBatchGuid)
        {
            var edges = await GetDownstreamEdges(upstreamCaseId, runBatchGuid);
            foreach (var edge in edges)
            {
                edge.IsResolved = true;
                await this.BaseRepository().Update(edge);
            }
        }

        public async Task<bool> AreAllUpstreamsResolved(long testCaseId, string runBatchGuid)
        {
            var upstreamEdges = await GetUpstreamEdges(testCaseId, runBatchGuid);
            if (upstreamEdges == null || !upstreamEdges.Any())
                return true;

            return upstreamEdges.All(e => e.IsResolved);
        }
    }
}