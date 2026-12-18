using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using Xunit;

namespace YiSha.Business.Tests.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-DebugCleanupByRunGuid — guard tests for
    /// <see cref="DebugInfoService.ClearDebugInfoByRunGuid"/> and the
    /// <see cref="DebugInfoBLL.ClearDebugInfoByRunGuidAsync"/> wiring.
    ///
    /// The positive path is a single SQL soft-delete that mirrors the proven
    /// ExecutionTraceService.DeleteByRunGuidAsync (P-Fix-TraceCleanupByRunGuid);
    /// verifying it against SQL Server requires an integration DB, so here we
    /// cover the contract that must hold without one: null/empty RunGuid must
    /// be a no-op that neither throws nor touches the repository (which would
    /// fail without a DB connection).
    /// </summary>
    public class DebugInfoCleanupTests
    {
        [Theory]
        [InlineData(null)]
        [InlineData("")]
        public async Task ClearDebugInfoByRunGuid_NullOrEmptyGuid_IsNoOpWithoutDb(string runGuid)
        {
            var service = new DebugInfoService();

            // RepositoryFactory construction does not open a connection; if the
            // guard failed to short-circuit, ExecuteBySql would attempt to connect
            // and this call would throw.
            await service.ClearDebugInfoByRunGuid(runGuid);
        }

        [Theory]
        [InlineData(null)]
        [InlineData("")]
        public async Task ClearDebugInfoByRunGuidAsync_NullOrEmptyGuid_IsNoOpWithoutDb(string runGuid)
        {
            var bll = new DebugInfoBLL();

            await bll.ClearDebugInfoByRunGuidAsync(runGuid);
        }
    }
}
